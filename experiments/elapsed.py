"""Post hoc sensitivity of learned restart decisions to elapsed-time measurements."""

from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import asdict
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import digest

from . import retry


def token_only(data, training, held, grades):
    """Discard both elapsed time and its indirect contribution to throughput."""
    retry.require(not set(training) & set(held), "reused case")
    prior = [r for t in training for r in data[t]]
    retry.require({r.identity for r in prior} == grades.keys(), "unexpected training feedback")
    lo, hi = statistics.quantiles((r.tokens for r in prior), n=3, method="inclusive")

    def signals(run):
        return (-1 if run.tokens < lo else 1 if run.tokens > hi else 0,)

    examples = []
    for t in training:
        for a, b in retry.PAIRS:
            left, right = data[t][a], data[t][b]
            examples.append(
                Observation(
                    digest([t, left.identity, right.identity]),
                    signals(left),
                    (grades[left.identity], grades[right.identity]),
                )
            )
    tree = induce(examples, min_leaf=36, depth=2)
    actions = {}
    for t in held:
        actions[t] = [tree.select(signals(run).__getitem__)[0] for run in data[t]]
    return {"cuts": [lo, hi], "tree": asdict(tree), "test": actions}


def sensitivity(raw, root):
    bound, families, train, test, data, previous = retry.freeze(raw, root / "retry-seal.json")
    retry.require(bound == retry.EXPECTED_DECISIONS, "primary decisions changed")
    past = retry.grades(raw, train)
    controls = {m: token_only(data[m], train, test, past[m]) for m in retry.MODELS}
    stamp = retry.seal(root / "token-seal.json", {"base": bound, "controls": controls})
    print("Sealed token-only retry decisions", stamp, flush=True)
    win = retry.grades(raw, test)
    weights, _, _ = retry.baseline(raw, families)
    rows = {}
    for m in retry.MODELS:
        comparator = controls[m]
        diffs = {}
        weighted = {}
        changes = 0
        original = 0
        rescues = losses = extra = 0
        time_check = {}
        for label, block in (("fit", train), ("test", test)):
            ts = [r.elapsed for t in block for r in data[m][t]]
            time_check[label] = {
                "attempts": len(ts),
                "median_seconds": statistics.median(ts),
                "maximum_seconds": max(ts),
                "over_one_day": sum(v > 86400 for v in ts),
            }
        for t in test:
            r = data[m][t]
            answer = [win[m][run.identity] for run in r]
            first = comparator["test"][t]
            changes += sum(
                a != b["tree"] for a, b in zip(first, previous[m]["test"][t], strict=True)
            )
            delta = 0
            for i, j in retry.PAIRS:
                native = answer[i]
                final = answer[j] if first[i] else native
                original += native
                delta += final - native
                rescues += final and not native
                losses += native and not final
                extra += first[i]
            diffs[t] = (delta, 12)
            if t in weights:
                weighted[t] = (weights[t] * delta / 12, weights[t])
        rows[m] = {
            "seconds": time_check,
            "first_attempts_routed_differently": changes,
            "token_limits": comparator["cuts"],
            "policy": comparator["tree"],
            "original": original / 12,
            "correct": (original + rescues - losses) / 12,
            "rescued": rescues / 12,
            "lost": losses / 12,
            "retries": extra / 12,
            "completion_gain": retry.cluster_interval(diffs, families),
            "workload_fraction_saved": retry.cluster_interval(weighted, families),
        }
    return {
        "source": retry.BLOB,
        "original_commitment": bound,
        "posthoc_commitment": stamp,
        "models": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("work/human"))
    args = parser.parse_args()
    raw = retry.materialize(args.work, False)
    result = sensitivity(raw, args.work)
    path = args.work / "elapsed.json"
    path.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n", "utf-8")
    print("Saved", path, digest(result))


if __name__ == "__main__":
    main()
