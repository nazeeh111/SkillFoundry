"""Recalculate scores from pinned, saved GEPA outputs. No notebook code runs."""

import json
import re
from collections import Counter
from math import fsum, isclose
from pathlib import Path


def unique_count(percent, n):
    """Invert two-decimal display only if the denominator identifies a count."""
    (hits,) = [k for k in range(n + 1) if round(100 * k / n, 2) == percent]
    return hits


def aime(artifact: Path):
    notebook = json.loads((artifact / "scripts/generate_figures.ipynb").read_text())
    outputs = notebook["cells"][5]["outputs"]
    if "gpt-41-mini" not in "".join(outputs[0]["data"]["text/markdown"]):
        raise ValueError("wrong paper model")
    html = "".join(outputs[1]["data"]["text/html"])
    rows = [
        re.findall(r"<t[hd][^>]*>([^<]*)</t[hd]>", row)
        for row in re.findall(r"<tr>(.*?)</tr>", html, re.DOTALL)
    ]
    table = {r[0]: dict(zip(rows[0][1:], r[1:], strict=True)) for r in rows[3:]}
    # The paper loader uses 30 AIME-2025 problems repeated five times. These
    # are integer scores implied by the published aggregates, not raw traces.
    n = 30 * 5
    counts = {
        k: unique_count(float(table[k]["AIMEBench"]), n) for k in ("Baseline", "MIPROv2", "GEPA")
    }
    lo, hi = counts["Baseline"], counts["GEPA"]
    # With only margins, GEPA-only successes lie between these Frechet bounds.
    gains = [max(0, hi - lo), min(hi, n - lo)]

    graph = (artifact / "figures/dag_dots/AIMEBench_CoT_gpt-41-mini_GEPA.dot").read_text()
    nodes = re.findall(r'^\s*(\d+) \[label="\d+\\n\(([\d.]+)\)"(.*)\];', graph, re.MULTILINE)
    validation = {int(i): unique_count(float(s), 45) for i, s, _ in nodes}
    winner = max(validation, key=validation.get)
    if [int(i) for i, _, attr in nodes if "fillcolor=cyan" in attr] != [winner]:
        raise ValueError("published and recomputed AIME selections disagree")

    # The saved notebook excludes columns missing for any method. The paper
    # reports a six-column macro mean and a different LiveBench-Math value.
    names = [name for name in table["GEPA"] if name not in {"aggregate", "improvement"}]
    common = [k for k in names if all(row[k] != "-" for row in table.values())]
    scores = {k: float(table["GEPA"][k]) for k in names}

    def mean(keys):
        return round(fsum(scores[k] for k in keys) / len(keys), 2)

    if mean(common) != float(table["GEPA"]["aggregate"]):
        raise ValueError("notebook aggregation changed")
    return {
        "model": "GPT-4.1 Mini",
        "validation": {
            "tasks": 45,
            "candidates": len(nodes),
            "seed_hits": validation[0],
            "best_hits": validation[winner],
            "selected_index": winner,
        },
        "test": {
            "problems": 30,
            "evaluations_per_method": n,
            "implied_hits_from_rounded_percentages": counts,
            "gepa_minus_seed_pp": round(100 * (hi - lo) / n, 2),
            "gepa_minus_miprov2_pp": round(100 * (hi - counts["MIPROv2"]) / n, 2),
            "possible_gepa_only_hits_vs_seed": gains,
        },
        "gepa_aggregate_audit": {
            "common_columns": len(common),
            "common_mean_pct": mean(common),
            "six_column_mean_pct": mean(names),
            "livebench_math_pct": scores["LiveBenchMathBench"],
            "arxiv_v2_table_2_six_column_mean_pct": 65.22,
            "arxiv_v2_table_2_livebench_math_pct": 64.13,
        },
    }


def livebench(artifact: Path):
    """Re-select from the separate worked example, including its rejected edits."""
    cells = json.loads((artifact / "example_runner.ipynb").read_text())["cells"]

    def log(i):
        return "\n".join("".join(output.get("text", [])) for output in cells[i]["outputs"])

    def totals(i):
        pairs = re.findall(r"INFO dspy.evaluate.evaluate: Average Metric: ([\d.]+) / (\d+)", log(i))
        return [(float(x), int(n)) for x, n in pairs]

    trace = log(15)
    vectors = re.findall(
        r"Iteration (\d+): Individual valset scores for new program: (\[.*?\])", trace
    )
    budget = int(re.search(r"max_metric_calls=(\d+)", "".join(cells[13]["source"])).group(1))
    proposals = trace.count("Proposed new instruction:")
    rejected = trace.count("New subsample score is not better")
    skipped = trace.count("No feedback samples, skipping")
    iterations = trace.count(": Selected program candidate ")
    if proposals != len(vectors) + rejected or iterations != proposals + skipped:
        raise ValueError("proposal accounting mismatch")
    full = [s for s, n in totals(15) if n == 60]
    if len(full) != len(vectors) + 1:
        raise ValueError("missing validation vector")
    scores = [full[0]]
    records = {}
    for (_, raw), reported in zip(vectors, full[1:], strict=True):
        xs = json.loads(raw)
        if (
            len(xs) != 60
            or not all(0 <= x <= 1 for x in xs)
            or not isclose(fsum(xs), reported, abs_tol=1e-9)
        ):
            raise ValueError("validation outcomes and saved totals disagree")
        records[len(scores)] = xs
        scores.append(fsum(xs))
    selected = scores.index(max(scores))
    choices = re.findall(r"Best program as per aggregate score on valset: (\d+)", trace)
    if int(choices[-1]) != selected:
        raise ValueError("validation selection mismatch")
    # Hold the generated pool fixed and repeat selection after omitting each
    # validation task. The seed's vector is missing. Even its full sum is too
    # low to win after any deletion, assuming all task scores are in [0, 1].
    if scores[0] >= scores[selected] - 1:
        raise ValueError("seed cannot be ruled out from leave-one-out selection")
    winners = Counter(max(records, key=lambda i: scores[i] - records[i][j]) for j in range(60))
    runner_up = max((i for i in records if i != selected), key=scores.__getitem__)
    diffs = [x - y for x, y in zip(records[selected], records[runner_up], strict=True)]
    test_pct = []
    for i in (11, 17):
        ((score, n),) = totals(i)
        if n != 126 or round(100 * score / n, 2) != float(
            cells[i]["outputs"][-1]["data"]["text/plain"][0]
        ):
            raise ValueError("worked-example test total mismatch")
        test_pct.append(100 * score / n)
    return {
        "model": "GPT-4.1 Mini",
        "nominal_metric_calls": budget,
        "logged_evaluation_rows": sum(n for _, n in totals(15)),
        "reflected_proposals": proposals,
        "rejected_on_subsample": rejected,
        "skipped_no_feedback": skipped,
        "validation_tasks": 60,
        "candidates_including_seed": len(scores),
        "selected_index": selected,
        "selected_iteration": int(vectors[selected - 1][0]) if selected else 0,
        "validation_pct": [round(100 * x / 60, 2) for x in scores],
        "validation_sensitivity": {
            "leave_one_out_selections": {str(i): n for i, n in winners.items()},
            "runner_up_index": runner_up,
            "wins_vs_runner_up": sum(x > 0 for x in diffs),
            "losses_vs_runner_up": sum(x < 0 for x in diffs),
            "ties_vs_runner_up": diffs.count(0),
        },
        "test_tasks": 126,
        "test_seed_and_selected_pct": [round(x, 2) for x in test_pct],
        "test_change_pp": round(test_pct[1] - test_pct[0], 4),
    }


def analyze(artifact: Path):
    return {
        "kind": "reanalysis of published outputs",
        "new_inference_calls": 0,
        "aime_2025": aime(artifact),
        "separate_livebench_worked_example": livebench(artifact),
    }
