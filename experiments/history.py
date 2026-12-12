"""Post-score controls allowing retrieval of nonminimal successful interventions."""

from __future__ import annotations

import argparse
import json
from functools import partial
from math import isqrt, lcm
from pathlib import Path

from skillfoundry import Record, Selector, Strategy, decide
from skillfoundry.core import BITS, MENU, canonical
from skillfoundry.library import check_gate

from . import arms, constant, study
from .analyze import paired, values

SIZES = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 24, 48)


def ranked(signal, observations, solved):
    """Original history similarity, in decreasing order with earliest training ties first."""
    words = set(signal.words)

    def similarity(row):
        previous = set(row.signal.words)
        return (
            int(row.signal.symptom == signal.symptom)
            + sum(sign == row.observe(b) for b, sign in observations)
            + len(words & previous) / max(1, len(words | previous))
        )

    return sorted(solved, key=similarity, reverse=True)


def best(neighbors, k, reciprocal=False):
    """Evaluate all action sets. Use integer-scaled reciprocal weights to preserve exact ties."""
    rows = neighbors[:k]
    if not rows or k <= 0:
        raise ValueError("no usable history")
    factor = lcm(*range(1, len(rows) + 1)) if reciprocal else 1
    votes = dict.fromkeys(MENU, 0)
    for rank, row in enumerate(rows, 1):
        weight = factor // rank if reciprocal else 1
        for mask in row.passed:
            votes[mask] += weight * (100 - 6 * mask.bit_count())
    return max(MENU, key=lambda m: (votes[m], -m.bit_count()))


def observed(signal, ask, acquisition):
    answers = []

    def request(b):
        sign = ask(b)
        answers.append((b, sign))
        return sign

    if acquisition is None:
        for b in arms.DEFAULT[signal.symptom]:
            request(b)
    else:
        acquisition(signal, request)
    return answers


def retrieve(signal, ask, *, solved, k, reciprocal=False, acquisition=None):
    history = ranked(signal, observed(signal, ask, acquisition), solved)
    return best(history, k, reciprocal)


def prepare(prefix, log):
    train, valid = prefix[:48], prefix[48:]
    if (len(train), len(valid)) != (48, 16):
        raise ValueError("wrong history")
    solved = [r for r in train if r.minima]
    learned = Selector(train, Strategy(**log["selector"]["strategy"]))
    if canonical(learned.describe()) != canonical(log["selector"]):
        raise ValueError("selector differs")
    original = partial(arms.retrieve, history=solved)
    rankings = [ranked(r.signal, observed(r.signal, r.observe, None), solved) for r in valid]
    trials = []
    for reciprocal in (False, True):
        for k in SIZES:
            masks = [best(rows, k, reciprocal) for rows in rankings]
            points = sum(
                100 - 6 * m.bit_count() for r, m in zip(valid, masks, strict=True) if m in r.passed
            )
            trials.append({"size": k, "reciprocal": reciprocal, "points": points, "choices": masks})
    if len(trials) != arms.BUDGET or trials[0]["choices"] != [
        decide(original, r.signal, r.observe).mask for r in valid
    ]:
        raise ValueError("one-neighbor control drift")
    winner = max(range(len(trials)), key=lambda j: trials[j]["points"])
    top = trials[winner]
    size = isqrt(len(solved))
    policies = {
        "one": partial(retrieve, solved=solved, k=1),
        "neighborhood": partial(
            retrieve, solved=solved, k=top["size"], reciprocal=top["reciprocal"]
        ),
        "same-transcript": partial(retrieve, solved=solved, k=size, acquisition=learned),
    }
    return policies, {
        "solvable": len(solved),
        "matched_size": size,
        "selected": winner,
        "validation": trials,
    }


def novelty(reference, hard):
    minima = {m for r in reference for m in r.minima}
    successful = {m for r in reference if 0 not in r.passed for m in r.passed}
    pairs = [r.minima for r in hard if r.minima and r.minima[0].bit_count() == 2]
    return {
        "reference_jobs": len(reference),
        "hard_jobs_requiring_pair": len(pairs),
        "no_previously_minimal_pair": sum(minima.isdisjoint(ms) for ms in pairs),
        "some_pair_previously_helped": sum(not successful.isdisjoint(ms) for ms in pairs),
        "components_seen_separately": sum(
            any(all(b in minima for b in BITS if b & m) for m in ms) for ms in pairs
        ),
    }


def check_transcripts(reference, decisions):
    for row in reference:
        predictions = decisions[row["case"]]
        for new, old in (
            ("one", "history"),
            ("neighborhood", "history"),
            ("same-transcript", "targeted"),
        ):
            candidate = predictions[new]
            previous = row["predictions"][old]
            if canonical(candidate["probes"]) != canonical(previous["probes"]):
                raise ValueError("changed diagnostic information")
            if new == "one" and (
                candidate["mask"] != previous["mask"]
                or candidate["artifact"] != previous["artifact"]
            ):
                raise ValueError("one-neighbor retrieval did not reproduce")


def analyze(slug):
    folder, planner, usage, prefix, log = constant.calibration(slug)
    policies, settings = prepare(prefix, log)
    manifest, seal, proposals, gates, held, dated = constant.replay_controls(
        folder, planner, usage, policies
    )
    reference = study.read_rows(folder / "audit.jsonl.gz")
    check_transcripts(reference, proposals)
    resources = json.loads((folder / "accounting.json").read_text())["common"]
    hard = [r for r in dated if r["stage"] == "hard"]
    others = [Record.load(r["record"]) for r in dated if r["stage"] != "hard"]
    joint = [Record.load(r["record"]) for r in hard]
    gates_and_train = prefix + gates[0] + gates[1]
    support = {
        str(len(prior)): novelty(prior, joint)
        for prior in (prefix[:48], prefix, gates_and_train, gates_and_train + others)
    }
    scores = {}
    for key in ("history", "fresh", "random", "targeted", "neighborhood", "same-transcript"):
        totals = values(held, key)
        for resource in ("routes", "tokens", "probes"):
            if totals[resource] > resources["max_evaluation_" + resource]:
                raise ValueError("overspent")
        scores[key] = {
            "dated": values(dated, key),
            "hard": values(hard, key),
            "independent": values([r for r in held if r["stage"] == "independent"], key),
            "recovery": values([r for r in dated if r["stage"] == "recovery"], key),
            "evaluation_budget": {k: totals[k] for k in ("routes", "tokens", "probes")},
        }
        if key in policies:
            pregraded = {r.uid: proposals[r.uid][key]["mask"] for block in gates for r in block}
            scores[key]["gate"] = check_gate(*gates, pregraded)
            scores[key]["targeted_minus_control"] = paired(dated, "targeted", key)
    return {
        "model": planner.model_id,
        "source": manifest["audit_sha256"],
        "decisions": seal,
        "fitting": settings,
        "novelty": support,
        "evaluation": scores,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--out", type=Path, default=Path("work/history"))
    args = cli.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for model in constant.MODELS:
        result = analyze(model)
        study.dump(args.out / f"{model}.json", result)
        if args.check:
            published = constant.ROOT / "evidence" / "history" / f"{model}.json"
            if json.loads(published.read_text()) != result:
                raise ValueError("history regrade drift")
        print(model, result["novelty"]["158"])
        for k, x in result["evaluation"].items():
            print(
                k,
                x["dated"]["correct"],
                x["dated"]["minimal_repairs"],
                x["hard"]["joint_repaired"],
                flush=True,
            )


if __name__ == "__main__":
    main()
