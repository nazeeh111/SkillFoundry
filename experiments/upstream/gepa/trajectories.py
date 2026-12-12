"""Recover model selection and test margins from numeric fields in GEPA logs."""

from __future__ import annotations

import json
import math
import re

from ..skillopt.stats import paired


def seed_path(i):
    return f"aime_math/logs/generated_best_outputs_valset/task_{i}/iter_0_prog_0.json"


def aime(data):
    text = data["aime_math/logs/run.log"].decode()
    seed = [json.loads(data[seed_path(i)])["score"] for i in range(45)]
    if any(x not in (0, 1) for x in seed):
        raise ValueError("nonbinary seed")
    seed_score = re.findall(r"Base program full valset score: ([.0-9]+) over 45 / 45", text)
    if len(seed_score) != 1 or not math.isclose(float(seed_score[0]), sum(seed) / 45):
        raise ValueError("seed total")
    gates = re.findall(
        r"^Iteration (\d+): New subsample score ([0-3])\.0 is (not )?better than old score ([0-3])\.0",
        text,
        re.MULTILINE,
    )
    proposals = re.findall(r"^Iteration (\d+): Proposed new text for prompt:", text, re.MULTILINE)
    if [i for i, *_ in gates] != proposals or len(set(proposals)) != len(proposals):
        raise ValueError("incomplete proposal history")
    accepted = []
    for i, new, negative, old in gates:
        if bool(negative) != (int(new) <= int(old)):
            raise ValueError("invalid gate")
        if not negative:
            accepted.append(i)
    reports = re.findall(
        r"^Iteration (\d+): Individual valset scores for new program: \{([^}\n]*)\}$",
        text,
        re.MULTILINE,
    )
    candidates = re.findall(
        r"^Iteration (\d+): New program candidate index: (\d+)$", text, re.MULTILINE
    )
    if [i for i, _ in reports] != accepted or candidates != [
        (i, str(j)) for j, i in enumerate(accepted, 1)
    ]:
        raise ValueError("unexpected validation schedule")
    scores = [seed]
    for i, body in reports:
        matches = re.findall(r"(\d+): ([01])\.0", body)
        values = {int(k): int(v) for k, v in matches}
        if len(matches) != 45 or set(values) != set(range(45)):
            raise ValueError("invalid validation vector")
        vector = [values[i] for i in range(45)]
        logged = re.findall(
            rf"^Iteration {i}: Valset score for new program: ([0-9.]+) \(coverage 45 / 45\)$",
            text,
            re.MULTILINE,
        )
        if len(logged) != 1 or not math.isclose(sum(vector) / 45, float(logged[0])):
            raise ValueError("validation total")
        scores.append(vector)
    winner = max(range(len(scores)), key=lambda j: sum(scores[j]))
    final = re.findall(r"Best program as per aggregate score on valset: (\d+)", text)
    if not winner or not final or winner != int(final[-1]):
        raise ValueError("candidate selection differs")
    sections = text.split("Evaluating Baseline (Initial Prompt)...")[-1].split(
        "Evaluating Best Optimized Program..."
    )
    if len(sections) != 2 or "Loaded 30 test examples" not in text:
        raise ValueError("incomplete test logs")
    totals = []
    for section in sections:
        numbers = set(re.findall(r"Average Metric: (\d+)\.00 / 30 ", section))
        if len(numbers) != 1:
            raise ValueError("missing or inconsistent test total")
        totals.append(int(numbers.pop()))
    if f"Test score improved from {totals[0] / 30:.2%} to {totals[1] / 30:.2%}!" not in text:
        raise ValueError("test margins disagree")
    return {
        "proposals": len(proposals),
        "rejected": len(proposals) - len(accepted),
        "validation_hits": [int(sum(v)) for v in scores],
        "winner": winner,
        "iteration": int(accepted[winner - 1]),
        "validation_pair": paired(list(zip(seed, scores[winner], strict=True))),
        "test_n": 30,
        "test_totals": totals,
        "test_recovery_bounds": [max(0, totals[1] - totals[0]), min(totals[1], 30 - totals[0])],
    }


def arc_lines(raw, name):
    """Split at every identifier. One truncated symbol precedes a second complete row."""
    text = raw.decode(errors="replace")
    fields = re.split(r"\[([a-f0-9]{8})\] ", text)
    ids = fields[1::2]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate ARC id")
    complete, missing, costs = {}, set(), []
    for uid, body in zip(ids, fields[2::2], strict=True):
        if body == "\ufffd":
            missing.add(uid)
            continue
        match = re.match(r"([✓✗]) train=\d+% test=(0|100)% cost=\$(\d+\.\d{4})\n", body)
        if not match or (match[1] == "✓") != (match[2] == "100"):
            raise ValueError("malformed ARC record")
        complete[uid] = int(match[2] == "100")
        costs.append(float(match[3]))
    totals = re.findall(
        rf"^{name}: (\d+)/(\d+) solved \(([.0-9]+)%\), cost=\$([.0-9]+)$", text, re.MULTILINE
    )
    if len(totals) != 1:
        raise ValueError("ARC totals")
    n, count, pct, cost = totals[0]
    if len(ids) != int(count) or not math.isclose(100 * int(n) / len(ids), float(pct)):
        raise ValueError("inconsistent ARC margins")
    if not missing and abs(math.fsum(costs) - float(cost)) > 0.005 + 0.00005 * len(costs):
        raise ValueError("cost mismatch")
    return (
        complete,
        missing,
        {
            "reported_hits": int(n),
            "n": len(ids),
            "unreadable": len(missing),
            "visible_hits": sum(complete.values()),
            "visible_cost_usd": round(math.fsum(costs), 4),
            "reported_cost_usd": float(cost),
        },
    )


def arc_pairs(pairs):
    """Keep tiny nonzero binomial tails visible beyond eight decimal places."""
    report = paired(pairs)
    a, b = report["recovered"], report["regressed"]
    tail = sum(math.comb(a + b, x) for x in range(min(a, b) + 1))
    report["exact_two_sided_mcnemar_p"] = min(1.0, (2 * tail) / 2 ** (a + b))
    return report


def arc(data):
    best_raw, seed_raw = data["arc_agi/logs/test_run.log"].split(b"SEED AGENT")
    best, missing, selected = arc_lines(best_raw, "Best")
    seed, broken, initial = arc_lines(seed_raw, "Seed")
    residual = initial["reported_hits"] - sum(seed.values())
    if (
        len(best) != 400
        or missing
        or sum(best.values()) != selected["reported_hits"]
        or len(broken) != 1
        or residual not in (0, 1)
        or set(seed) | broken != set(best)
    ):
        raise ValueError("unreconciled ARC population")
    source = json.loads(data["arc_agi/logs/test_results.json"])
    subset, check = {}, {}
    for label, log in (("seed", seed), ("best", best)):
        rows = source[label]["results"]
        grades = {x["problem_id"]: x["test_score"] for x in rows}
        if not (
            len(rows) == len(grades) == source[label]["total"] == 80
            and grades.keys() <= best.keys()
            and all(x in (0, 1) for x in grades.values())
            and sum(grades.values()) == source[label]["solved"]
            and sum(grades.values()) / len(grades) == source[label]["accuracy"]
        ):
            raise ValueError("unverified JSON roster")
        subset[label] = grades
        shared = log.keys() & grades.keys()
        check[label] = {
            "shared_readable": len(shared),
            "different_grades": sum(grades[k] != log[k] for k in shared),
            "errors": sum(x["error"] is not None for x in rows),
            "recorded_cost_sum": math.fsum(x["cost"] for x in rows),
        }
    if subset["seed"].keys() != subset["best"].keys():
        raise ValueError("unpaired JSON")
    observed = [(v, best[k]) for k, v in seed.items()]
    return {
        "log": {
            "seed": initial,
            "best": selected,
            "observed_pairs": arc_pairs(observed),
            "missing_seed_inferred": residual,
            "if_totals_correct": arc_pairs([*observed, (residual, best[next(iter(broken))])]),
        },
        "json": {
            "paired": arc_pairs(
                [(int(v), int(subset["best"][k])) for k, v in subset["seed"].items()]
            ),
            "agreement_with_log": check,
        },
    }
