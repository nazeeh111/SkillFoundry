"""Recompute published macro gains and paired uncertainty without model access."""

from __future__ import annotations

import json
from collections import Counter
from math import comb
from pathlib import Path


def table_one():
    """GPT-5.5, Yang et al., arXiv:2605.23904v2, Table 1. Numbers in tenths of a point."""
    # SearchQA, SpreadsheetBench, OfficeQA, DocVQA, LiveMath, then ALFWorld if applicable.
    rows = {
        "direct": ([777, 418, 331, 788, 376, 836], [873, 807, 721, 912, 669, 955]),
        "codex": ([818, 275, 383, 872, 352], [873, 850, 511, 922, 784]),
        "claude_code": ([819, 221, 576, 866, 408], [859, 804, 715, 901, 565]),
    }
    return {
        arm: {
            "benchmarks": len(base),
            "no_skill_pct": round(sum(base) / (10 * len(base)), 1),
            "skill_pct": round(sum(final) / (10 * len(base)), 1),
            "gain_pp": round((sum(final) - sum(base)) / (10 * len(base)), 1),
        }
        for arm, (base, final) in rows.items()
    }


def paired(pairs):
    """Exact percentile bootstrap by convolution of the empirical paired difference."""
    counts = Counter(pairs)
    n = len(pairs)
    if n == 0 or counts.keys() - {(0, 0), (0, 1), (1, 0), (1, 1)}:
        raise ValueError("Expected nonempty binary outcome pairs")
    wins, losses, both = counts[0, 1], counts[1, 0], counts[1, 1]
    discordant = wins + losses
    tail = sum(comb(discordant, i) for i in range(min(wins, losses) + 1))
    p_value = min(1, 2 * tail / 2**discordant)
    # Count all n**n ordered resamples using integer coefficients.
    distribution = Counter({0: 1})
    for _ in range(n):
        next_step = Counter()
        for value, mass in distribution.items():
            next_step[value - 1] += mass * losses
            next_step[value] += mass * (n - discordant)
            next_step[value + 1] += mass * wins
        distribution = next_step

    def quantile(percentile):
        running = 0
        for value, count in sorted(distribution.items()):
            running += count
            if 40 * running >= percentile * n**n:
                return round(100 * value / n, 4)

    return {
        "n": n,
        "old_correct": losses + both,
        "new_correct": wins + both,
        "recovered": wins,
        "regressed": losses,
        "both_correct": both,
        "both_failed": counts[0, 0],
        "delta_pp": round(100 * (wins - losses) / n, 4),
        "paired_percentile95_pp": [quantile(1), quantile(39)],
        "exact_two_sided_mcnemar_p": round(p_value, 8),
    }


def verify(report):
    sections = report["scores"]
    for name, block in sections.items():
        pairs = [(0, 1)] * block["recovered"] + [(1, 0)] * block["regressed"]
        pairs += [(1, 1)] * block["both_correct"] + [(0, 0)] * block["both_failed"]
        if (
            paired(pairs) != block
            or len(pairs) != {"test": 125, "val": 17, "test_overlap": 124}[name]
        ):
            raise ValueError(f"Inconsistent paired summary for {name}")
    val, test = sections["val"], sections["test"]
    accepted = val["new_correct"] > val["old_correct"]
    expected = test["new_correct" if accepted else "old_correct"]
    if report["validation_gate"] != ("accept_new_best" if accepted else "reject"):
        raise ValueError("Gate inconsistent with validation scores")
    if report["gate_selected_test_correct"] != expected:
        raise ValueError("Deployment inconsistent with gate")
    for detail in report["costs_including_validation"].values():
        if detail["calls"] != val["n"] + test["n"]:
            raise ValueError("Incomplete accounting")


if __name__ == "__main__":
    print("Re-aggregation of published values (no new inference)")
    print(json.dumps(table_one(), indent=2))
    release = Path(__file__).resolve().parents[3] / "evidence/upstream/skillopt/summary.json"
    check = json.loads(release.read_text())
    verify(check)
    print("Local checkpoint transfer, paired counts and gate verified")
    print(json.dumps(check["scores"]["test"], indent=2))
