"""Reconstruct a frozen selector's decision using only the observed transcript."""

from __future__ import annotations

from .core import BITS, Signal, decide, name
from .learn import Selector


def explain(policy: Selector, report: dict) -> dict:
    """Return the initial preference and each update, without invoking an agent or grader.

    The scores summarize an approximate decision model. They are not
    measured success probabilities. Matching a transcript does not certify
    that the external observations were correct.
    """
    if not isinstance(policy, Selector):
        raise TypeError("expected a fitted report selector")
    symptom = report["symptom"]
    probes = report["probes"]
    if type(symptom) is not str or type(probes) is not list:
        raise ValueError("malformed recorded decision")
    group = symptom if symptom in policy.rates else "*"
    rates = policy.rates[group]
    remaining = list(BITS)
    steps = []

    def preference():
        score, action = policy._best(rates)
        return {"change": name(action), "score": round(score, 8)}

    initial = preference()
    prior = {name(b): round(p, 8) for b, p in rates.items()}

    def answer(bit):
        nonlocal rates
        i = len(steps)
        if i >= len(probes):
            raise ValueError("incomplete diagnostic transcript")
        item = probes[i]
        if (
            type(item) is not list
            or len(item) != 2
            or item[0] != name(bit)
            or type(item[1]) is not int
            or item[1] not in (-1, 0, 1)
        ):
            raise ValueError("transcript does not match the selected question")
        observed = item[1]
        acquisition = {name(b): round(policy._information(rates, b), 8) for b in remaining}
        remaining.remove(bit)
        before = rates[bit]
        probability, rates = policy._update(rates, bit, observed)
        steps.append(
            {
                "question": name(bit),
                "acquisition_scores": acquisition,
                "sign": observed,
                "estimated_sign_probability": round(probability, 8),
                "component_before": round(before, 8),
                "component_after": round(rates[bit], 8),
                "preferred_after": preference(),
            }
        )
        return observed

    choice = decide(policy, Signal(symptom), answer, allowed=policy.allowed)
    if len(probes) != len(steps) or report["change"] != name(choice.mask):
        raise ValueError("recorded decision differs from the active selector")
    return {
        "cohort": group,
        "estimated_component_rates": prior,
        "acquisition": policy.strategy.acquisition,
        "initial": initial,
        "steps": steps,
        "changed_preference": initial["change"] != name(choice.mask),
    }
