"""Reanalyse two GEPA skill transfers without loading upstream code or serialized state."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import digest, disjoint

from ..skillopt.stats import paired
from .trajectories import aime, arc, seed_path

PIN = "58cdf89d856f2fbc174991b89076eccdcf68e4ca"
ROOT = Path(__file__).resolve().parents[3]
BASE = "acm_cais_artifact_evaluation/domains/"
GSKILL = "gskill/offline_runs/"
PROJECTS = {
    "blevesearch": "run_blevesearch_20260131_131944_d7b877",
    "pallets": "run_pallets_20260131_152447_4347c2",
}
MODELS = ("haiku", "sonnet")


def training_folder(project):
    return GSKILL + "gepa_skills_training/" + PROJECTS[project] + "/"


def run_folder(project, model, enabled):
    suffix = "_with_real_skills" if enabled else ""
    return GSKILL + f"claude_code_eval/run_{project}_{model}{suffix}/"


def inputs():
    yield "aime_math/logs/run.log"
    for i in range(45):
        yield seed_path(i)
    yield "arc_agi/logs/test_run.log"
    yield "arc_agi/logs/test_results.json"
    for project in PROJECTS:
        for file in (
            "config.json",
            "baseline_test_results.json",
            "optimized_test_results.json",
            "prompts/best_skills.txt",
        ):
            yield training_folder(project) + file
        for model in MODELS:
            for enabled in (False, True):
                prefix = run_folder(project, model, enabled)
                for file in ("summary.json", "results.jsonl", "test_ids.txt", "source_config.json"):
                    yield prefix + file
                if enabled:
                    yield prefix + "skills_raw.txt"


def read_inputs(repo):
    """Read only the pinned objects from a prepared Git repository."""
    names = list(inputs())
    request = "".join(f"{PIN}:{BASE}{name}\n" for name in names)
    raw = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", repo, "cat-file", "--batch"],
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
        input=request.encode(),
    )
    data = io.BytesIO(raw)
    result = {}
    for name in names:
        header = data.readline().split()
        if len(header) != 3 or header[1] != b"blob" or not 0 < int(header[2]) < 1048576:
            raise ValueError(f"Missing or unexpected input at {name}. Check the pinned snapshot.")
        body = data.read(int(header[2]))
        if data.read(1) != b"\n" or len(body) != int(header[2]):
            raise ValueError("truncated Git input")
        result[name] = body
    if data.read():
        raise ValueError("unexpected trailing input")
    return result


def sha(data):
    return hashlib.sha256(data).hexdigest()


def train(data, project):
    prefix = training_folder(project)
    config = json.loads(data[prefix + "config.json"])
    totals = {}
    for mode in ("baseline", "optimized"):
        record = json.loads(data[prefix + mode + "_test_results.json"])
        grades = record["scores"]
        if not (
            all(x in (0, 1) for x in grades)
            and len(grades) == record["total"] == config["test_size"] == 100
            and sum(grades) == record["pass_count"]
            and sum(grades) / len(grades) == record["avg_score"]
        ):
            raise ValueError("invalid training-run test vector")
        totals[mode] = int(sum(grades))
    low = max(0, totals["optimized"] - totals["baseline"])
    high = min(totals["optimized"], config["test_size"] - totals["baseline"])
    return {
        **totals,
        "nominal_metric_cap": config["max_metric_calls"],
        "test_n": config["test_size"],
        "model": config["model"],
        "possible_recoveries_if_same_ids": [low, high],
        "skill_sha256_stripped": sha(data[prefix + "prompts/best_skills.txt"].strip()),
    }


@dataclass(frozen=True)
class Attempt:
    ok: bool
    seconds: float
    size: int
    lines: int

    def features(self):
        return self.seconds, self.size, self.lines


def edits(text):
    return sum(
        line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))
        for line in text.splitlines()
    )


def attempts(data, project, model, enabled):
    folder, origin = run_folder(project, model, enabled), training_folder(project)
    if json.loads(data[folder + "source_config.json"]) != json.loads(data[origin + "config.json"]):
        raise ValueError("training configuration mismatch")
    if enabled and (
        data[origin + "prompts/best_skills.txt"].strip() != data[folder + "skills_raw.txt"].strip()
    ):
        raise ValueError("unexpected skill text")
    manifest = data[folder + "test_ids.txt"].decode().splitlines()
    rows = [json.loads(line) for line in data[folder + "results.jsonl"].splitlines()]
    saved = json.loads(data[folder + "summary.json"])
    count = len(rows)
    ids = [row["instance_id"] for row in rows]
    if (
        not count
        or count != len(set(ids))
        or sorted(ids) != sorted(manifest)
        or any(not uid for uid in ids)
        or saved["results"] != rows
    ):
        raise ValueError("invalid or incomplete test roster")
    observed = {}
    for uid, row in zip(ids, rows, strict=True):
        ok, seconds, patch = row["test_passed"], row["duration_seconds"], row["patch"]
        if (
            type(ok) is not bool
            or type(row["claude_success"]) is not bool
            or not math.isfinite(seconds)
            or seconds < 0
        ):
            raise ValueError("invalid test record")
        observed[uid] = Attempt(ok, seconds, len(patch.encode()), edits(patch))
    passed = sum(a.ok for a in observed.values())
    generated = sum(row["claude_success"] for row in rows)
    seconds = math.fsum(a.seconds for a in observed.values())
    if not (
        saved["total"] == count
        and saved["passed"] == passed
        and saved["claude_generated_patches"] == generated
        and math.isclose(saved["pass_rate"], passed / count)
        and math.isclose(saved["claude_patch_rate"], generated / count)
        and math.isclose(saved["avg_duration"], seconds / count)
    ):
        raise ValueError("summary mismatch")
    audit = {
        "passes": passed,
        "claude_success": generated,
        "errors": sum(r["error"] is not None for r in rows),
        "nonempty_patches": sum(bool(r["patch"]) for r in rows),
        "grade_differs_from_patch_presence": sum(
            bool(r["patch"]) != r["test_passed"] for r in rows
        ),
        "passed_with_5000_chars_of_test_output": sum(
            r["test_passed"] and len(r["test_output"]) == 5000 for r in rows
        ),
    }
    return observed, audit


def load_pair(data, project, model):
    old, a = attempts(data, project, model, False)
    new, b = attempts(data, project, model, True)
    if old.keys() != new.keys():
        raise ValueError("skills and native IDs differ")
    return {i: (old[i], new[i]) for i in sorted(old)}, {"native": a, "skill": b}


def fit_select(train, held_features):
    """No held grades, second-run features or fitted parameters from the destination."""
    disjoint(list(train), list(held_features))
    columns = zip(*(v[0].features() for v in train.values()), strict=True)
    cuts = []
    for column in columns:
        values = sorted(column)
        cuts.append((values[len(values) // 3], values[2 * len(values) // 3]))

    def signs(features):
        return tuple((v > lo) + (v > hi) - 1 for v, (lo, hi) in zip(features, cuts, strict=True))

    cases = [Observation(uid, signs(a.features()), (a.ok, b.ok)) for uid, (a, b) in train.items()]
    tree = induce(cases, depth=2, min_leaf=8, minimize_edits=True)
    choices = {k: tree.select(signs(v).__getitem__)[0] for k, v in held_features.items()}
    return choices, {
        "n_fit": len(cases),
        "cuts": [list(c) for c in cuts],
        "tree": asdict(tree),
        "constant": tree.fallback,
        "decisions_sha256": digest(choices),
    }


def times(pairs):
    left = math.fsum(a.seconds for a, _ in pairs)
    right = math.fsum(b.seconds for _, b in pairs)
    return {
        "n": len(pairs),
        "native_seconds": round(left, 3),
        "skill_seconds": round(right, 3),
        "reduction_pct": round(100 * (1 - right / left), 3) if left else None,
    }


def score(held, choices, receipt):
    if choices.keys() != held.keys() or digest(choices) != receipt["decisions_sha256"]:
        raise ValueError("decisions changed before grading")
    all_pairs = list(held.values())
    comparison = paired([(a.ok, b.ok) for a, b in all_pairs])

    def evaluate(assignments):
        return {
            "replacements": sum(assignments.values()),
            "extra_seconds": round(
                math.fsum(held[k][1].seconds for k, x in assignments.items() if x), 3
            ),
            "changes": paired([(held[k][0].ok, held[k][x].ok) for k, x in assignments.items()]),
        }

    k = sum(choices.values())
    kept, replaced = comparison["old_correct"], comparison["new_correct"]
    return {
        "roster_sha256": digest(sorted(held)),
        "native_to_skill": comparison,
        "time_all": times(all_pairs),
        "time_both_pass": times([(a, b) for a, b in all_pairs if a.ok and b.ok]),
        "selection": {
            **receipt,
            "learned": evaluate(choices),
            "constant_passes": (kept, replaced)[receipt["constant"]],
            "random_same_count_expected_passes": round(kept + k * (replaced - kept) / len(held), 4),
            "hindsight_passes": kept + comparison["recovered"],
            "posthoc_replace_empty_patch": evaluate(
                {uid: int(not a.size) for uid, (a, _) in held.items()}
            ),
        },
    }


def analyze(data):
    report = {
        "git_revision": PIN,
        "inputs": len(data),
        "inputs_sha256": digest({name: sha(value) for name, value in data.items()}),
        "training_test": {p: train(data, p) for p in PROJECTS},
        "cross_project": {},
    }
    for model in MODELS:
        runs = {p: load_pair(data, p, model) for p in PROJECTS}
        folds = {}
        for destination, (held, audit) in runs.items():
            (source,) = PROJECTS.keys() - {destination}
            choices, receipt = fit_select(
                runs[source][0], {k: pair[0].features() for k, pair in held.items()}
            )
            folds[destination] = {
                "trained_on": source,
                "audit": audit,
                **score(held, choices, receipt),
            }
        report["cross_project"][model] = folds
    for p in PROJECTS:
        if len({report["cross_project"][m][p]["roster_sha256"] for m in MODELS}) != 1:
            raise ValueError("model rosters differ")
    report["aime"] = aime(data)
    report["arc"] = arc(data)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT / "work/opt-any/upstream")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = analyze(read_inputs(args.repo))
    output = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.check:
        if output != (ROOT / "evidence/upstream/gepa/transfer.json").read_text():
            raise SystemExit("archive evidence mismatch")
        print("Verified the GEPA coding, AIME and ARC archive analyses.")
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
