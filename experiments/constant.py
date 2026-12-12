"""Exploratory checks of constant interventions and symptom-independent probe pairs.

These use only already recorded calibration outcomes for selection. Preserve
the original 19 arms and checkpoints unmodified.
"""

from __future__ import annotations

import argparse
import json
from functools import partial
from itertools import combinations
from pathlib import Path

from skillfoundry import Compact, Record, Selector, Strategy, decide
from skillfoundry.core import BITS, MENU, canonical, digest, name, utility
from skillfoundry.library import STAGES, check_gate

from . import formats, infer, study
from .analyze import paired, validate, values

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("compact", "qwen", "qwen-first", "qwen-words")


def _constant(signal, ask, *, selected):
    return selected


def rank(policies, valid):
    trace = []
    for label, policy in policies.items():
        actions = [decide(policy, r.signal, r.observe).mask for r in valid]
        reward = sum(utility(r, a) for r, a in zip(valid, actions, strict=True))
        trace.append({"name": label, "reward": round(reward, 8), "validation": actions})
    winner = max(trace, key=lambda v: v["reward"])["name"]
    return policies[winner], {"chosen": winner, "trials": trace}


def select(prefix, tuned):
    train, valid = prefix[:48], prefix[48:]
    if len(train) != 48 or len(valid) != 16:
        raise ValueError("wrong calibration roster")
    arms, trace = {}, {}
    fixed = {name(m): partial(_constant, selected=m) for m in MENU}
    arms["constant"], trace["constant"] = rank(fixed, valid)
    for label, config in (("default-pair", Strategy()), ("shared-decoder-pair", tuned)):
        model = Selector(train, config)
        policies = {
            name(a) + " / " + name(b): partial(model.choose, schedule=(a, b))
            for a, b in combinations(BITS, 2)
        }
        arms[label], trace[label] = rank(policies, valid)
    return arms, trace


def calibration(slug):
    folder = ROOT / "evidence" / slug
    if slug == "compact":
        planner, usage = Compact(), {}
    elif slug == "qwen":
        planner, usage = infer.frozen(folder / "responses.json")
    else:
        source = "qwen" if slug == "qwen-first" else slug
        planner, usage = formats.frozen(slug[5:], folder.parent / source / "responses.json")
    prefix = [Record.load(r) for r in study.read_rows(folder / "experience.jsonl.gz")]
    trace = json.loads((folder / "search.json").read_text())
    return folder, planner, usage, prefix, trace


def replay_controls(folder, planner, usage, policies):
    """Commit a set of additional fixed policies before looking up the original audit."""
    groups = study._stages()
    cases = {c.uid: c for k in (*STAGES[2:], *study.EVALUATION) for c in groups[k]}
    # No randomized policy in this supplement. Only a public Job crosses the boundary.
    proposed = {uid: study.commit(c.job, planner, policies, ()) for uid, c in cases.items()}
    seal = digest(proposed)
    manifest, rows = validate(folder)
    if manifest["model"] != planner.model_id or proposed.keys() != {r["case"] for r in rows}:
        raise ValueError("changed study or model")
    for r in rows:
        uid = r["case"]
        trial = Record.load(r["record"])
        for key, decision in proposed[uid].items():
            if decision["artifact"] != r["counterfactuals"][str(decision["mask"])]:
                raise ValueError("artifact drift")
            if any(trial.observe(b) != z for b, z in decision["probes"]):
                raise ValueError("incorrect transcript")
            r["predictions"][key] = {**decision, **study._usage(cases[uid].job, usage, decision)}
    gated = [[Record.load(r["record"]) for r in rows if r["stage"] == k] for k in STAGES[2:]]
    held = [r for r in rows if r["stage"] in study.EVALUATION]
    dated = [r for r in held if r["stage"] != "independent"]
    return manifest, seal, proposed, gated, held, dated


def comparison(slug):
    folder, planner, usage, prefix, trace = calibration(slug)
    policies, search = select(prefix, Strategy(**trace["selector"]["strategy"]))
    manifest, seal, proposed, gated, held, dated = replay_controls(folder, planner, usage, policies)
    arms = {}
    for key in policies:
        actual = {r.uid: proposed[r.uid][key]["mask"] for block in gated for r in block}
        extra = 24 if key == "shared-decoder-pair" else 0
        arms[key] = {
            "gate": check_gate(*gated, actual),
            "search": search[key],
            "candidate_total_including_decoder": extra + len(search[key]["trials"]),
            "within_original_cap": extra + len(search[key]["trials"]) <= 24,
            "dated": values(dated, key),
            "hard": values([r for r in dated if r["stage"] == "hard"], key),
            "independent": values([r for r in held if r["stage"] == "independent"], key),
            "targeted_minus_control": paired(dated, "targeted", key),
        }
    return {
        "model": planner.model_id,
        "decision_seal": seal,
        "source": manifest["audit_sha256"],
        "controls": arms,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("work/constant"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for model in MODELS:
        result = comparison(model)
        study.dump(args.out / (model + ".json"), result)
        if args.check:
            published = ROOT / "evidence/constant" / (model + ".json")
            if canonical(result) != canonical(json.loads(published.read_text())):
                raise ValueError("constant control failed to replay")
        for arm, x in result["controls"].items():
            q = x["dated"]
            print(
                model,
                arm,
                x["search"]["chosen"],
                q["correct"],
                q["minimal_repairs"],
                x["targeted_minus_control"]["ci95"],
                flush=True,
            )
