"""Post hoc sensitivity to explicit missing generation and log flags in public ledgers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from skillfoundry.core import digest

from .software import PINS, REV, materialize, project, vector
from .workload import CUTOFF, grade, ratings, seal


def gaps(root, tasks, outcomes):
    """Only successes and explicitly flagged gaps are enumerated by each alternative."""
    seen = {v: set() for v in ("no_generation", "no_logs")}
    summary = {}
    for arm in tuple(outcomes)[1:]:
        doc = json.loads((root / (PINS[arm][0] + ".result")).read_bytes())
        if set(doc) != {"resolved", "no_generation", "no_logs"}:
            raise ValueError("unexpected upstream result schema")
        fields = {key: set(ids) for key, ids in doc.items()}
        union = set.union(*fields.values())
        if not union <= tasks.keys() or len(union) != sum(len(ids) for ids in doc.values()):
            raise ValueError("unknown, duplicate or conflicting result flags")
        for field, ids in seen.items():
            ids.update(fields[field])
        summary[arm] = {
            **{k: len(v) for k, v in fields.items()},
            "unlisted": len(tasks) - len(union),
        }
    return summary, seen


def regrade(tasks, outcomes, dates, difficulty, exclude):
    """Remove the flagged IDs from both fitting and evaluation, then rebuild every fold."""
    ordered = sorted(tasks.keys() - exclude, key=lambda k: (dates[k], k))
    features = {k: vector(tasks[k]) for k in ordered}
    results = tuple(outcomes.values())

    def choose(past, test):
        history = {k: tuple(k in arm for arm in results) for k in past}
        return seal(past, test, features, history, tuple(outcomes))[0]

    past = [k for k in ordered if dates[k] < CUTOFF]
    test = [k for k in ordered if dates[k] >= CUTOFF]
    forward = choose(past, test)
    projects = {}
    for repo in sorted({project(k) for k in ordered}):
        train = sorted(k for k in ordered if project(k) != repo)
        holdout = sorted(k for k in ordered if project(k) == repo)
        projects.update(choose(train, holdout))
    return {
        "excluded": len(exclude),
        "excluded_digest": digest(sorted(exclude)),
        "by_project": grade(projects, results, difficulty),
        "chronological": grade(forward, results, difficulty),
    }


def evaluate(root, fetch=False):
    tasks, results, _ = materialize(root, fetch)
    difficulty, dates = ratings(root, fetch, tasks)
    checked = {k: v for k, v in results.items() if k != "tools"}
    details, flags = gaps(root, tasks, checked)
    if len(flags["no_generation"]) != 3 or len(flags["no_logs"]) != 1:
        raise ValueError("upstream gap count changed")
    study = {"revision": REV, "anchor": len(tasks), "counts": details}
    for key, exclude in [
        ("omit_missing_log", flags["no_logs"]),
        ("omit_all_flags", set.union(*flags.values())),
    ]:
        study[key] = regrade(tasks, checked, dates, difficulty, exclude)
    return study


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("work/swe"))
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("work/swe/coverage.json"))
    args = parser.parse_args()
    audit = evaluate(args.cache, args.fetch)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(audit["counts"])
    for key in ("omit_missing_log", "omit_all_flags"):
        for part in ("by_project", "chronological"):
            outcome = audit[key][part]
            print(key, part, outcome["tasks"], outcome["resolved"], outcome["adaptive_minus_fixed"])
