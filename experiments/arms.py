"""Matched policy arms. All optimizers see only the closed public prefix."""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from skillfoundry.core import (
    BITS,
    DIALECT,
    GLOSSARY,
    GUIDE,
    MENU,
    MERGE,
    WINDOW,
    decide,
    name,
    utility,
)
from skillfoundry.learn import Selector, fit

from .upstream.gepa.adapter import optimize as gepa
from .upstream.harness2.adapter import compose
from .upstream.skillopt.adapter import optimize as skillopt

BUDGET = 24
DEFAULT = {
    "empty": (DIALECT, GLOSSARY),
    "short": (MERGE, GUIDE),
    "long": (WINDOW, MERGE),
    "complete": (GUIDE, WINDOW),
    "invalid": (GUIDE, DIALECT),
}


def native(signal, ask):
    return 0


def _compose(pair, ask, fallback=0):
    return compose(0, list(pair), ask, fallback, root=Path("."))["choice"]


def fresh(signal, ask):
    """Start from scratch using only the two mechanistically plausible tests."""
    return _compose(DEFAULT[signal.symptom], ask)


def phrase_rule(signal, ask):
    """A hand-engineered, symptom-specific rule with access to guide vocabulary."""
    # Signal includes only public words. Test phrases by membership, not by raw task ID.
    import re

    from skillfoundry.router import RULES, words

    known = set(signal.words)
    hinted = False
    for pattern, _ in RULES:
        for term in re.findall(r"\(\?:([^)]+)\)", pattern)[0].split("|"):
            if set(words(term)) <= known:
                hinted = True
    if signal.symptom == "empty":
        # A failed delimiter check suggests an unfamiliar schema.
        first = DIALECT if ask(DIALECT) > 0 else GLOSSARY
        next_bit = GUIDE if hinted else (WINDOW if first == DIALECT else MERGE)
        return first | (next_bit if ask(next_bit) > 0 else 0)
    return fresh(signal, ask)


def retrieve(signal, ask, *, history):
    """Nearest solved case, including its probe transcript and request words."""
    signs = {b: ask(b) for b in DEFAULT[signal.symptom]}
    words = set(signal.words)

    def score(r):
        text = set(r.signal.words)
        return (
            int(r.signal.symptom == signal.symptom)
            + sum(z == r.observe(b) for b, z in signs.items())
            + len(text & words) / max(len(text | words), 1)
        )

    return max(history, key=score).minima[0]


def _empirical(rows):
    if not rows:
        return 0
    return max(MENU, key=lambda m: (sum(utility(r, m) for r in rows), -m.bit_count(), -m))


@dataclass(frozen=True)
class Program:
    """A short procedure shared by the bounded SkillOpt and GEPA optimizers."""

    pairs: tuple[tuple[int, int], ...]
    backoff: bool

    def text(self, h2):
        routes = ", ".join(f"{sym}={name(a)}/{name(b)}" for sym, (a, b) in zip(DEFAULT, self.pairs))
        decode = "compose positive probes" if h2 else "choose best matched outcome"
        fallback = "symptom prior" if self.backoff else "native"
        return f"Inspect {routes}. Then {decode}. Fallback to {fallback}."

    def compile(self, train, h2):
        tables = {}
        for sym, pair in zip(DEFAULT, self.pairs):
            rows = [r for r in train if r.signal.symptom == sym]
            fallback = _empirical(rows) if self.backoff else 0
            groups = {}
            for r in rows:
                groups.setdefault(tuple(r.observe(b) for b in pair), []).append(r)
            lookup = {k: _empirical(group) for k, group in groups.items()}
            tables[sym] = (pair, fallback, lookup)

        def apply(signal, ask):
            pair, fallback, lookup = tables[signal.symptom]
            if h2:
                return _compose(pair, ask, fallback)
            return lookup.get(tuple(ask(b) for b in pair), fallback)

        return apply


def programs():
    """Twelve question schedules times two fallback strategies."""
    plans = [tuple(DEFAULT.values())]
    for pair in itertools.combinations(BITS, 2):
        plans.append((pair,) * len(DEFAULT))
    plans.append(
        ((DIALECT, MERGE), (WINDOW, GUIDE), (WINDOW, GUIDE), (GUIDE, DIALECT), (GUIDE, MERGE))
    )
    return [Program(plan, backoff) for plan in plans for backoff in (False, True)]


def _panel(train, valid, h2):
    specs = programs()
    assert len(specs) == BUDGET
    compiled = [p.compile(train, h2) for p in specs]
    # Leave the current training observation out when scoring a fitted table.
    folds = [tuple(r for r in train if r.uid != held.uid) for held in train]
    x = []
    for spec in specs:
        x.append(
            [
                utility(row, decide(spec.compile(fold, h2), row.signal, row.observe).mask)
                for row, fold in zip(train, folds)
            ]
        )
    y = [
        [utility(row, decide(policy, row.signal, row.observe).mask) for row in valid]
        for policy in compiled
    ]
    return [s.text(h2) for s in specs], x, y, compiled


def _search(algorithm, names, x, y, seed, indices):
    panel = [[row[i] for i in indices] for row in (names, x, y)]
    result = algorithm(*panel, seed=seed, budget=len(indices))
    if len(result["visited"]) > len(indices):
        raise RuntimeError("optimizer overspent")
    return {**result, "panel_indices": indices, "selected": indices[result["best"]]}


def _hybrid(first, second, names, x, y, seed):
    # Spend twelve proposals on each, counting the warm-start seed twice.
    # Interleave fallbacks in both panels instead of giving one all the priors.
    left = [i for i in range(24) if (i // 2) % 2 == 0]
    right = [i for i in range(24) if i not in left]
    a = _search(first, names, x, y, seed, left)
    b = _search(second, names, x, y, seed, [a["selected"], *right[:11]])
    return [a, b]


def suite(train, valid, seed=17, *, replay_search=None):
    """Freeze all policies before accessing any independent check or evaluation case.

    A pinned search trace can replace optional upstream dependencies for offline
    analysis. Exact native re-execution is a separate command.
    """
    learned, trials = fit(train, valid)
    fixed = Selector(train)
    solved = [r for r in train if r.minima]
    arms = {
        "native": native,
        "fresh": fresh,
        "rule": phrase_rule,
        "history": partial(retrieve, history=solved),
        "unprobed": partial(learned.choose, schedule=()),
        "fixed-strategy": fixed,
        "targeted": learned,
    }

    def learned_h2(signal, ask):
        inspected = []

        def observe(bit):
            inspected.append(bit)
            return ask(bit)

        learned(signal, observe)
        return _compose(inspected, ask)

    arms["targeted+h2"] = learned_h2

    def matched_probes(signal, ask):
        return learned.choose(signal, ask, DEFAULT[signal.symptom])

    arms["fixed-probes"] = matched_probes

    # An exogenous random schedule is supplied per case by the outer protocol.
    arms["random"] = learned
    scrambled = list(train)
    random.Random(seed).shuffle(scrambled)
    from dataclasses import replace

    shuffled = [replace(r, passed=other.passed) for r, other in zip(train, scrambled)]
    arms["shuffled"] = Selector(shuffled, learned.strategy)
    trace = {"trials": trials, "selector": learned.describe(), "optimizers": {}, "panels": {}}
    for h2 in (False, True):
        suffix = "+h2" if h2 else ""
        names, x, y, compiled = _panel(train, valid, h2)
        trace["panels"]["compose" if h2 else "conditional"] = {
            "programs": names,
            "train": x,
            "valid": y,
        }
        for label, engines in (
            ("skillopt", (skillopt,)),
            ("gepa", (gepa,)),
            ("skillopt+gepa", (skillopt, gepa)),
            ("gepa+skillopt", (gepa, skillopt)),
        ):
            key = label + suffix
            if replay_search is not None:
                steps = replay_search[key]
            elif len(engines) == 1:
                steps = [_search(engines[0], names, x, y, seed, list(range(BUDGET)))]
            else:
                steps = _hybrid(*engines, names, x, y, seed)
            visits = sum(len(s["visited"]) for s in steps)
            if visits > BUDGET or visits < 1:
                raise ValueError("invalid cumulative search budget")
            arms[key] = compiled[steps[-1]["selected"]]
            trace["optimizers"][key] = steps
    return arms, trace


def apply(arms, signal, observe, random_pair):
    decisions = {}
    for key, policy in arms.items():
        if key == "random":
            policy = partial(policy.choose, schedule=random_pair)
        decisions[key] = decide(policy, signal, observe)
    return decisions
