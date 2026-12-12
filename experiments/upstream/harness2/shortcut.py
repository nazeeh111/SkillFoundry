"""Post hoc test of a first-word shortcut on saved, already completed routing runs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from pinned import NIKLAUS, WORK, digest, metadata, require

STAGES = ("base1", "inv1", "dom1", "agg1")
LABELS = {"analyze", "draft", "research", "review"}


def read_results(aggregate, identifiers):
    require(
        aggregate["tasks"] == len(identifiers) == 100
        and aggregate["calls"] == 400
        and aggregate["split"] == NIKLAUS
        and aggregate["order_sha256"] == digest(identifiers),
        "not a complete run on the pinned roster",
    )
    for base in sorted(WORK.glob("routing-*/executions/route-oc-agg1")):
        if not (base / "case-099/agg1/answer.txt").is_file():
            continue
        try:
            rows = [
                {s: (base / f"case-{i:03d}" / s / "answer.txt").read_text("utf-8") for s in STAGES}
                for i in range(len(identifiers))
            ]
        except FileNotFoundError:
            continue
        predictions = [r[s] for r in rows for s in STAGES]
        if digest(predictions) == aggregate["prediction_sha256"]:
            require(set(predictions) <= (LABELS | {"invalid"}), "invalid routing label")
            return rows
    raise ValueError("no complete local run matches the aggregate")


def audit(aggregate):
    ids = metadata("lab_split.json")["test"]
    choices = read_results(aggregate, ids)
    lexical = []
    for key, row in zip(ids, choices, strict=True):
        word = key.split("/")[1].partition("-")[0].lower()
        lexical.append(word in LABELS)
        row["word_only"] = word if word in LABELS else "invalid"
        row["word_or_base"] = word if word in LABELS else row["base1"]
        row["word_or_composition"] = word if word in LABELS else row["agg1"]
        labels = [row[s] for s in STAGES[:-1] if row[s] in LABELS]
        row["vote"] = max(labels, key=labels.count) if labels else "invalid"
    seal = digest(choices)
    truth = {r["id"]: r["work_type"] for r in metadata("task_profile.json")}
    hits = [
        {k: int(v == truth[key]) for k, v in row.items()}
        for key, row in zip(ids, choices, strict=True)
    ]
    require(digest(choices) == seal, "grade changed a decision")

    def summarize(subset):
        successes = {s: sum(h[s] for h in subset) for s in hits[0]}
        paired = {}
        for mode in ("base1", "inv1", "word_or_base", "word_or_composition"):
            values = Counter(h["agg1"] - h[mode] for h in subset)
            paired[mode] = {"composition_gains": values[1], "composition_losses": values[-1]}
        return {"identifiers": len(subset), "correct": successes, "comparisons": paired}

    full = summarize(hits)
    require(
        all(full["correct"][s] == n for s, n in aggregate["correct"].items())
        and full["correct"]["word_only"] == aggregate["first_word_correct"]
        and sum(lexical) == aggregate["first_word_is_label"],
        "headline totals differ",
    )
    return {
        "prediction_sha256": aggregate["prediction_sha256"],
        "posthoc_decisions": seal,
        "overall": full,
        "first_word_is_label": summarize([s for ok, s in zip(lexical, hits) if ok]),
        "other_titles": summarize([s for ok, s in zip(lexical, hits) if not ok]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aggregate", type=Path)
    result = audit(json.loads(parser.parse_args().aggregate.read_text("utf-8")))
    print(json.dumps(result, indent=2, sort_keys=True))
