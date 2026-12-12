"""A deliberately finite intervention language and the protected trial protocol.

A policy gets a short observation plus a capability to run a few diagnostics.
Only the owner supplies the executor and scorer. A proposal is data, never code.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

VERSION = "0.1.0"
PROTOCOL = "weekly-report/1"
ACTIONS = ("guide", "dialect", "glossary", "window", "merge")
BITS = tuple(1 << i for i in range(len(ACTIONS)))
GUIDE, DIALECT, GLOSSARY, WINDOW, MERGE = BITS
MAX_EDITS = 2
PROBE_LIMIT = 2
MENU = tuple(
    sum(group) for size in range(MAX_EDITS + 1) for group in itertools.combinations(BITS, size)
)


def canonical(value) -> str:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def validate(mask: int) -> int:
    if type(mask) is not int or mask not in MENU:
        raise ValueError("proposal outside the finite one- and two-change menu")
    return mask


def name(mask: int) -> str:
    validate(mask)
    return "+".join(a for a, b in zip(ACTIONS, BITS) if b & mask) or "native"


def parse(spec: str) -> int:
    if spec == "native":
        return 0
    if type(spec) is not str:
        raise ValueError("expected a change name")
    parts = spec.split("+")
    if len(set(parts)) != len(parts) or any(a not in ACTIONS for a in parts):
        raise ValueError("unknown or repeated intervention")
    return validate(sum(BITS[ACTIONS.index(a)] for a in parts))


@dataclass(frozen=True)
class Signal:
    """Coarse baseline symptom and public request words. No target, time or task ID."""

    symptom: str
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class Decision:
    mask: int
    probes: tuple[tuple[int, int], ...]


class Policy(Protocol):
    def __call__(self, signal: Signal, ask: Callable[[int], int]) -> int: ...


def decide(
    policy: Policy,
    signal: Signal,
    probe: Callable[[int], int],
    *,
    allowed: Iterable[int] = MENU,
    limit: int = PROBE_LIMIT,
) -> Decision:
    """Run one feedback-free choice. Duplicate queries are charged once."""
    if type(limit) is not int or not 0 <= limit <= PROBE_LIMIT:
        raise ValueError("invalid diagnostic limit")
    eligible = frozenset(validate(m) for m in allowed)
    seen: dict[int, int] = {}

    def ask(bit: int) -> int:
        if type(bit) is not int or bit not in BITS:
            raise ValueError("undeclared probe")
        if bit not in seen:
            if len(seen) >= limit:
                raise ValueError("diagnostic budget exhausted")
            value = probe(bit)
            if type(value) is not int or value not in (-1, 0, 1):
                raise ValueError("diagnostics must return a signed change")
            seen[bit] = value
        return seen[bit]

    choice = validate(policy(signal, ask))
    if choice not in eligible:
        raise ValueError("inactive or inapplicable change")
    return Decision(choice, tuple(seen.items()))


@dataclass(frozen=True)
class Record:
    """A closed, already scored calibration case. Never passed for the current job."""

    uid: str
    signal: Signal
    signs: tuple[int, ...]
    passed: tuple[int, ...]

    def __post_init__(self):
        if len(self.signs) != len(BITS) or any(
            type(v) is not int or abs(v) > 1 for v in self.signs
        ):
            raise ValueError("malformed probe outcomes")
        if len(set(self.passed)) != len(self.passed):
            raise ValueError("repeated outcome")
        for mask in self.passed:
            validate(mask)

    def observe(self, bit: int) -> int:
        return self.signs[BITS.index(bit)]

    @property
    def minima(self) -> tuple[int, ...]:
        if not self.passed:
            return ()
        k = min(m.bit_count() for m in self.passed)
        return tuple(m for m in self.passed if m.bit_count() == k)

    def serialize(self) -> dict:
        return asdict(self)

    @classmethod
    def load(cls, data: dict) -> Record:
        s = data["signal"]
        return cls(
            data["uid"],
            Signal(s["symptom"], tuple(s["words"])),
            tuple(data["signs"]),
            tuple(data["passed"]),
        )


def utility(record: Record, mask: int) -> float:
    """Prefer a correct answer, then fewer edits. Zero credit for incorrect output."""
    return float(validate(mask) in record.passed) * (1 - 0.06 * mask.bit_count())


def disjoint(*groups: Sequence[str]) -> None:
    ids = [key for group in groups for key in group]
    if len(set(ids)) != len(ids):
        raise ValueError("a case was reused across protocol roles")
