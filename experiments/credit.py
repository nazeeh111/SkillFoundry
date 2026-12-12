"""Post hoc threshold and continuous rescoring of committed restart decisions."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from . import retry


def numbers(rows):
    full, scores, joint = {}, {}, Counter()
    for row in rows:
        v = row["score_cont"]
        binary = row["score_binarized"]
        if type(v) not in (int, float) or not 0 <= v <= 1:
            raise ValueError("missing or out-of-range continuous score")
        if type(binary) is not int or binary not in (0, 1):
            raise ValueError("unexpected binary grade")
        key = row["run_id"]
        if key in full:
            raise ValueError("duplicate run")
        full[key] = v == 1
        scores[key] = v
        joint[f"binary_{binary}_full_{int(v == 1)}"] += 1
    return full, scores, dict(sorted(joint.items()))


def fractional(trials, choices, values):
    kept, chosen = [], []
    for t, decisions in choices.items():
        runs = trials[t]
        if len(runs) != 4 or [r.identity for r in runs] != [d["first"] for d in decisions]:
            raise ValueError("different first attempt or assignment")
        for i, j in retry.PAIRS:
            kept.append(values[runs[i].identity])
            chosen.append(values[runs[j if decisions[i]["tree"] else i].identity])
    original = math.fsum(kept) / len(kept)
    final = math.fsum(chosen) / len(chosen)
    return {
        "keep_mean": round(original, 8),
        "tree_mean": round(final, 8),
        "delta": round(final - original, 8),
    }


def cutoff(trials, choices, values, times, threshold):
    deltas = {}
    for t, decisions in choices.items():
        scores = [values[r.identity] >= threshold for r in trials[t]]
        delta = sum(scores[j] - scores[i] for i, j in retry.PAIRS if decisions[i]["tree"])
        deltas[t] = delta / len(retry.PAIRS)
    return {
        "gain_pp": round(100 * math.fsum(deltas.values()) / len(deltas), 8),
        "weighted_minutes": round(
            math.fsum(val * times[t] for t, val in deltas.items() if t in times), 8
        ),
    }


def rescore(raw, root):
    bind, groups, _, test, data, selected = retry.freeze(raw, root / "retry-seal.json")
    retry.require(bind == retry.EXPECTED_DECISIONS, "pre-score commitment mismatch")
    evidence = json.loads(
        (Path(__file__).resolve().parents[1] / "evidence/human/retry.json").read_text()
    )
    retry.require(evidence["seal"] == bind, "different published policy")
    times, alternate, _ = retry.baseline(raw, groups)
    facts = defaultdict(list)
    versions = defaultdict(set)
    human_versions = 0
    human_positive_successes = []
    ever_full = set()
    for r in retry.records(raw):
        if r["task_id"] not in test:
            continue
        if r["alias"] == "human" and r["task_version"] is not None:
            human_versions += 1
        if r["task_id"] in times:
            if r["score_cont"] == 1:
                ever_full.add(r["task_id"])
            if r["alias"] == "human" and r["score_binarized"] and retry.seconds(r) > 0:
                human_positive_successes.append(r["score_cont"])
        if r["model"] not in retry.MODELS:
            continue
        versions[r["task_id"]].add(r["task_version"])
        facts[r["model"]].append(r)
    mixed = {t for t, vs in versions.items() if len(vs) > 1}
    output = {}
    for name in retry.MODELS:
        full, values, histogram = numbers(facts[name])
        analysis = retry.summarize(data[name], selected[name], full, groups, times, alternate)
        earlier = evidence["models"][name]
        retry.require(analysis["decisions_sha256"] == earlier["decisions_sha256"], "decision drift")
        for policy, cost in analysis["held_out"].items():
            if policy != "oracle":
                for key in ("retries", "seconds", "tokens", "observations"):
                    retry.require(earlier["held_out"][policy][key] == cost[key], "resource drift")
        payload = analysis["published_baselines"]
        output[name] = {
            "threshold_and_full_credit": histogram,
            "threshold_0.99": cutoff(data[name], selected[name]["test"], values, times, 0.99),
            "continuous": fractional(data[name], selected[name]["test"], values),
            "decisions_sha256": analysis["decisions_sha256"],
            "full_credit": {
                "completion_gain": analysis["completion_gain"],
                "successes": {k: v["correct"] for k, v in analysis["held_out"].items()},
                "unresolved_timed": payload["unresolved"],
                "minutes_weighted": payload["minutes_unresolved"],
                "fraction_saved": payload["fraction_saved"],
            },
        }
    return {
        "source": retry.BLOB,
        "original_commitment": bind,
        "test_tasks_with_different_versions_across_models": len(mixed),
        "timed_tasks_with_different_versions_across_models": len(mixed & times.keys()),
        "human_test_records_with_version": human_versions,
        "measured_test_jobs_without_any_maximum_score": len(set(test) & times.keys() - ever_full),
        "timed_positive_human_successes": len(human_positive_successes),
        "timed_positive_human_successes_below_one": sum(v < 1 for v in human_positive_successes),
        "models": output,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=Path("work/human"))
    args = parser.parse_args()
    summary = rescore(retry.materialize(args.work, False), args.work)
    out = args.work / "credit.json"
    out.write_text(json.dumps(summary, sort_keys=True, indent=2, allow_nan=False) + "\n", "utf-8")
    print("Saved", out)


if __name__ == "__main__":
    main()
