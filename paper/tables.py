"""Regenerate numeric tables and the interval plot from the released ledgers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

PAPER = Path(__file__).resolve().parent
DATA = PAPER.parent / "evidence"
NAMES = {
    "native": "Native",
    "fresh": "Fresh search",
    "rule": "Phrase rule",
    "history": "History retrieval",
    "skillopt": "SkillOpt",
    "gepa": "GEPA",
    "skillopt+gepa": r"SkillOpt $\to$ GEPA",
    "gepa+skillopt": r"GEPA $\to$ SkillOpt",
    "skillopt+h2": "SkillOpt + H",
    "gepa+h2": "GEPA + H",
    "skillopt+gepa+h2": r"SkillOpt $\to$ GEPA + H",
    "gepa+skillopt+h2": r"GEPA $\to$ SkillOpt + H",
    "shuffled": "Shuffled outcomes",
    "unprobed": "No diagnostics",
    "fixed-strategy": "Fixed strategy",
    "fixed-probes": "Default questions",
    "targeted+h2": "Learned questions + H",
    "random": "Random questions",
    "targeted": "Learned policy",
}


def load(key, artifact="summary"):
    return json.loads((DATA / key / f"{artifact}.json").read_text(encoding="utf-8"))


def row(items):
    return " & ".join(str(s) for s in items) + r" \\"


def table(header, records):
    return "\n".join(
        [
            r"""\begin{table}[htbp]
\centering\small\tighttab""",
            header,
            *records,
            r"""\bottomrule
\end{tabular*}
\end{table}""",
        ]
    )


def scores():
    blocks = [load(k)["scores"] for k in ("compact", "qwen")]
    if any(set(block["chronological"]) != NAMES.keys() for block in blocks):
        raise ValueError("study arms changed")
    lines = []
    for key, label in NAMES.items():
        if key in ("skillopt", "shuffled", "random"):
            lines.append(r"\midrule")
        fields = [label]
        for block in blocks:
            r = block["chronological"][key]
            fields.extend(
                [r["correct"], r["minimal_repairs"], block["hard"][key]["correct"], r["cell_edits"]]
            )
        lines.append(row(fields))
    return table(
        r"""\caption{All 19 procedures on the 110 dated jobs. Exact counts correct
reports. Min counts minimum repairs of the 99 compact or 107 Qwen
failures. Hard is the number correct on the last 48. Edits count visible
corrections, where lower is better. H composes positive signs. Arrows
give optimizer order. Identical scores can arise from different searches.}
\label{tab:all}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrrrrr@{}}
\toprule
& \multicolumn{4}{c}{Compact} & \multicolumn{4}{c}{Qwen, strict}\\
\cmidrule(lr){2-5}\cmidrule(lr){6-9}
Procedure & Exact & Min & Hard & Edits & Exact & Min & Hard & Edits\\
\midrule""",
        lines,
    )


def phases():
    lines = []
    for key, title in (("compact", "Compact"), ("qwen", "Qwen")):
        if key == "qwen":
            lines.append(r"\midrule")
        block = load(key)["scores"]
        for i, arm in enumerate(("fresh", "history", "rule", "random", "targeted")):
            d = block["recovery"][arm]
            lines.append(
                row(
                    [
                        title if not i else "",
                        NAMES[arm],
                        f"{d['repaired']}/{d['failed_natively']}",
                        *(
                            block[s][arm]["correct"]
                            for s in ("reuse", "retention", "hard", "independent")
                        ),
                    ]
                )
            )
    return table(
        r"""\caption{Failures repaired immediately, followed by correct reports in
each subsequent block. The independent set has its own author and
does not enter the chronological total.}
\label{tab:temporal}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrr@{}}
\toprule
Planner & Policy & Recovery & Reuse & Later & Hard & Independent\\
& & failures & /24 & /14 & /48 & /20\\
\midrule""",
        lines,
    )


def costs():
    a, b = (load(k, "accounting")["arms"] for k in ("compact", "qwen"))
    lines = []
    for name, label in NAMES.items():
        if name in ("skillopt", "shuffled", "random"):
            lines.append(r"\midrule")
        x, y = a[name], b[name]
        lines.append(
            row(
                [
                    label,
                    x["evaluation_routes"],
                    x.get("panel_reads", "--"),
                    y["evaluation_routes"],
                    y["evaluation_tokens"],
                    y.get("panel_reads", "--"),
                ]
            )
        )
    return table(
        r"""\caption{Use over all 130 evaluation jobs, including the independent set.
Routes count logical planner calls. Tokens charge Qwen input and output
even when cached. Reads count lookups in precomputed procedure panels.
A dash denotes a different fitting procedure. The common earlier
experience is additional.}
\label{tab:cost}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrr@{}}
\toprule
&\multicolumn{2}{c}{Compact}&\multicolumn{3}{c}{Qwen, strict}\\
\cmidrule(lr){2-3}\cmidrule(lr){4-6}
Procedure & Routes & Reads & Routes & Tokens & Reads\\
\midrule""",
        lines,
    )


def intervals():
    control = load("compact")["contrasts"]["chronological"]["random"]
    minimal = load("compact", "contrasts")["random"]["minimum_repairs_among_failures"]
    mean = load("compact", "accounting")["uniform_schedules"]
    factor = load("compact", "diagnosis")["dated"]
    rows = [
        ("Exact vs. random", control["points"], control["ci95"]),
        ("Minimum vs. random", minimal["per_100"], minimal["ci95_per_100"]),
        (
            "Exact vs. pair mean",
            mean["correct"]["targeted_minus_expectation_pp"],
            mean["correct"]["date_bootstrap_ci95_pp"],
        ),
        (
            "Minimum vs. pair mean",
            mean["minimum_repair"]["targeted_minus_expectation_pp"],
            mean["minimum_repair"]["date_bootstrap_ci95_pp"],
        ),
        (
            "Decode, default probes",
            factor["decoder_given_default"]["points"],
            factor["decoder_given_default"]["ci95"],
        ),
        (
            "Decode, learned probes",
            factor["decoder_given_targeted"]["points"],
            factor["decoder_given_targeted"]["ci95"],
        ),
    ]
    lines = [
        r"""\begin{figure}[htbp]
\centering
\setlength{\unitlength}{1pt}
\begin{picture}(445,142)
\footnotesize"""
    ]

    def place(x, y, content):
        lines.append(r"\put(" + f"{x:.2f},{y:.2f})" + "{" + content + "}")

    def mark(x, y, content, align=""):
        place(x, y, r"\makebox(0,0)" + ("[" + align + "]" if align else "") + "{" + content + "}")

    def scale(value):
        if not -20 <= value <= 40:
            raise ValueError("rescale the plot")
        return 186 + 3.2 * value

    mark(0, 136, r"\textbf{Contrast}", "l")
    mark(218, 136, r"\textbf{Percentage points}")
    mark(442, 136, r"\textbf{Estimate and 95\% interval}", "r")
    for tick in range(-20, 41, 10):
        x = scale(tick)
        place(
            x, 14, r"{\color[gray]{" + ("0.45" if not tick else "0.88") + r"}\rule{0.5pt}{111pt}}"
        )
        mark(x, 5, "$" + str(tick) + "$")
    for (label, estimate, (lo, hi)), y in zip(rows, (118, 102, 82, 66, 46, 30), strict=True):
        mark(0, y, label, "l")
        x1, x2 = scale(lo), scale(hi)
        if hi > lo:
            place(x1, y - 0.38, rf"\rule{{{x2 - x1:.2f}pt}}{{0.76pt}}")
            for x in (x1, x2):
                place(x - 0.42, y - 2.5, r"\rule{0.84pt}{5pt}")
        place(scale(estimate) - 2.4, y - 2.4, r"\rule{4.8pt}{4.8pt}")
        mark(442, y, "$" + rf"{estimate:.1f}\quad [{lo:.1f},\,{hi:.1f}]$", "r")
    lines.append(r"""\end{picture}
\caption{Compact planner. The first four rows subtract a sampled or
averaged uniform schedule from learned questions. Exact uses all 110
dated jobs and minimum uses 99 original failures. The last two rows
measure the change in completion from using the learned decoder on
identical transcripts. Intervals resample dates.}
\label{fig:effects}
\end{figure}""")
    return "\n".join(lines)


def retry():
    arm = load("human", "retry")
    names = {
        "claude_opus_4_5_inspect": "Claude Opus 4.5",
        "gemini_3_pro": "Gemini 3 Pro",
        "gpt_4o_inspect": "GPT-4o",
        "o1_inspect": "o1",
    }
    if names.keys() != arm["models"].keys():
        raise ValueError("retry cohort changed")
    records = []
    for key, label in names.items():
        result = arm["models"][key]
        block = result["held_out"]
        gain = result["completion_gain"]
        lo, hi = gain["percentile_95"]
        timing = result["published_baselines"]
        if gain["tasks"] != 91 or timing["fraction_saved"]["tasks"] != 59:
            raise ValueError("retry denominator drift")
        minutes = timing["minutes_unresolved"]
        records.append(
            row(
                [
                    label,
                    f"{block['keep']['correct']:.2f}",
                    f"{block['tree']['correct']:.2f}",
                    f"{block['tree']['retries']:.2f}",
                    "$" + rf"{100 * gain['rate']:+.2f}\;[{100 * lo:.2f},{100 * hi:.2f}]$",
                    f"{minutes['keep']:.1f}",
                    f"{minutes['tree']:.1f}",
                ]
            )
        )
    return table(
        r"""\caption{Replacing an answer on unfamiliar task families. The first
two counts are expected binary passes out of 91. Extra counts additional
attempts by the tree. The change in completion is in percentage points,
with a 95\% family interval. The last columns give minutes left under
a fresh human implementation scenario on the 59 timed tasks.}
\label{tab:restart}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrcrr@{}}
\toprule
& \multicolumn{2}{c}{Completed} & & & \multicolumn{2}{c}{Minutes left}\\
\cmidrule(lr){2-3}\cmidrule(l){6-7}
Setting & Keep & Tree & Extra & Change and interval & Keep & Tree\\
\midrule""",
        records,
    )


def coding():
    """Make the cross-project table from independently checked archive aggregates."""
    cross = load("upstream/gepa", "transfer")["cross_project"]
    withdrawal = load("upstream/gepa", "upgrade")["projects"]
    lines = []
    for model in ("haiku", "sonnet"):
        for p, label, count in (("blevesearch", "Bleve", 58), ("pallets", "Jinja", 66)):
            fold = cross[model][p]
            choices = fold["selection"]
            grades = fold["native_to_skill"]
            if (
                grades["n"] != count
                or fold["roster_sha256"] != withdrawal[p]["roster_sha256"]
                or fold["trained_on"] == p
            ):
                raise ValueError("coding roster mismatch")
            fields = [
                model.title() if label == "Bleve" else "",
                label,
                grades["old_correct"],
                grades["new_correct"],
            ]
            for rule, check in (
                ("learned", "refitted_tree"),
                ("posthoc_replace_empty_patch", "retry_empty"),
            ):
                policy = choices[rule]
                receipt = withdrawal[p]["selected"][check]
                start = model == "haiku"
                if (
                    policy["replacements"] != receipt["old_retries" if start else "new_retries"]
                    or policy["changes"]["new_correct"]
                    != receipt["switch"]["before" if start else "after"]
                ):
                    raise ValueError("coding and upgrade decisions disagree")
                fields.extend([policy["changes"]["new_correct"], policy["replacements"]])
            lines.append(row(fields))
    return table(
        r"""\caption{Choice of a second attempt on 58 Bleve and 66 Jinja issues.
The decision tree trains on the other project within a model.
Each retry replaces the native answer. The last rule was added after
inspecting the records. Both model families see the same issues.}
\label{tab:code}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrrr@{}}
\toprule
 & & \multicolumn{2}{c}{Single attempt} & \multicolumn{2}{c}{Learned} &
 \multicolumn{2}{c}{Retry empty} \\
\cmidrule(lr){3-4}\cmidrule(lr){5-6}\cmidrule(lr){7-8}
Model & Project & Native & Skill & Pass & Retries & Pass & Retries\\
\midrule""",
        lines,
    )


def checkpoint():
    report = load("upstream/skillopt", "summary")
    positions = load("upstream/skillopt", "position")
    scores = report["scores"]
    lines = []
    if [scores[k]["n"] for k in ("val", "test", "test_overlap")] != [17, 125, 124]:
        raise ValueError("checkpoint evaluation roster changed")
    for name, label, score in (
        ("no_skill", "No skill", "old_correct"),
        ("checkpoint", "Checkpoint", "new_correct"),
    ):
        verify = report["test_answer_checks"][name]
        costs = report["costs_including_validation"][name]
        diag = positions["by_condition"][name]
        if costs["calls"] != 142 or diag["observed"] != scores["test"][score]:
            raise ValueError("checkpoint cost or margin mismatch")
        lines.append(
            row(
                [
                    label,
                    scores["val"][score],
                    scores["test"][score],
                    scores["test_overlap"][score],
                    verify["invalid_native_labels"],
                    verify["final_tag_correct"],
                    f"{costs['input_tokens']:,}",
                    f"{costs['output_tokens']:,}",
                    f"{costs['seconds'] / 3600:.1f}",
                ]
            )
        )
    return table(
        r"""\caption{Local checkpoint transfer with 17 validation and 125 test
problems. Common restricts the test score to 124 shared problems.
Invalid counts unrecognized labels. Strict requires a correct final
answer tag. The last three columns cover all 142 completed calls in
each row, including cached input tokens and summed worker hours.}
\label{tab:checkpoint}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrrrrr@{}}
\toprule
Condition & Val & Test & Common & Invalid & Strict & Input & Output & Hours\\
\midrule""",
        lines,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    for path, build in (
        ("scoretable", scores),
        ("phasetable", phases),
        ("intervals", intervals),
        ("costtable", costs),
        ("retrytable", retry),
        ("codetable", coding),
        ("mathtable", checkpoint),
    ):
        source = PAPER / (path + ".tex")
        contents = "% Generated from sealed evidence by paper/tables.py.\n" + build() + "\n"
        if args.check:
            if source.read_text(encoding="utf-8") != contents:
                raise ValueError(f"table drift in {path}")
        else:
            source.write_text(contents, encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
