"""Costed active diagnosis from scored counterfactuals.

No request text is retained by the fitted model. Its sufficient statistics
are small enough to inspect as JSON. All trial selection happens outside
the grader, including the choice of which question to ask next.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

from .core import BITS, MENU, PROBE_LIMIT, Record, Signal, decide, disjoint, name, utility, validate


@dataclass(frozen=True)
class Strategy:
    prior: float = 0.25
    exact: float = 0.5
    acquisition: str = "value"

    def __post_init__(self):
        if self.prior not in (0.05, 0.25, 1.0, 4.0) or self.exact not in (0.0, 0.5, 1.0):
            raise ValueError("unknown hyperparameter")
        if self.acquisition not in ("value", "uncertainty"):
            raise ValueError("unknown acquisition rule")


STRATEGIES = tuple(
    Strategy(*args)
    for args in itertools.product((0.05, 0.25, 1.0, 4.0), (0.0, 0.5, 1.0), ("value", "uncertainty"))
)


def _required(r: Record, bit: int) -> float:
    # Ties give fractional votes, not contradictory hard labels.
    masks = r.minima
    return sum(bool(m & bit) for m in masks) / len(masks)


def _normalize(counts):
    # These probabilities enter content-addressed packages. Use the same
    # accurate normalization across Python versions.
    total = math.fsum(counts)
    return tuple(n / total for n in counts)


DEFAULT_STRATEGY = Strategy()


class Selector:
    """Learn likely changes and diagnostic reliability, then query by decision value."""

    def __init__(
        self,
        records: Sequence[Record],
        strategy: Strategy = DEFAULT_STRATEGY,
        allowed: Sequence[int] = MENU,
    ):
        self.strategy = strategy
        selected = frozenset(validate(m) for m in allowed)
        self.allowed = tuple(m for m in MENU if m in selected)
        if 0 not in selected:
            raise ValueError("the unchanged agent must remain a choice")
        disjoint([r.uid for r in records])
        rows = [r for r in records if r.minima]
        if not rows:
            raise ValueError("no observed effective intervention")
        self.unsolved = len(records) - len(rows)
        self.support = len(rows)
        self.rates = {}
        self.likelihood = {}
        a = strategy.prior
        for symptom in sorted({r.signal.symptom for r in rows} | {"*"}):
            cohort = [r for r in rows if symptom == "*" or r.signal.symptom == symptom]
            self.rates[symptom] = {
                b: (a + math.fsum(_required(r, b) for r in cohort)) / (2 * a + len(cohort))
                for b in BITS
            }
        for b in BITS:
            # P(diagnostic sign | component absent/present in a minimum repair)
            counts = [[a] * 3, [a] * 3]
            for r in rows:
                weight = _required(r, b)
                counts[1][1 + r.observe(b)] += weight
                counts[0][1 + r.observe(b)] += 1 - weight
            self.likelihood[b] = tuple(_normalize(row) for row in counts)

    def describe(self) -> dict:
        return {
            "strategy": asdict(self.strategy),
            "solvable": self.support,
            "unsolved": self.unsolved,
            "menu": [name(m) for m in self.allowed],
            "priors": {
                sym: {name(b): p for b, p in row.items()} for sym, row in self.rates.items()
            },
            "signs_if_absent_present": {name(b): v for b, v in self.likelihood.items()},
        }

    def _update(self, rates, bit, z):
        l0, l1 = self.likelihood[bit]
        pos = rates[bit] * l1[z + 1]
        total = pos + (1 - rates[bit]) * l0[z + 1]
        return total, {**rates, bit: pos / total}

    def _best(self, rates):
        def value(mask):
            cover = math.prod(1 - rates[b] for b in BITS if not b & mask)
            necessary = math.prod(rates[b] for b in BITS if b & mask)
            exact = self.strategy.exact
            return cover * (1 - exact + exact * necessary) * (1 - 0.06 * mask.bit_count())

        return max(
            ((value(m), m) for m in self.allowed),
            key=lambda item: (item[0], -item[1].bit_count(), -item[1]),
        )

    def _information(self, rates, b):
        # Expected post-query utility. The current utility is common to all choices.
        if self.strategy.acquisition == "uncertainty":
            return rates[b] * (1 - rates[b])
        total = 0.0
        for z in (-1, 0, 1):
            probability, after = self._update(rates, b, z)
            total += probability * self._best(after)[0]
        return total

    def choose(
        self, signal: Signal, ask: Callable[[int], int], schedule: Sequence[int] | None = None
    ) -> int:
        rates = self.rates.get(signal.symptom, self.rates["*"])
        remaining = list(BITS)
        if schedule is not None and (
            len(schedule) > PROBE_LIMIT or len(set(schedule)) != len(schedule)
        ):
            raise ValueError("invalid fixed schedule")
        for index in range(PROBE_LIMIT if schedule is None else len(schedule)):
            b = (
                max(remaining, key=lambda x: self._information(rates, x))
                if schedule is None
                else schedule[index]
            )
            remaining.remove(b)
            _, rates = self._update(rates, b, ask(b))
        return self._best(rates)[1]

    def __call__(self, signal, ask):
        return self.choose(signal, ask)


def fit(
    train: Sequence[Record],
    valid: Sequence[Record],
    allowed: Sequence[int] = MENU,
    *,
    budget: int = 24,
) -> tuple[Selector, list[dict]]:
    """Select the learning strategy using an earlier, disjoint validation block."""
    if not valid or type(budget) is not int or not 1 <= budget <= len(STRATEGIES):
        raise ValueError("validation data and an in-range search budget are required")
    disjoint([r.uid for r in train], [r.uid for r in valid])
    trials = []
    for strategy in STRATEGIES[:budget]:
        model = Selector(train, strategy, allowed)
        choices = [decide(model, r.signal, r.observe, allowed=allowed).mask for r in valid]
        rewards = [utility(r, m) for r, m in zip(valid, choices)]
        trials.append(
            {
                "strategy": asdict(strategy),
                "reward": round(math.fsum(rewards), 8),
                "passed": sum(v > 0 for v in rewards),
                "choices": choices,
            }
        )
    best = max(range(len(trials)), key=lambda i: trials[i]["reward"])
    return Selector(train, STRATEGIES[best], allowed), trials
