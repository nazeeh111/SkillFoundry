"""Fixed report planners. The inference engine returns one typed operation."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Protocol

from .core import digest

OPS = ("sum", "mean", "min", "max", "range", "median")
SYSTEM = (
    "Choose the requested statistic. Reply with exactly one capital letter. "
    "A sum, B arithmetic mean, C minimum, D maximum, E max minus min, F median."
)
# A reusable procedural skill. These transformations are part of the declared menu.
# They are never inferred from target values.
RULES = (
    (r"\b(?:roll up|combined reading|cumulative reading)\b", "sum"),
    (r"\b(?:per-day equivalent|evenly shared level|equal daily share)\b", "average"),
    (r"\b(?:floor|lower envelope|bottom observation)\b", "minimum"),
    (r"\b(?:ceiling|upper envelope|top observation)\b", "maximum"),
    (r"\b(?:full swing|distance between extremes|peak-to-trough gap)\b", "range"),
    (r"\b(?:central rank|middle after sorting|second quartile)\b", "median"),
)


def instruct(request: str, guided: bool) -> str:
    if not guided:
        return request
    for pattern, replacement in RULES:
        request = re.sub(pattern, replacement, request, flags=re.IGNORECASE)
    return request


def words(text: str) -> tuple[str, ...]:
    return tuple(re.findall("[a-z]+", text.lower()))


class Planner(Protocol):
    model_id: str

    def plan(self, request: str) -> str: ...


# Equal priors, multinomial naive Bayes. This tiny, inspectable training corpus is
# fixed before any of the weekly reports. Version two adds vocabulary only here.
_CORPUS = (
    "sum add total combined total amount summation",
    "average mean arithmetic average typical daily average",
    "minimum lowest low smallest least minimum bottom",
    "maximum highest high largest greatest maximum top",
    "range spread difference gap between highest lowest",
    "median midpoint middle value sorted center median",
)
_EXTENSION = (
    "roll up combined reading cumulative reading",
    "per day equivalent evenly shared level equal daily share",
    "floor lower envelope bottom observation",
    "ceiling upper envelope top observation",
    "full swing distance between extremes peak to trough gap",
    "central rank middle after sorting second quartile",
)


class Compact:
    """Offline classifier for the reproducible exercise and upgrade study."""

    def __init__(self, version: int = 1):
        if version not in (1, 2):
            raise ValueError("unknown compact model")
        corpus = tuple(a + (" " + b if version == 2 else "") for a, b in zip(_CORPUS, _EXTENSION))
        counts = [Counter(words(text)) for text in corpus]
        vocabulary = sorted(set().union(*counts))
        self._weights = {
            word: tuple(
                math.log((row[word] + 1) / (sum(row.values()) + len(vocabulary))) for row in counts
            )
            for word in vocabulary
        }
        self.model_id = f"compact-v{version}-" + digest(corpus)

    def plan(self, request: str) -> str:
        cols = [self._weights[word] for word in words(request) if word in self._weights]
        scores = [sum(col[i] for col in cols) for i in range(len(OPS))]
        return OPS[scores.index(max(scores))]


class ChatPlanner:
    """Works with either a local GGUF worker or a constrained Codex executor."""

    def __init__(self, backend, model_id: str):
        self.backend = backend
        self.model_id = model_id

    def plan(self, request: str) -> str:
        reply = self.backend.chat(SYSTEM, request, max_tokens=4)
        letter = reply["text"].strip()
        if re.fullmatch("[A-F]", letter):
            return OPS[ord(letter) - ord("A")]
        return "invalid"


class FrozenTable:
    """Content-addressed route replay. Missing prompts may never fall through."""

    def __init__(self, table: dict[str, str], model_id: str):
        self._table = dict(table)
        if not table or any(v not in (*OPS, "invalid") for v in table.values()):
            raise ValueError("invalid frozen response table")
        self.model_id = model_id + "-" + digest(self._table)

    def plan(self, request: str) -> str:
        try:
            return self._table[request]
        except KeyError as error:
            raise ValueError("prompt absent from this frozen response table") from error
