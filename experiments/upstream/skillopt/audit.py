"""Reproduce the public aggregate checks without model access or the original test material."""

import json
import math
from pathlib import Path

from . import position, replay, stats

ROOT = Path(__file__).resolve().parents[3] / "evidence/upstream/skillopt"


def histogram(data, n, allowed):
    if (
        set(data) - set(allowed)
        or not all(type(v) is int and v > 0 for v in data.values())
        or sum(data.values()) != n
    ):
        raise ValueError("invalid frequency table")
    return [label for label, count in data.items() for _ in range(count)]


def verify_position(detail, grades, checks):
    n = grades["n"]
    if detail["test_tasks"] != n or set(detail["by_condition"]) != set(replay.ARMS):
        raise ValueError("wrong test roster")
    keys = histogram(detail["key_position_counts"], n, position.LETTERS)
    transitions = detail["transitions"]
    both = transitions.get("both_invalid", 0)
    if (
        set(transitions)
        - {"same_valid", "both_invalid", "became_valid", "became_invalid", "changed_valid"}
        or any(type(x) is not int or x < 0 for x in transitions.values())
        or sum(transitions.values()) != n
        or both > grades["both_failed"]
        or grades["both_correct"] > transitions.get("same_valid", 0)
        or grades["recovered"] + grades["regressed"] > n - both - transitions.get("same_valid", 0)
    ):
        raise ValueError("inconsistent transitions")
    changes = detail["validity_changes"]
    changed_valid = transitions.get("changed_valid", 0)
    remaining = 0
    for outcome, transition in (("recovered", "became_valid"), ("regressed", "became_invalid")):
        count = changes[outcome]
        if type(count) is not int or not 0 <= count <= min(
            grades[outcome], transitions.get(transition, 0)
        ):
            raise ValueError("invalid correctness count on validity changes")
        remaining += grades[outcome] - count
    if remaining > changed_valid:
        raise ValueError("too many correctness changes among valid predictions")
    for arm, direction, missing in zip(
        replay.ARMS, ("old_correct", "new_correct"), ("became_valid", "became_invalid"), strict=True
    ):
        expected = detail["by_condition"][arm]
        predictions = histogram(expected["predictions"], n, position.LETTERS + position.INVALID)
        reference = position.reference(predictions, keys, grades[direction])
        if reference != expected:
            raise ValueError("position diagnostic mismatch")
        invalid = predictions.count(position.INVALID)
        if (
            both + transitions.get(missing, 0) != invalid
            or checks[arm]["invalid_native_labels"] != invalid
            or not 0 <= checks[arm]["final_tag_correct"] <= checks[arm]["final_tag"] <= n
            or not 0 <= checks[arm]["at_token_cap"] <= n
        ):
            raise ValueError("invalid response counts")


def verify_campaign(campaign, costs, closure):
    if (
        campaign["records_sha256"] != closure["records_sha256"]
        or campaign["counted_calls"] != closure["calls"]
        or not campaign["all_earlier_receipts_unchanged"]
    ):
        raise ValueError("campaign commitment differs")
    total = 0
    for phase in campaign["stages"]:
        parts = phase["completed"]
        if (
            set(parts) != set(replay.ARMS)
            or any(len(block) != phase["streams_per_condition"] for block in parts.values())
            or sum(s["calls"] for group in parts.values() for s in group) != phase["calls"]
        ):
            raise ValueError("invalid shard accounting")
        total += phase["calls"]
    if total != closure["calls"] or set(costs) != set(replay.ARMS):
        raise ValueError("wrong run totals")
    for arm, record in costs.items():
        rows = [row for stage in campaign["stages"] for row in stage["completed"][arm]]
        for field in ("calls", "input_tokens", "output_tokens"):
            if sum(row[field] for row in rows) != record[field]:
                raise ValueError("wrong per-condition totals")
        if not math.isclose(
            math.fsum(r["seconds"] for r in rows),
            record["seconds"],
            abs_tol=0.0005 * (1 + len(rows)),
            rel_tol=0,
        ):
            raise ValueError("worker times differ beyond display rounding")


def main():
    def read(name):
        return json.loads((ROOT / (name + ".json")).read_bytes())

    summary, closure, detail = map(read, ("summary", "closure", "position"))
    stats.verify(summary)
    if (
        set(summary["scores"]) != {"val", "test", "test_overlap"}
        or detail["closure"] != closure
        or closure["calls"] != 284
        or closure["configuration"] != replay.digest(summary["protocol"])
        or closure["worker"] != summary["binary_sha256"]
        or summary["protocol"]["weights_sha256"] != replay.WEIGHTS
        or summary["protocol"]["prompt_sha256"] != replay.PROMPTS
    ):
        raise ValueError("protocol mismatch")
    verify_position(detail, summary["scores"]["test"], summary["test_answer_checks"])
    verify_campaign(read("campaign"), summary["costs_including_validation"], closure)
    print(
        "Verified paired outcomes, gate, position histograms, exact random pairing and call totals."
    )


if __name__ == "__main__":
    main()
