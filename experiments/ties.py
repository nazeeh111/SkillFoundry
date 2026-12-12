"""Exhaust the original validation menus. Never pick a procedure using a held-out grade."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from skillfoundry import Selector, Strategy, decide
from skillfoundry.core import canonical, digest
from skillfoundry.library import check_gate

from . import arms, constant, study
from .analyze import values


def menus():
    direct = {
        mode: [f"{mode}/{i:02d}" for i in range(arms.BUDGET)]
        for mode in ("learner", "conditional", "compose")
    }
    for flag, key in enumerate(("mixed-native", "mixed-prior")):
        direct[key] = [
            direct[mode][i]
            for i in range(flag, arms.BUDGET, 2)
            for mode in ("conditional", "compose")
        ]
    return direct


def select(keys, validation, training):
    if len(keys) != arms.BUDGET or len(set(keys)) != len(keys):
        raise ValueError("wrong comparison budget")
    totals = {key: sum(validation[key]) for key in keys}
    top = max(totals.values())
    best = [key for key in keys if totals[key] == top]
    first = best[0]
    auxiliary = max(best, key=training.__getitem__) if training is not None else None
    omitted = [
        max(keys, key=lambda key, j=j: totals[key] - validation[key][j])
        for j in range(len(validation[first]))
    ]
    return {
        "budget": len(keys),
        "points": totals,
        "max_points": top,
        "ties": best,
        "first": first,
        "training_tiebreak": auxiliary,
        "omit_one_winners": omitted,
        "omit_one_changes": sum(k != first for k in omitted),
    }


def prepare(prefix, log):
    train, valid = prefix[:48], prefix[48:]
    if len(train) != 48 or len(valid) != 16:
        raise ValueError("unexpected panel size")
    policies, validation, training = {}, {}, {}

    def assess(name, policy):
        masks = [decide(policy, r.signal, r.observe).mask for r in valid]
        scores = [
            (100 - 6 * m.bit_count()) if m in r.passed else 0
            for r, m in zip(valid, masks, strict=True)
        ]
        policies[name], validation[name] = policy, scores
        return masks, scores

    specs = menus()
    for key, row in zip(specs["learner"], log["trials"], strict=True):
        model = Selector(train, Strategy(**row["strategy"]))
        masks, scores = assess(key, model)
        if masks != row["choices"] or sum(scores) != round(100 * row["reward"]):
            raise ValueError("selector validation changed")
    for mode in ("conditional", "compose"):
        h2 = mode == "compose"
        table = log["panels"][mode]
        for i, (key, spec) in enumerate(zip(specs[mode], arms.programs(), strict=True)):
            _, scores = assess(key, spec.compile(train, h2))
            if spec.text(h2) != table["programs"][i] or scores != [
                round(100 * s) for s in table["valid"][i]
            ]:
                raise ValueError("procedure validation changed")
            training[key] = sum(round(100 * s) for s in table["train"][i])

    ranks = {
        k: select(keys, validation, None if k == "learner" else training)
        for k, keys in specs.items()
    }
    chosen = {key: policies[key] for key in sorted({x for r in ranks.values() for x in r["ties"]})}
    if canonical(chosen[ranks["learner"]["first"]].describe()) != canonical(log["selector"]):
        raise ValueError("original learning strategy drift")
    optimizers = {}
    for name, stages in log["optimizers"].items():
        mode = "compose" if name.endswith("+h2") else "conditional"
        picked = specs[mode][stages[-1]["selected"]]
        optimizers[name] = {
            "chosen": picked,
            "gap_points": ranks[mode]["max_points"] - sum(validation[picked]),
        }
    return chosen, ranks, optimizers


def spread(scores):
    return {"min": min(scores), "max": max(scores), "mean": round(sum(scores) / len(scores), 6)}


def study_condition(slug):
    folder, planner, usage, prefix, trace = constant.calibration(slug)
    policies, ranks, optimizers = prepare(prefix, trace)
    manifest, seal, decisions, gates, held, dated = constant.replay_controls(
        folder, planner, usage, policies
    )
    winner = ranks["learner"]["first"]
    if any(
        canonical(r["predictions"][winner]) != canonical(r["predictions"]["targeted"]) for r in held
    ):
        raise ValueError("selected intervention drift")
    checks = {}
    for key in policies:
        actual = {r.uid: decisions[r.uid][key]["mask"] for block in gates for r in block}
        checks[key] = {
            "gate": check_gate(*gates, actual),
            "actions": digest([r["predictions"][key]["mask"] for r in dated]),
            "dated": values(dated, key),
            "hard": values([r for r in dated if r["stage"] == "hard"], key),
            "independent": values([r for r in held if r["stage"] == "independent"], key),
        }
    for info in ranks.values():
        entries = [checks[k] for k in info["ties"]]
        info["distinct_actions"] = len({r["actions"] for r in entries})
        info["passing_policies"] = sum(c["gate"]["accepted"] for c in entries)
        info["completion"] = spread([x["dated"]["correct"] for x in entries])
        info["minimum"] = spread([x["dated"]["minimal_repairs"] for x in entries])
        info["hard"] = spread([x["hard"]["correct"] for x in entries])
    return {
        "record": manifest["audit_sha256"],
        "decisions": seal,
        "menus": ranks,
        "optimizer_choices": optimizers,
        "candidates": checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("work/ties"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for slug in constant.MODELS:
        comparison = study_condition(slug)
        study.dump(args.out / f"{slug}.json", comparison)
        if args.check:
            path = constant.ROOT / "evidence" / "validation" / f"{slug}.json"
            if canonical(json.loads(path.read_text())) != canonical(comparison):
                raise ValueError("procedure ranking drift")
        for mode, r in comparison["menus"].items():
            print(slug, mode, len(r["ties"]), r["first"], r["completion"], flush=True)


if __name__ == "__main__":
    main()
