"""Blind regrade from the input CSV pages, including a wording sensitivity check."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from .analyze import validate
from .assess import effort, reference
from .study import EVALUATION, _stages, dump


def review(directory):
    manifest, ledger = validate(directory)
    groups = _stages()
    held = [r for r in ledger if r["stage"] in EVALUATION]
    observed = {c.uid: asdict(c.job) for s in EVALUATION for c in groups[s]}
    if sorted(r["case"] for r in held) != sorted(observed):
        raise ValueError("assessment coverage mismatch")
    references = {uid: reference(job) for uid, job in observed.items()}
    if any(references[r["case"]] != r["expected"] for r in held):
        raise ValueError("disputed key; stop for independent reconciliation")
    altered = {
        uid: reference({**job, "request": "Find the arithmetic mean."})
        for uid, job in observed.items()
        if "roll up" in job["request"].lower()
    }
    summaries = {}
    for domain, rows in (
        ("chronological", [r for r in held if r["stage"] != "independent"]),
        ("independent", [r for r in held if r["stage"] == "independent"]),
        ("all", held),
    ):
        arms = {}
        for arm in manifest["arms"]:
            counts = Counter()
            for row in rows:
                key = row["case"]
                actual = row["artifacts"][row["predictions"][arm]["artifact"]]["report"]
                counts.update(effort(references[key], actual))
                counts.update(
                    {
                        "correct": int(references[key] == actual),
                        "correct_alternative": int(altered.get(key, references[key]) == actual),
                    }
                )
            arms[arm] = dict(counts)
        summaries[domain] = arms
    return {
        "reference_agreement": len(references),
        "dated_pairs": sum(len(r["entries"]) for r in references.values()),
        "ambiguous_sums_regraded_as_means": sorted(altered),
        "human_time": None,
        "human_participants": 0,
        "blank_actions": sum(effort(r, {})["actions"] for r in references.values()),
        "scope": "Count minimum row edits, statistic changes and value changes. No timing conversion.",
        "by_arm": summaries,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = review(args.directory)
    dump(args.out, result)
    print(result["reference_agreement"], result["dated_pairs"])
    for arm in ("native", "targeted", "random", "rule", "fresh"):
        print(arm, result["by_arm"]["chronological"][arm])
