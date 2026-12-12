"""Post-score decomposition of query choice, action choice and joint failures."""

from __future__ import annotations

import argparse
import random
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

from skillfoundry.core import digest, name
from skillfoundry.suite import HELD, SPLITS, _case

from .analyze import _bootstrap, minimum, paired, success, validate
from .study import EVALUATION, dump

# Two question rules crossed with two ways to turn a transcript into an action.
CELLS = ("fresh", "fixed-probes", "targeted+h2", "targeted")


def factorial(rows):
    """Hold exact observed signs fixed while changing the decision rule."""
    by_day = defaultdict(list)
    for row in rows:
        p = row["predictions"]
        for a, b in (CELLS[:2], CELLS[2:]):
            if p[a]["probes"] != p[b]["probes"]:
                raise ValueError("not the same transcript")
        a, b, c, d = (int(success(row, key)) for key in CELLS)
        by_day[row["date"]].append(d - c - b + a)
    groups = tuple(sorted((sum(xs), len(xs)) for xs in by_day.values()))
    return {
        "n": len(rows),
        "scores": {key: sum(success(row, key) for row in rows) for key in CELLS},
        "decoder_given_default": paired(rows, CELLS[1], CELLS[0]),
        "decoder_given_targeted": paired(rows, CELLS[3], CELLS[2]),
        "target_given_composition": paired(rows, CELLS[2], CELLS[0]),
        "target_given_decoder": paired(rows, CELLS[3], CELLS[1]),
        "interaction_pp": round(100 * sum(x for x, _ in groups) / len(rows), 3),
        "date_bootstrap_ci95_pp": _bootstrap(groups),
    }


def decompose(rows):
    def grade(row, arm):
        if not success(row, arm):
            return "miss"
        return "minimum" if row["predictions"][arm]["mask"] in minimum(row) else "extra"

    outcomes = ("miss", "extra", "minimum")
    counts = {a: dict.fromkeys(outcomes, 0) for a in outcomes}
    for row in rows:
        if 0 not in row["record"]["passed"]:
            counts[grade(row, "targeted")][grade(row, "random")] += 1
    return {
        "rows": "targeted",
        "columns": "random",
        "native_failures": sum(sum(v.values()) for v in counts.values()),
        "counts": counts,
    }


def combinations(rows, seed):
    """Identify held-out input perturbations by regeneration, independently of grades."""
    start, stop = SPLITS["hard"]
    treatments = [HELD[i % len(HELD)] for i in range(stop - start)]
    random.Random(seed + start).shuffle(treatments)
    index = {}
    for week, m in enumerate(treatments, start):
        for city in ("Seattle", "New York"):
            c = _case(week, city, m, seed)
            index[c.uid] = (name(m), digest(asdict(c.job)))
    grouped = defaultdict(list)
    if set(index) != {r["case"] for r in rows}:
        raise ValueError("incorrect hard-case roster")
    for row in rows:
        treatment, signature = index[row["case"]]
        if signature != row["job_sha256"]:
            raise ValueError("wrong treatment")
        grouped[treatment].append(row)
    result = {}
    for key, block in grouped.items():
        joint = [r for r in block if minimum(r) and all(m.bit_count() == 2 for m in minimum(r))]
        result[key] = {
            "n": len(block),
            "solvable": sum(bool(minimum(r)) for r in block),
            "needs_pair": len(joint),
            "correct": {
                a: sum(success(r, a) for r in block) for a in (*CELLS, "rule", "random", "history")
            },
            "joint_correct": {
                a: sum(success(r, a) for r in joint) for a in ("targeted", "random", "fresh")
            },
            "chosen": dict(Counter(name(r["predictions"]["targeted"]["mask"]) for r in block)),
            "inspected": dict(
                Counter(
                    "+".join(name(b) for b, _ in r["predictions"]["targeted"]["probes"])
                    for r in block
                )
            ),
        }
    return result


def diagnose(folder):
    manifest, ledger = validate(folder)
    dated = [row for row in ledger if row["stage"] in EVALUATION and row["stage"] != "independent"]
    hard = [row for row in dated if row["stage"] == "hard"]
    return {
        "ledger": manifest["audit_sha256"],
        "dated": factorial(dated),
        "hard": factorial(hard),
        "minimum_table": decompose(dated),
        "input_combinations": combinations(hard, manifest["seed"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    outcome = diagnose(args.directory)
    dump(args.out, outcome)
    print(outcome["dated"])
    print(outcome["minimum_table"])
