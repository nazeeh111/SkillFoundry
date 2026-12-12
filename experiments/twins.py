"""Post hoc intervention twins: identical baseline artifacts, different possible repairs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, replace
from functools import partial
from itertools import combinations
from pathlib import Path

from skillfoundry import Compact, Record, Selector, Strategy, decide, execute
from skillfoundry.core import BITS, digest, name
from skillfoundry.core import DIALECT as D
from skillfoundry.core import GLOSSARY as G
from skillfoundry.core import MERGE as M
from skillfoundry.core import WINDOW as W
from skillfoundry.report import diagnose, symptom
from skillfoundry.suite import SPLITS, _case, audit, cases

from .arms import fresh, phrase_rule
from .infer import frozen
from .study import SEED, dump, read_rows

TWINS = ((D, G), (D | W, D | M), (G | W, G | M), (D | G, D | M))


def paired(directory, planner):
    """No fitting, additional model calls, or selection of favorable test questions."""
    previous = read_rows(directory / "experience.jsonl.gz")
    records = [Record.load(r) for r in previous[:48]]
    config = json.loads((directory / "search.json").read_text())["selector"]
    predictor = Selector(records, Strategy(**config["strategy"]))
    if digest(predictor.describe()) != digest(config):
        raise ValueError("wrong fitted policy")
    arms = {
        "targeted": predictor,
        "fresh": fresh,
        "rule": phrase_rule,
        "none": partial(predictor.choose, schedule=()),
    }
    uniform = []
    for a, b in combinations(BITS, 2):
        label = "schedule-" + name(a | b)
        arms[label] = partial(predictor.choose, schedule=(a, b))
        uniform.append(label)

    chosen = {}
    variants = {}
    for ix, original in enumerate(cases("hard")[::2], SPLITS["hard"][0]):
        base_set = set()
        for key in sorted({m for pair in TWINS for m in pair}):
            example = _case(ix, "Seattle", key, SEED)
            job = replace(example.job, request=original.job.request)
            if original.expected != example.expected:
                raise ValueError("the twin changed the reference")
            variants[(ix, key)] = replace(example, job=job)
            base = execute(job, 0, planner)
            base_set.add(digest(asdict(base)))
            for arm, policy in arms.items():
                decision = decide(
                    policy, symptom(job, base), lambda b, j=job, y=base: diagnose(j, y, planner, b)
                )
                chosen[(ix, key, arm)] = decision
        if len(base_set) != 1:
            raise ValueError("observably different native answers")
    seal = digest([[i, k, a, asdict(d)] for (i, k, a), d in chosen.items()])
    graded = {k: audit(case, planner) for k, case in variants.items()}
    results = {}
    for first, second in TWINS:
        measures = {a: Counter() for a in arms}
        feasible = 0
        for week in range(*SPLITS["hard"]):
            left, right = graded[week, first], graded[week, second]
            feasible += bool(left.minima and right.minima)
            for arm in arms:
                a, b = chosen[week, first, arm], chosen[week, second, arm]
                measures[arm].update(
                    {
                        "different_transcript": int(a.probes != b.probes),
                        "different_action": int(a.mask != b.mask),
                        "both_correct": int(a.mask in left.passed and b.mask in right.passed),
                        "both_minimal_distinct": int(
                            a.mask != b.mask and a.mask in left.minima and b.mask in right.minima
                        ),
                    }
                )
        summary = {a: dict(v) for a, v in measures.items() if a not in uniform}
        summary["uniform_expectation"] = {
            metric: sum(measures[a][metric] for a in uniform) / len(uniform)
            for metric in measures["targeted"]
        }
        results[f"{name(first)} vs {name(second)}"] = {
            "pairs": 24,
            "both_solvable": feasible,
            "counts": summary,
        }
    return {
        "stage": "post hoc matched exports",
        "comparisons": results,
        "decision_digest": seal,
        "unique_exports": len(variants),
        "pairs_share_dates": True,
        "planner": planner.model_id,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--responses", type=Path)
    args = p.parse_args()
    model = frozen(args.responses)[0] if args.responses else Compact()
    results = paired(args.directory, model)
    dump(args.out, results)
    for k, r in results["comparisons"].items():
        print(k, r["both_solvable"], r["counts"]["targeted"], r["counts"]["uniform_expectation"])
