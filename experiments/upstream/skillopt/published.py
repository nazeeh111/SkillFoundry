"""Check SkillOpt's published cost denominators and possible LiveMath hit counts.

Source: Yang et al., arXiv:2605.23904v2, Tables 1 and 6 and section 4.4.
Numbers are integer tenths of percentage points or of millions of tokens.
"""

import argparse
import json
from fractions import Fraction
from pathlib import Path

from .stats import table_one

ROWS = (
    # Task, direct baseline, direct checkpoint, train M, published M per point.
    ("SearchQA", 777, 873, 2138, 379),
    ("SpreadsheetBench", 418, 807, 214, 6),
    ("OfficeQA", 331, 721, 208, 11),
    ("DocVQA", 788, 912, 1882, 464),
    ("LiveMath", 376, 669, 232, 36),
    ("ALFWorld", 836, 955, 593, 159),
)
LIVE = {"direct": [376, 669], "codex": [352, 784], "claude_code": [408, 565]}


def hits(tenths, count):
    """Closed rounding intervals admit either convention for an exact half."""
    return [k for k in range(count + 1) if abs(2000 * k - 2 * count * tenths) <= count]


def row(baseline, final, tokens, quoted):
    # Allow both test percentages and both token fields to vary by half a last digit.
    # The possible difference of two independently rounded percentages has radius 0.1.
    gain = final - baseline
    if gain <= 1:
        raise ValueError("Gain must stay positive after rounding")
    low = Fraction(2 * tokens - 1, 2 * (gain + 1))
    high = Fraction(2 * tokens + 1, 2 * (gain - 1))
    possible = low <= Fraction(2 * quoted + 1, 20) and high >= Fraction(2 * quoted - 1, 20)
    return {
        "gain_over_no_skill_pp": gain / 10,
        "training_millions": tokens / 10,
        "reported_millions_per_point": quoted / 10,
        "implied_millions_per_point": round(tokens / gain, 5),
        "range_allowing_rounding": [round(float(v), 5) for v in (low, high)],
        "compatible_with_no_skill_denominator": possible,
    }


def analyze():
    costs = {name: row(*args) for name, *args in ROWS}
    means = table_one()
    check = round(sum(f - b for _, b, f, _, _ in ROWS) / (len(ROWS) * 10), 1)
    if means["direct"]["gain_pp"] != check:
        raise ValueError("direct results inconsistent")
    possible = {}
    for name, (base, final) in LIVE.items():
        possible[name] = {
            str(n): {"no_skill": hits(base, n), "checkpoint": hits(final, n)} for n in (124, 125)
        }
    return {
        "source": "arXiv:2605.23904v2",
        "macro": means,
        "costs": costs,
        "training_millions_across_six": sum(v[3] for v in ROWS) / 10,
        "compatible_cost_rows": sum(
            r["compatible_with_no_skill_denominator"] for r in costs.values()
        ),
        "livemath_if_one_binary_grade_per_item": possible,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = json.dumps(analyze(), indent=2, sort_keys=True) + "\n"
    path = Path(__file__).resolve().parents[3] / "evidence/upstream/skillopt/published.json"
    if not args.check:
        print(output, end="")
    elif path.read_text() != output:
        raise SystemExit("published quantities changed")
    else:
        print("Checked SkillOpt averages, cost ranges and binary-score denominators.")
