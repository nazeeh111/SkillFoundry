"""Human-rated implementation difficulty of issues left for handoff.

The pre-join plan and the original project-fold hashes are in commit 3eef4e7.
Three extracts of one benchmark are consistency checks, not independent ratings.
Only aggregate results and content digests are released.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import statistics
import subprocess
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import digest

from .software import REV, materialize, project, vector

SOURCES = (
    (
        "The-AI-Alliance/cube-harness",
        "990f6e3d2e9e9deafbfc392ec2dfc8871a43e9a1",
        "cubes/swebench-verified-cube/src/swebench_verified_cube/task_metadata.json",
        "3c7803271659361b1c0567f623c0b4569f14276a923c9449da1903e3fd48a5ab",
    ),
    (
        "kongebra/skills",
        "0dd2eb85674ffbde27c85a6cb337cb53975f6ba8",
        "bench/verified_meta.json",
        "754e5941a714be53ff374688a89b8609e5b40febadce7b2f65b5caf618901736",
    ),
    (
        "Adkid-Zephyr/resolution-audit",
        "aaf8b632e72ee807d89e72277ae6bd76b54e28d7",
        "data/verified_annotations.json",
        "7d292b6a76c9f0245503a071327fb3ccc5cdc5ae72b04d57b9a9803f6d1fac91",
    ),
)
BANDS = ("<15 min fix", "15 min - 1 hour", "1-4 hours", ">4 hours")
METHODS = ("native", "fixed", "adaptive")
CUTOFF = "2021-07-01T00:00:00Z"
REFERENCE = Path(__file__).resolve().parents[1] / "evidence/software/aggregate.json"


def ratings(root, fetch, roster):
    by_id, dates = {}, {}
    for i, (repo, rev, path, sha) in enumerate(SOURCES, start=1):
        file = root / f"ann{i}.json"
        if not file.exists() and fetch:
            endpoint = f"repos/{repo}/contents/{path}?ref={rev}"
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
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("upstream metadata drift")
            file.write_bytes(data)
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("annotation digest mismatch")
        current = {}
        for row in json.loads(data):
            key = row.get("id", row.get("instance_id"))
            if key in current or project(key) != row["repo"].replace("/", "__"):
                raise ValueError("invalid project join")
            current[key] = BANDS.index(row["difficulty"])
            if "created_at" in row:
                stamp = row["created_at"]
                if (
                    datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z").strftime("%Y-%m-%dT%H:%M:%SZ")
                    != stamp
                ):
                    raise ValueError("need canonical UTC timestamps")
                dates[key] = stamp
        if current.keys() != set(roster) or (by_id and by_id != current):
            raise ValueError("inconsistent roster or effort band")
        by_id = current
    if len(by_id) != 500 or dates.keys() != by_id.keys():
        raise ValueError("incomplete join")
    return by_id, dates


def fit_and_predict(past, test, features, history):
    """Receive only past outcomes. Evaluation correctness and difficulty are absent."""
    if set(past) != history.keys() or set(past) & set(test) or len(set(test)) != len(test):
        raise ValueError("outcome leakage or overlapping cases")
    limits = [
        statistics.quantiles(column, n=3, method="inclusive")
        for column in zip(*(features[k] for k in past))
    ]

    def encode(k):
        return tuple(
            -1 if x < lo else 1 if x > hi else 0 for x, (lo, hi) in zip(features[k], limits)
        )

    train = [Observation(k, encode(k), history[k]) for k in past]
    adaptive = induce(train, depth=2, min_leaf=12)
    fixed = induce(train, depth=0)
    return {k: adaptive.select(encode(k).__getitem__) for k in test}, fixed.fallback


def seal(past, test, features, history, names):
    traces, fixed = fit_and_predict(past, test, features, history)
    picks = {k: (0, fixed, traces[k][0]) for k in test}
    return picks, {
        "train": len(past),
        "test": len(test),
        "history": digest(history),
        "fixed_choice": names[fixed],
        "choices": digest(traces),
        "actions": dict(Counter(names[m] for m, _ in traces.values())),
        "queries": sum(len(t) for _, t in traces.values()),
    }


def tails(counts):
    return [sum(counts[i:]) for i in range(len(counts))]


def compare_tails(a, b):
    """First-order comparison for all positive, strictly increasing category weights."""
    delta = [x - y for x, y in zip(tails(a), tails(b), strict=True)]
    if max(delta) == min(delta) == 0:
        relation = "equal"
    elif max(delta) <= 0:
        relation = "lower"
    elif min(delta) >= 0:
        relation = "higher"
    else:
        relation = "crossing"
    return {"unresolved_tail_difference": delta, "burden": relation}


def grade(picks, outcomes, difficulty):
    groups = sorted({project(k) for k in picks})
    cells = {g: [[0] * len(BANDS) for _ in METHODS] for g in groups}
    margins = Counter()
    for uid, actions in picks.items():
        flags = [uid in outcomes[j] for j in actions]
        margins["adaptive_over_fixed"] += flags[2] and not flags[1]
        margins["fixed_over_adaptive"] += flags[1] and not flags[2]
        margins["rescued"] += flags[2] and not flags[0]
        margins["lost"] += flags[0] and not flags[2]
        for i, ok in enumerate(flags):
            cells[project(uid)][i][difficulty[uid]] += int(not ok)
    counts = {
        method: [sum(c[i][b] for c in cells.values()) for b in range(len(BANDS))]
        for i, method in enumerate(METHODS)
    }
    clusters = []
    for g, c in cells.items():
        delta = compare_tails(c[2], c[1])["unresolved_tail_difference"]
        clusters.append((delta, sum(project(uid) == g for uid in picks)))
    samples = [[] for _ in BANDS]
    rng = random.Random(893)
    for _ in range(5000):
        draw = rng.choices(clusters, k=len(groups))
        size = sum(n for _, n in draw)
        for i, out in enumerate(samples):
            out.append(100 * sum(d[i] for d, _ in draw) / size)
    ci = []
    for draws in samples:
        draws.sort()
        ci.append([round(draws[i], 4) for i in (124, 4874)])
    return {
        "tasks": len(picks),
        "projects": len(groups),
        "sealed": digest(picks),
        "population_by_band": [sum(difficulty[k] == b for k in picks) for b in range(len(BANDS))],
        "unresolved": counts,
        "resolved": {m: len(picks) - sum(c) for m, c in counts.items()},
        "margins": dict(margins),
        "adaptive_minus_fixed": {
            **compare_tails(counts["adaptive"], counts["fixed"]),
            "cluster_ci95_tail_pp": ci,
        },
        "adaptive_minus_native": compare_tails(counts["adaptive"], counts["native"]),
    }


def evaluate(root, fetch=False):
    original = json.loads(REFERENCE.read_text())
    if original["revision"] != REV:
        raise ValueError("mismatched archive")
    tasks, all_outcomes, _ = materialize(root, fetch)
    names = tuple(original["checked"]["names"])
    outcomes = tuple(all_outcomes[m] for m in names)
    difficulty, dates = ratings(root, fetch, tasks)
    features = {uid: vector(data) for uid, data in tasks.items()}

    def select(past, test):
        history = {k: tuple(k in col for col in outcomes) for k in past}
        return seal(past, test, features, history, names)

    ordered = sorted(tasks, key=lambda k: (dates[k], k))
    earlier = [k for k in ordered if dates[k] < CUTOFF]
    later = [k for k in ordered if dates[k] >= CUTOFF]
    if (len(earlier), len(later)) != (300, 200):
        raise ValueError("creation date split drift")
    chronological, log = select(earlier, later)
    projected = {}
    for group, expected in original["checked"]["by_project"].items():
        past = sorted(k for k in ordered if project(k) != group)
        test = sorted(k for k in ordered if project(k) == group)
        fold, check = select(past, test)
        if any(check[k] != expected[k] for k in ("fixed_choice", "choices", "actions", "queries")):
            raise ValueError("original decisions did not reproduce")
        projected.update(fold)
    if projected.keys() != tasks.keys():
        raise ValueError("incomplete original folds")
    # Grade only after all assignments are complete. Verify each previous fold.
    for group, expected in original["checked"]["by_project"].items():
        for i, method in enumerate(METHODS):
            hits = sum(k in outcomes[a[i]] for k, a in projected.items() if project(k) == group)
            if hits != expected[method]:
                raise ValueError("original grades differ")
    return {
        "archive": REV,
        "metadata_sha256": [s[-1] for s in SOURCES],
        "rating_digest": digest(difficulty),
        "created_digest": digest(dates),
        "bands": BANDS,
        "names": names,
        "by_project": grade(projected, outcomes, difficulty),
        "chronological": {
            "cutoff": CUTOFF,
            "freeze": log,
            **grade(chronological, outcomes, difficulty),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("work/swe"))
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("work/swe/workload.json"))
    args = parser.parse_args()
    report = evaluate(args.cache, args.fetch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    for key in ("by_project", "chronological"):
        print(key, report[key])
