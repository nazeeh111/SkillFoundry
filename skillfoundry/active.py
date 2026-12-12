"""Budgeted decision trees for operator-defined agents.

A choice is an index into a host-supplied finite menu. The API deliberately
does not accept Python expressions, tool commands or permission updates.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache

from .core import digest, disjoint


@dataclass(frozen=True)
class Observation:
    """A completed case. Each bit of wins is the result of a different candidate."""

    uid: str
    signs: tuple[int, ...]
    wins: tuple[bool, ...]

    def __post_init__(self):
        if not self.uid or any(type(x) is not int or x not in (-1, 0, 1) for x in self.signs):
            raise ValueError("invalid observational data")
        if not self.wins or any(type(x) is not bool for x in self.wins):
            raise ValueError("expected binary outcome vector")


@dataclass(frozen=True)
class Node:
    fallback: int
    query: int | None = None
    children: tuple[tuple[int, Node], ...] = ()

    def select(self, observe: Callable[[int], int]) -> tuple[int, tuple]:
        trail = []
        node = self
        while node.query is not None:
            sign = observe(node.query)
            if type(sign) is not int or sign not in (-1, 0, 1):
                raise ValueError("invalid probe sign")
            trail.append((node.query, sign))
            branch = dict(node.children).get(sign)
            if branch is None:
                break
            node = branch
        return node.fallback, tuple(trail)


def induce(
    records: Sequence[Observation],
    *,
    depth: int = 2,
    sizes: Sequence[int] | None = None,
    min_leaf: int = 1,
    probe_cost: float = 0.0,
    minimize_edits: bool = False,
) -> Node:
    """Optimize a bounded query tree on *prior* cases by exact backward induction.

    With zero probe cost, maximize solved cases. With minimize_edits, ties
    across the entire tree are resolved by fewer edits to successful cases.
    Splits must improve the fit after subtracting per-observation probe cost.
    An unobserved branch uses the parent decision. Keep outcomes out of select().
    """
    if not records or type(depth) is not int or not 0 <= depth <= 4:
        raise ValueError("need observations and a search depth between zero and four")
    if not 0 <= probe_cost <= 1 or type(min_leaf) is not int or min_leaf < 1:
        raise ValueError("invalid cost or minimum support")
    disjoint([r.uid for r in records])
    n, width = len(records[0].wins), len(records[0].signs)
    if not 1 <= n <= 128 or width > 12:
        raise ValueError("use 1–128 candidates and up to 12 diagnostics")
    if any(len(r.wins) != n or len(r.signs) != width for r in records):
        raise ValueError("inconsistent log schema")
    sizes = tuple(sizes) if sizes is not None else (0,) + (1,) * (n - 1)
    if len(sizes) != n or any(type(k) is not int or k < 0 for k in sizes):
        raise ValueError("invalid change sizes")

    # At zero probe cost the integer scale gives strict lexicographic
    # priority to one more correct case over every possible edit saving.
    scale = 1 + (len(records) * max(sizes) if minimize_edits else 0)

    @lru_cache(None)
    def solve(indices, remaining, budget):
        scores = [
            sum(records[i].wins[m] for i in indices) * (scale - (sizes[m] if minimize_edits else 0))
            for m in range(n)
        ]
        action = max(range(n), key=lambda m: (scores[m], -sizes[m], -m))
        score, tree = scores[action], Node(action)
        if budget and score < scale * len(indices):
            for probe in remaining:
                buckets = defaultdict(list)
                for i in indices:
                    buckets[records[i].signs[probe]].append(i)
                if len(buckets) < 2 or any(len(g) < min_leaf for g in buckets.values()):
                    continue
                rest = tuple(b for b in remaining if b != probe)
                branches = [
                    (z, solve(tuple(g), rest, budget - 1)) for z, g in sorted(buckets.items())
                ]
                reward = sum(x for _, (x, _) in branches) - scale * probe_cost * len(indices)
                if reward > score:
                    score = reward
                    tree = Node(action, probe, tuple((z, t) for z, (_, t) in branches))
        return score, tree

    return solve(tuple(range(len(records))), tuple(range(width)), depth)[1]


def certify_policy(
    policy: Node,
    train_ids: Sequence[str],
    transfer: Sequence[Observation],
    controls: Sequence[Observation],
) -> dict:
    """Compare a frozen tree to index zero. A failed gate leaves a local diagnostic."""
    disjoint(train_ids, [x.uid for x in transfer], [x.uid for x in controls])

    def measure(rows):
        picked = [policy.select(r.signs.__getitem__)[0] for r in rows]
        return {
            "observed": len(picked),
            "original": sum(r.wins[0] for r in rows),
            "wins": sum(not r.wins[0] and r.wins[m] for r, m in zip(rows, picked)),
            "losses": sum(r.wins[0] and not r.wins[m] for r, m in zip(rows, picked)),
        }

    t, c = measure(transfer), measure(controls)
    return {
        "policy": digest(asdict(policy)),
        "transfer": t,
        "controls": c,
        "passed": bool(
            train_ids and t["wins"] and c["original"] and not (t["losses"] + c["losses"])
        ),
    }
