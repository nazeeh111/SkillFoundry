"""Secondary analysis on sealed receipts. These contrasts never change the primary run."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import BITS, MENU, Record, decide, name, utility
from skillfoundry.learn import Selector, Strategy

from .analyze import _bootstrap, validate
from .study import EVALUATION, dump, read_rows


def modal(examples, signal, probes):
    same = [r for r in examples if r.signal.symptom == signal.symptom]
    for b, z in probes:
        same = [r for r in same if r.observe(b) == z] or same
    return max(MENU, key=lambda m: (sum(utility(r, m) for r in same), -m.bit_count(), -m))


def _observable(r):
    return Observation(r.uid, r.signs, tuple(m in r.passed for m in MENU))


def trees(train):
    by_symptom = defaultdict(list)
    for r in train:
        by_symptom[r.signal.symptom].append(_observable(r))
    sizes = [m.bit_count() for m in MENU]
    policies = {k: induce(v, depth=2, sizes=sizes) for k, v in by_symptom.items()}
    default = induce(list(map(_observable, train)), depth=2, sizes=sizes)

    def choose(r):
        tree = policies.get(r.signal.symptom, default)
        return MENU[tree.select(r.signs.__getitem__)[0]]

    return choose


def secondary(directory):
    _, rows = validate(directory)
    prefix = [Record.load(row) for row in read_rows(directory / "experience.jsonl.gz")]
    config = json.loads((directory / "search.json").read_text())["selector"]
    initial = prefix[:48]
    model = Selector(initial, Strategy(**config["strategy"]))
    # Enumerating ten unordered pairs is equivalent to averaging twenty orders
    # because these componentwise likelihood updates commute.
    pairs = tuple(combinations(BITS, 2))
    tree = trees(initial)
    archived = defaultdict(list)
    for row in rows:
        r = Record.load(row["record"])
        d = row["predictions"]["targeted"]
        schedule = tuple(b for b, _ in d["probes"])
        if model.choose(r.signal, r.observe, schedule) != d["mask"]:
            raise ValueError("frozen selector failed reconstitution")
        choices = [model.choose(r.signal, r.observe, pair) for pair in pairs]
        entry = (
            row,
            r,
            {
                "targeted": d["mask"],
                "empirical_same_queries": modal(initial, r.signal, d["probes"]),
                "positive_same_queries": row["predictions"]["targeted+h2"]["mask"],
                "empirical_tree": tree(r),
            },
            sum(m in r.passed for m in choices),
        )
        archived[row["stage"]].append(entry)
        if row["stage"] in EVALUATION and row["stage"] != "independent":
            archived["chronological"].append(entry)

    result = {}
    for stage, items in archived.items():
        n = len(items)
        scores = Counter()
        misses = Counter()
        task_counts = defaultdict(list)
        for row, r, actions, hits in items:
            arm = actions["targeted"]
            scores.update({k: int(m in r.passed) for k, m in actions.items()})
            key = row["case"] if stage == "independent" else row["date"]
            task_counts[key].append(10 * int(arm in r.passed) - hits)
            if arm not in r.passed:
                cause = " or ".join(map(name, r.minima)) if r.minima else "unavailable"
                misses[cause + " -> " + name(arm)] += 1
        distribution = tuple(sorted((sum(t), len(t) * 10) for t in task_counts.values()))
        avg = sum(entry[3] for entry in items) / 10
        result[stage] = {
            "n": n,
            "uniform_expected": avg,
            "correct": dict(scores),
            "targeted_minus_expected_pp": round((scores["targeted"] - avg) * 100 / n, 3),
            "paired_ci": _bootstrap(distribution),
            "missed_minimum_to_selected": dict(misses),
        }

    # A second, explicitly post hoc timeline. Refit from already scored earlier
    # records once, then test that policy against its own predecessor.
    candidate = Selector(initial + [r for _, r, _, _ in archived["recovery"]], model.strategy)

    def match(group):
        totals = Counter()
        for _, r, a, _ in group:
            old = a["targeted"] in r.passed
            new = decide(candidate, r.signal, r.observe).mask in r.passed
            totals.update(
                {
                    "previous": int(old),
                    "candidate": int(new),
                    "gain": int(new and not old),
                    "loss": int(old and not new),
                }
            )
        return {"tasks": len(group), **totals}

    check = match(archived["reuse"][:12])
    control = match(archived["reuse"][12:])
    accept = bool(check["gain"] and control["previous"] and not (control["loss"] + check["loss"]))
    result["continual"] = {
        "extra_scored": 24,
        "gate": check,
        "control": control,
        "promoted": accept,
        "earlier_replay": match(archived["recovery"]),
        "later_cases": match(archived["retention"]),
        "new_pairs": match(archived["hard"]),
    }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    evidence = secondary(args.directory)
    dump(args.out, evidence)
    for k in ("chronological", "hard", "continual"):
        print(k, evidence[k])
