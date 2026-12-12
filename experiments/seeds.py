"""Repeat the compact experiment on the same calendar with new generation seeds."""

from __future__ import annotations

import argparse
import random
import statistics
from collections import Counter
from dataclasses import asdict
from functools import partial
from itertools import combinations
from pathlib import Path

from skillfoundry import Compact, fit
from skillfoundry.core import BITS, digest, disjoint, name
from skillfoundry.library import STAGES, check_gate, fingerprint
from skillfoundry.suite import SOURCE_SHA, SPLITS, audit, cases

from .analyze import validate
from .arms import DEFAULT, fresh, retrieve
from .study import SEED, Ledger, _source, commit, dump

SEEDS = tuple(range(32))
TARGETS = ("recovery", "reuse", "retention", "hard")
PRIMARY = Path(__file__).resolve().parents[1] / "evidence/compact"


def verify_anchor(decisions):
    """All selected policies, changes, transcripts and artifact hashes must replay."""
    _, ledger = validate(PRIMARY)
    expected = {
        row["case"]: {
            key: {k: d[k] for k in ("probes", "mask", "artifact")}
            for key, d in row["predictions"].items()
            if key in next(iter(decisions.values()))
        }
        for row in ledger
        if row["stage"] != "independent"
    }
    if digest(decisions) != digest(expected):
        raise ValueError("seed 17 does not match the original ledger")


def run_one(seed, ledger):
    groups = {s: cases(s, seed) for s in SPLITS}
    disjoint(*([c.uid for c in group] for group in groups.values()))
    planner = Compact()
    train, valid = ([audit(c, planner) for c in groups[s]] for s in STAGES[:2])
    model, trials = fit(train, valid)

    def fixed(signal, ask):
        return model.choose(signal, ask, DEFAULT[signal.symptom])

    policies = {
        "targeted": model,
        "random": model,
        "fixed-probes": fixed,
        "fresh": fresh,
        "history": partial(retrieve, history=[r for r in train if r.minima]),
    }
    rng = random.Random(seed)
    predictions = {
        c.uid: commit(c.job, planner, policies, tuple(rng.sample(BITS, 2)))
        for stage in (*STAGES[2:], *TARGETS)
        for c in groups[stage]
    }
    seal = digest(predictions)
    ledger.save(f"committed/{seed}", {"predictions": predictions, "trials": trials, "seal": seal})
    if seed == SEED:
        verify_anchor(predictions)
    # No feedback from either gate or any dated evaluation before this point.
    gates = [[audit(c, planner) for c in groups[s]] for s in STAGES[2:]]
    gated = [r.uid for block in gates for r in block]
    choice = {uid: predictions[uid]["targeted"]["mask"] for uid in gated}
    checks = check_gate(*gates, choice)
    blocked = [
        name(b) for b in BITS if not check_gate(*gates, {uid: b for uid in gated})["accepted"]
    ]
    scores = {k: Counter() for k in ("native", *policies, "uniform")}
    n, failed, impossible = 0, 0, 0
    for stage in TARGETS:
        for c in groups[stage]:
            r = audit(c, planner)
            actions = {k: [d["mask"]] for k, d in predictions[c.uid].items()}
            actions["native"] = [0]
            actions["uniform"] = [
                model.choose(r.signal, r.observe, pair) for pair in combinations(BITS, 2)
            ]
            n += 1
            failed += 0 not in r.passed
            impossible += not r.passed
            for label, options in actions.items():
                # Store integer tenths during accumulation.
                factor = 10 // len(options)
                correct = sum(m in r.passed for m in options)
                scores[label].update(
                    {
                        "correct": factor * correct,
                        "minimum": factor * sum(m in r.minima for m in options)
                        if 0 not in r.passed
                        else 0,
                        "hard": factor * correct if stage == "hard" else 0,
                    }
                )
    return {
        "seed": seed,
        "dated": n,
        "native_failures": failed,
        "unsolvable": impossible,
        "pre_score_sha256": seal,
        "strategy": asdict(model.strategy),
        "selector_gate": checks["accepted"],
        "blocked_by": blocked,
        "eligible": bool(checks["accepted"] and not blocked),
        "scores": {arm: {k: v / 10 for k, v in row.items()} for arm, row in scores.items()},
    }


def aggregate(rows):
    if [r["seed"] for r in rows] != list(SEEDS) or any(r["dated"] != 110 for r in rows):
        raise ValueError("incomplete seed series")
    summaries = {}
    for metric in ("correct", "minimum", "hard"):
        deltas = [
            round(r["scores"]["targeted"][metric] - r["scores"]["uniform"][metric], 1) for r in rows
        ]
        denominators = [
            r["native_failures"] if metric == "minimum" else 48 if metric == "hard" else 110
            for r in rows
        ]
        summaries[metric] = {
            "average_counts": {
                arm: round(statistics.mean(r["scores"][arm][metric] for r in rows), 6)
                for arm in rows[0]["scores"]
            },
            "mean_delta": round(statistics.mean(deltas), 6),
            "median_delta": round(statistics.median(deltas), 6),
            "mean_delta_pp": round(
                statistics.mean(100 * x / n for x, n in zip(deltas, denominators, strict=True)), 6
            ),
            "range": [min(deltas), max(deltas)],
            "better": sum(d > 0 for d in deltas),
            "equal": deltas.count(0),
            "worse": sum(d < 0 for d in deltas),
        }
    return {
        "seeds": len(rows),
        "eligible": sum(r["eligible"] for r in rows),
        "strategy_value": sum(r["strategy"]["acquisition"] == "value" for r in rows),
        "targeted_minus_uniform": summaries,
        "runs": rows,
    }


def run(args):
    binding = {
        "seeds": SEEDS,
        "implementation": fingerprint(),
        "experiment": _source(),
        "analysis": digest(Path(__file__).read_text("utf-8")),
        "data": SOURCE_SHA,
        "model": Compact().model_id,
    }
    ledger = Ledger(args.state, binding)
    try:
        todo = [s for s in (SEED, *SEEDS) if ledger.get(f"result/{s}") is None]
        for seed in list(dict.fromkeys(todo))[: args.limit]:
            ledger.save(f"result/{seed}", run_one(seed, ledger))
            print("Closed seed", seed, flush=True)
        rows = [ledger.get(f"result/{s}") for s in SEEDS]
        if None not in rows:
            for row in rows:
                record = ledger.get(f"committed/{row['seed']}")
                if digest(record["predictions"]) != row["pre_score_sha256"]:
                    raise ValueError("missing or changed predictions")
            result = aggregate(rows)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            dump(args.out, {"binding": binding, **result})
            print(result["targeted_minus_uniform"], flush=True)
    finally:
        ledger.db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("work/seeds/summary.json"))
    p.add_argument("--state", type=Path, default=Path("work/seeds/checkpoints.sqlite3"))
    p.add_argument("--limit", type=int)
    args = p.parse_args()
    if args.limit is not None and args.limit < 1:
        p.error("limit must be positive")
    run(args)
