"""External transfer check. Read only pinned result ledgers, never patches or trajectories."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import shutil
import statistics
import subprocess
import urllib.request
from dataclasses import asdict
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import digest

REV = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
PINS = {
    "mini": (
        "20250726_mini-v1.0.0_claude-sonnet-4-20250514",
        "e7c3bd165ec27a42934e142f1088956e6f3102463805e54bde8d45ba05a8ee63",
        "a9bff85714e0073a41afa11913e098015b6f17fb39f20eb8e1b58af0c8aa6ef8",
    ),
    "swe-agent": (
        "20250522_sweagent_claude-4-sonnet-20250514",
        "7aff3cfcbfe5eac6239982f5eb55e3e34387ed0e93b5a41b880b235e39cc4355",
        "652f2cf92f9a9b1c91ffb77da03bf94a139a6f98ce859f3910c1bd22695b01a8",
    ),
    "openhands": (
        "20250524_openhands_claude_4_sonnet",
        "14bc7bdfcf3201976fd39c15f23905b112d2ed35ecbebfe656368935e34895d8",
        "ab05dd08d732dc23643b58a5d3d056a11f0b9c1fe30f90deb2631b94848b58b0",
    ),
    "moatless": (
        "20250611_moatless_claude-4-sonnet-20250514",
        "4ac4b95d09c22f0c6ebd73783a84d4578df749d27799983b7a6995f2f19c7f72",
        "55e73d99dcbc0e8d9bb9cc95d95119894158b620ddf5efc05b860fdecfda4dc9",
    ),
    "tools": (
        "20250522_tools_claude-4-sonnet",
        "e72cdc7a4d9ce6d04f61cea1920c26448aae403ea3100fda2c13cd3013533e62",
        "28e7b5f02cb7a0977719721d6dd4a878e7b23794d30415571dc102cc91c9a998",
    ),
}


def materialize(root, fetch):
    def check(file, suffix, expected):
        if not file.exists() and fetch:
            endpoint = f"repos/SWE-bench/experiments/contents/evaluation/verified/{slug}/{suffix}?ref={REV}"
            accept = "application/vnd.github.raw+json"
            if shutil.which("gh"):
                data = subprocess.check_output(
                    ["gh", "api", "--hostname", "github.com", endpoint, "-H", f"Accept: {accept}"],
                    timeout=60,
                )
            else:
                request = urllib.request.Request(
                    f"https://api.github.com/{endpoint}", headers={"Accept": accept}
                )
                with urllib.request.urlopen(request, timeout=40) as stream:
                    data = stream.read(2**20)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("upstream response digest mismatch")
            file.write_bytes(data)
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"wrong artifact: {file.name}")
        return data

    root.mkdir(parents=True, exist_ok=True)
    table = {}
    diagnostic = {}
    for name, (slug, sha, meta_sha) in PINS.items():
        meta = check(root / (slug + ".yaml"), "metadata.yaml", meta_sha)
        if b"claude-4-sonnet-20250514" not in meta or b"attempts: 1" not in meta:
            raise ValueError("different model or retry count")
        if name == "mini":
            baseline = json.loads(check(root / "mini.json", "per_instance_details.json", sha))
            if len(baseline) != 500:
                raise ValueError("unexpected anchor size")
            table[name] = {k for k, v in baseline.items() if v["resolved"]}
        else:
            data = json.loads(check(root / (slug + ".result"), "results/results.json", sha))
            table[name] = set(data["resolved"])
            if not table[name] <= baseline.keys():
                raise ValueError("unmatched task")
            diagnostic[name] = {k: len(data[k]) for k in ("no_generation", "no_logs")}
    return baseline, table, diagnostic


def vector(data):
    # No test outcome. All three measurements already exist after one native attempt.
    return data["api_calls"], data["cost"], data["cost"] / max(1, data["api_calls"])


def project(uid):
    return uid.rsplit("-", 1)[0]


def classify(rows, choices):
    groups = sorted({project(k) for k in rows})
    folds = {}
    for group in groups:
        prior = sorted(k for k in rows if project(k) != group)
        test = sorted(k for k in rows if project(k) == group)
        limits = [
            statistics.quantiles(col, n=3, method="inclusive")
            for col in zip(*(vector(rows[k]) for k in prior))
        ]

        def signs(uid, thresholds=limits):
            return tuple(
                -1 if x < lo else 1 if x > hi else 0
                for x, (lo, hi) in zip(vector(rows[uid]), thresholds)
            )

        def score(uid):
            return tuple(uid in s for s in choices.values())

        train = [Observation(k, signs(k), score(k)) for k in prior]
        adaptive = induce(train, depth=2, min_leaf=12)
        fixed = induce(train, depth=0)
        # Seal choices before grading the held-out project.
        picks = {k: adaptive.select(signs(k).__getitem__) for k in test}
        fixed_id = fixed.fallback
        labels = tuple(choices)
        base = {
            "tasks": len(test),
            "fixed_choice": labels[fixed_id],
            "policy": asdict(adaptive),
            "training_cases": len(prior),
            "choices": digest(picks),
            "actions": dict(collections.Counter(labels[m] for m, _ in picks.values())),
            "queries": sum(len(t) for _, t in picks.values()),
        }
        counts = collections.Counter()
        for uid in test:
            truth = score(uid)
            act = picks[uid][0]
            for key, m in (("fixed", fixed_id), ("adaptive", act)):
                counts[key] += truth[m]
                counts[key + "_rescues"] += truth[m] and not truth[0]
                counts[key + "_losses"] += truth[0] and not truth[m]
            counts["native"] += truth[0]
            counts["oracle"] += any(truth)
            counts["adaptive_over_fixed"] += truth[act] and not truth[fixed_id]
            counts["fixed_over_adaptive"] += truth[fixed_id] and not truth[act]
        folds[group] = {**base, **counts}

    total = {k: sum(x[k] for x in folds.values()) for k in (*counts, "tasks", "queries")}
    macro = {
        k: round(100 * statistics.mean(f[k] / f["tasks"] for f in folds.values()), 4)
        for k in ("native", "adaptive", "fixed", "oracle")
    }
    rng = random.Random(893)
    effects = []
    for _ in range(5000):
        sample = rng.choices(list(folds.values()), k=len(folds))
        effects.append(
            100 * sum(x["adaptive"] - x["fixed"] for x in sample) / sum(x["tasks"] for x in sample)
        )
    effects.sort()
    return {
        "names": list(choices),
        "by_project": folds,
        "totals": total,
        "project_macro_pct": macro,
        "adaptive_minus_fixed_cluster_ci": [round(effects[i], 4) for i in (124, 4874)],
    }


def evaluate(root, fetch=False):
    tasks, choices, missing = materialize(root, fetch)
    checked = {k: v for k, v in choices.items() if k != "tools"}
    return {
        "revision": REV,
        "model_tag": "claude-4-sonnet-20250514",
        "resolved": {k: len(v) for k, v in choices.items()},
        "reported_metadata_gaps": missing,
        "baseline_usage": {
            "usd_as_reported": round(sum(v["cost"] for v in tasks.values()), 8),
            "calls": sum(v["api_calls"] for v in tasks.values()),
        },
        "checked": classify(tasks, checked),
        "including_unchecked_tools": classify(tasks, choices),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=Path("work/swe"))
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--out", type=Path, default=Path("work/swe/results.json"))
    args = p.parse_args()
    evidence = evaluate(args.cache, args.fetch)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    for cohort in ("checked", "including_unchecked_tools"):
        print(cohort, {k: v for k, v in evidence[cohort].items() if k != "by_project"})
