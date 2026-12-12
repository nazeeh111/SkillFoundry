"""Paired sensitivity analysis for minimality and editing work, by evaluation window."""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from .analyze import _bootstrap, _group, edits, minimum, validate
from .study import EVALUATION, dump


def paired_measure(rows, control, measure):
    effects = defaultdict(list)
    for row in rows:
        effects[_group(row)].append(measure(row, "targeted") - measure(row, control))
    observations = tuple(sorted((sum(d), len(d)) for d in effects.values()))
    return {
        "delta": sum(d for d, _ in observations),
        "cases": len(rows),
        "per_100": round(100 * sum(d for d, _ in observations) / len(rows), 4),
        "ci95_per_100": _bootstrap(observations),
    }


def minimum_solution(row, arm):
    return int(row["predictions"][arm]["mask"] in minimum(row))


def contrasts(path):
    _, rows = validate(path)
    dated = [r for r in rows if r["stage"] in EVALUATION and r["stage"] != "independent"]
    failed = [r for r in dated if 0 not in r["record"]["passed"]]
    return {
        arm: {
            "minimum_repairs_among_failures": paired_measure(failed, arm, minimum_solution),
            "edits_among_all": paired_measure(dated, arm, edits),
        }
        for arm in (
            "random",
            "fresh",
            "history",
            "rule",
            "fixed-probes",
            "unprobed",
            "skillopt+gepa+h2",
        )
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = contrasts(args.directory)
    dump(args.out, result)
    print(result["random"])
