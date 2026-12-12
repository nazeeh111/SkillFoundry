"""Reconstruct the resource ledger and the distribution of the probe control.

The latter is conditional on the observed tasks. It is separate from
uncertainty about generalization to different jobs or agents.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import combinations
from pathlib import Path

from skillfoundry.core import BITS, GUIDE, MENU, Record, digest, name
from skillfoundry.learn import Selector, Strategy
from skillfoundry.library import STAGES, train_library
from skillfoundry.router import instruct

from .analyze import _bootstrap, minimum, paired, success, validate, values
from .study import EVALUATION, _stages, dump, read_rows

SHARED_SELECTOR = {"targeted", "random", "targeted+h2", "unprobed", "fixed-probes", "shuffled"}


def allocation_distribution(hit_counts, threshold, schedules=10):
    """Exact Poisson-binomial convolution for independently sampled uniform schedules."""
    masses = [1]
    for k in hit_counts:
        if type(k) is not int or not 0 <= k <= schedules:
            raise ValueError("invalid count of effective schedules")
        new = [0] * (len(masses) + 1)
        for i, multiplicity in enumerate(masses):
            new[i] += multiplicity * (schedules - k)
            new[i + 1] += multiplicity * k
        masses = new
    total = schedules ** len(hit_counts)
    if sum(masses) != total:
        raise ValueError("lost probability mass")

    def quantile(mark):
        cumulative = 0
        for i, n in enumerate(masses):
            cumulative += n
            if cumulative * 40 >= mark * total:
                return i

    return {
        "targeted": threshold,
        "expected": sum(hit_counts) / schedules,
        "random_assignment_central95": [quantile(1), quantile(39)],
        "chance_at_least_targeted": round(sum(masses[threshold:]) / total, 8),
    }


def schedules(rows, policy):
    """Enumerate all ten schedules without revealing scores to the decision maker."""
    choices = {}
    for row in rows:
        record = Record.load(row["record"])
        choices[record.uid] = [
            policy.choose(record.signal, record.observe, pair) for pair in combinations(BITS, 2)
        ]
    result = {"choices": digest(choices)}
    for outcome in ("correct", "minimum_repair"):
        observed, hits, groups = 0, [], defaultdict(list)
        for row in rows:
            passed = row["record"]["passed"]
            if outcome == "minimum_repair":
                if 0 in passed:
                    continue
                passed = minimum(row)
            achieved = int(row["predictions"]["targeted"]["mask"] in passed)
            observed += achieved
            hits.append(sum(m in passed for m in choices[row["case"]]))
            groups[row["date"]].append(10 * achieved - hits[-1])
        clustered = tuple(sorted((sum(xs), len(xs) * 10) for xs in groups.values()))
        result[outcome] = {
            **allocation_distribution(hits, observed),
            "cases": len(hits),
            "targeted_minus_expectation_pp": round(
                100 * (observed - sum(hits) / 10) / len(hits), 4
            ),
            "date_bootstrap_ci95_pp": _bootstrap(clustered),
        }
    return result


def search_cost(arm, trace):
    steps = trace["optimizers"].get(arm, [])
    if not steps:
        trained = arm in SHARED_SELECTOR
        return {
            "candidates": len(trace["trials"]) if trained else 0,
            "selector_validation_choices": len(trace["trials"]) * 16 if trained else 0,
        }
    reads, accepted, proposed = 0, 0, 0
    for step in steps:
        proposed += len(step["visited"])
        if step["selected"] != step["panel_indices"][step["best"]]:
            raise ValueError("published and selected indices differ")
        if step["engine"] == "gepa.optimize":
            count = step["proposal_reads"] + step["train_reads"] + step["valid_reads"]
            admitted = len(step["admitted"])
        else:
            count = step["train_lookups"] + step["valid_lookups"]
            admitted = 1 + len(step["accepted_steps"])
        if count != step["metrics"] or admitted > len(step["visited"]):
            raise ValueError("inconsistent optimizer ledger")
        reads += count
        accepted += admitted
    idx = steps[-1]["selected"]
    grid = trace["panels"]["compose" if arm.endswith("+h2") else "conditional"]["valid"]
    totals = [round(sum(xs), 8) for xs in grid]
    return {
        "candidates": proposed,
        "panel_reads": reads,
        "rejected": proposed - accepted,
        "stages": len(steps),
        "program": idx,
        "best_on_full_validation_panel": totals[idx] == max(totals),
        "validation_reward_gap": round(max(totals) - totals[idx], 8),
    }


def prices(rows, jobs, usage, arms):
    def price(q):
        if not usage:
            return 0
        return usage[q]["input_tokens"] + usage[q]["output_tokens"]

    prior = sum(
        sum(price(instruct(job.request, bool(mask & GUIDE))) for mask in MENU)
        + price(instruct(job.request, True))
        for stage in STAGES
        for job in jobs[stage].values()
    )
    token_cap = 0
    for row in rows:
        job = jobs[row["stage"]][row["case"]]
        if row["job_sha256"] != digest(asdict(job)):
            raise ValueError("job mismatch")
        base, guided = (price(instruct(job.request, d)) for d in (False, True))
        token_cap += base + guided + max(base, guided)
        for arm in arms:
            prediction = row["predictions"][arm]
            asked = {q for q, _ in prediction["probes"]}
            action = prediction["mask"]
            route = 1 + (GUIDE in asked) + bool(action)
            tokens = base + (guided if GUIDE in asked else 0)
            if action:
                tokens += guided if action & GUIDE else base
            if (route, tokens) != (prediction["routes"], prediction["tokens"]):
                raise ValueError("invalid logical charge")
    return prior, token_cap


def reconcile(folder, responses=None):
    header, ledger = validate(folder)
    trace = json.loads((folder / "search.json").read_text())
    cases = _stages()
    jobs = {stage: {c.uid: c.job for c in block} for stage, block in cases.items()}
    rows = [r for r in ledger if r["stage"] in EVALUATION]
    dated = [r for r in rows if r["stage"] != "independent"]
    history = read_rows(folder / "experience.jsonl.gz")
    records = {r["uid"]: Record.load(r) for r in history}
    records.update({r["case"]: Record.load(r["record"]) for r in ledger})
    prefix = {stage: [records[uid] for uid in jobs[stage]] for stage in STAGES}
    binding = {k: header[k] for k in ("protocol", "implementation", "model", "seed")}
    deployed = train_library(prefix, {**binding, "source": header["weather"]})
    if digest(deployed["strategy_trials"]) != digest(trace["trials"]):
        raise ValueError("strategy replay mismatch")
    learned = Selector(prefix["train"], Strategy(**trace["selector"]["strategy"]))
    if digest(learned.describe()) != digest(trace["selector"]):
        raise ValueError("changed selector")

    physical, usage = {}, {}
    if responses:
        pkg = json.loads(Path(responses).read_text())
        usage = {row["request"]: row for row in pkg["rows"]}
        if digest([pkg["header"], pkg["rows"]]) != pkg["sha256"]:
            raise ValueError("response table mismatch")
        physical = {
            "table": pkg["sha256"],
            "reuses_existing_inference": header.get("format") == "first",
            "unique_prompts": len(usage),
            "input_tokens": sum(item["input_tokens"] for item in usage.values()),
            "output_tokens": sum(item["output_tokens"] for item in usage.values()),
            "call_seconds": round(sum(item["seconds"] for item in usage.values()), 3),
        }
    if digest(usage) != header["usage"]:
        raise ValueError("missing or changed model calls")
    paid, cap = prices(rows, jobs, usage, header["arms"])
    budget = header["budgets"]
    n = sum(len(cases[s]) for s in STAGES)
    if budget != {
        "prior_cases": n,
        "prior_scored_reports": n * 16,
        "prior_probes": n * 5,
        "prior_routes": n * 17,
        "prior_tokens": paid,
        "max_proposals": 24,
        "evaluation_cases": len(rows),
        "max_evaluation_probes": len(rows) * 2,
        "max_evaluation_routes": len(rows) * 3,
        "max_evaluation_tokens": cap,
        "post_score_audit_reports": len(rows) * 16,
        "post_score_audit_probes": len(rows) * 5,
    }:
        raise ValueError("invalid lifetime cap")
    arms = {}
    for arm in header["arms"]:
        totals = values(rows, arm)
        count = search_cost(arm, trace)
        if count["candidates"] > budget["max_proposals"] or any(
            totals[k] > budget["max_evaluation_" + k] for k in ("probes", "routes", "tokens")
        ):
            raise ValueError("unmatched caps")
        arms[arm] = {
            **count,
            "all_cases": len(rows),
            "evaluation_probes": totals["probes"],
            "evaluation_routes": totals["routes"],
            "evaluation_tokens": totals["tokens"],
            "lifetime_routes": totals["routes"] + budget["prior_routes"],
            "lifetime_tokens": totals["tokens"] + paid,
            "targeted_minus_arm_dated": paired(dated, "targeted", arm),
        }
    changes = Counter()
    for row in dated:
        if success(row, "targeted") != success(row, "random"):
            better = "targeted" if success(row, "targeted") else "random"
            mask = row["predictions"][better]["mask"]
            changes[better + (":minimum" if mask in minimum(row) else ":extra")] += 1
    return {
        "source": header["audit_sha256"],
        "inference": physical,
        "common": budget,
        "arms": arms,
        "components": {
            "retained": sorted(deployed["packages"]),
            "blocked_by": deployed["gates"]["selector"]["blocked_by"],
            "atom_gate": {name(bit): deployed["gates"][name(bit)]["accepted"] for bit in BITS},
            "selector_gate": deployed["gates"]["selector"]["accepted"],
            "package_digest": digest(deployed["packages"]),
        },
        "dated_discordances": dict(changes),
        "uniform_schedules": schedules(dated, learned),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--responses", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    results = reconcile(args.folder, args.responses)
    dump(args.out, results)
    print(results["uniform_schedules"])
    print(results["components"])
    print(results["dated_discordances"])
