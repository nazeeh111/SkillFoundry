"""A concrete agent, independent of task generation and scoring.

Input consists of dated decimal CSV pages and a statistic request. No paths
are resolved from page contents. A failure produces a partial artifact.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from .core import DIALECT, GLOSSARY, GUIDE, MERGE, WINDOW, Signal, validate
from .router import OPS, Planner, instruct, words

ALIASES = {"wind": "AWND", "precipitation": "PRCP", "temp_min": "TMIN", "temp_max": "TMAX"}


@dataclass(frozen=True)
class Job:
    request: str
    quantity: str
    start: str
    end: str
    pages: tuple[str, ...]

    def __post_init__(self):
        if self.quantity not in ALIASES:
            raise ValueError("unknown reporting quantity")
        if type(self.pages) is not tuple or not 1 <= len(self.pages) <= 8:
            raise ValueError("supply one to eight CSV pages")
        if any(
            not isinstance(p, str) or not 0 < len(p) <= 65536 or "\x00" in p for p in self.pages
        ):
            raise ValueError("invalid page size or encoding")
        if not isinstance(self.request, str) or not 0 < len(self.request) <= 512:
            raise ValueError("invalid request")
        if any(date.fromisoformat(x).isoformat() != x for x in (self.start, self.end)):
            raise ValueError("dates must be ISO formatted")
        if not 0 <= (date.fromisoformat(self.end) - date.fromisoformat(self.start)).days < 366:
            raise ValueError("invalid reporting interval")

    @classmethod
    def load(cls, data: dict) -> Job:
        if type(data) is not dict or set(data) != {"request", "quantity", "start", "end", "pages"}:
            raise ValueError("unexpected job fields")
        if type(data["pages"]) is not list:
            raise ValueError("pages must be an array")
        return cls(**{**data, "pages": tuple(data["pages"])})


@dataclass(frozen=True)
class Report:
    operation: str
    entries: tuple[tuple[str, str], ...]
    value: str | None

    def serialize(self) -> dict:
        return asdict(self)


def _reader(page: str, adaptive: bool):
    sep = ","
    if adaptive:
        header = page.split("\n", 1)[0]
        sep = max(",;\t", key=header.count)
    return csv.DictReader(io.StringIO(page, newline=""), delimiter=sep, strict=True)


def _dates(pages: Iterable[str]) -> set[str]:
    # Independent of column names and field separator, only inspects row keys.
    return {d for p in pages for d in re.findall(r"(?m)^(\d{4}-\d\d-\d\d)[,;\t]", p)}


def _entries(job: Job, patch: int) -> tuple[tuple[str, str], ...]:
    result: dict[str, str] = {}
    for page in job.pages if patch & MERGE else job.pages[:1]:
        try:
            for row in _reader(page, bool(patch & DIALECT)):
                day = row.get("date", "")
                if not day or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
                    continue
                try:
                    date.fromisoformat(day)
                except ValueError:
                    continue
                if patch & WINDOW and not job.start <= day <= job.end:
                    continue
                raw = row.get(job.quantity)
                if raw is None and patch & GLOSSARY:
                    raw = row.get(ALIASES[job.quantity])
                if not raw:
                    continue
                if patch & DIALECT:
                    raw = raw.strip().replace(",", ".")
                if not re.fullmatch(r"-?\d{1,9}(?:\.\d{1,6})?", raw):
                    continue
                result[day] = raw
        except csv.Error:
            continue
    return tuple(sorted(result.items()))


def _reduce(op: str, values: list[Decimal]) -> str | None:
    if not values or op not in OPS:
        return None
    xs = sorted(values)
    n = len(xs)
    with localcontext() as ctx:
        ctx.prec = 32
        value = {
            "min": xs[0],
            "max": xs[-1],
            "sum": sum(xs),
            "mean": sum(xs) / n,
            "range": xs[-1] - xs[0],
            "median": (xs[(n - 1) // 2] + xs[n // 2]) / 2,
        }[op]
        rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        return str(rounded) if rounded else "0.00"


def execute(job: Job, patch: int, planner: Planner) -> Report:
    validate(patch)
    op = planner.plan(instruct(job.request, bool(patch & GUIDE)))
    if op not in OPS:
        op = "invalid"
    entries = _entries(job, patch)
    return Report(op, entries, _reduce(op, [Decimal(v) for _, v in entries]))


def symptom(job: Job, report: Report) -> Signal:
    count = len(report.entries)
    days = (date.fromisoformat(job.end) - date.fromisoformat(job.start)).days + 1
    if not count:
        label = "empty"
    elif count < days:
        label = "short"
    elif count > days:
        label = "long"
    elif report.value is None:
        label = "invalid"
    else:
        label = "complete"
    return Signal(label, tuple(sorted(set(words(job.request)))))


def diagnose(job: Job, base: Report, planner: Planner, bit: int) -> int:
    """Compare stages on observable behavior. There is no oracle parameter."""
    if bit == GUIDE:
        candidate = planner.plan(instruct(job.request, True))
        return -1 if candidate not in OPS else int(candidate != base.operation)
    if bit == DIALECT:

        def shape(adaptive):
            try:
                return int("date" in (_reader(job.pages[0], adaptive).fieldnames or []))
            except csv.Error:
                return 0

        return shape(True) - shape(False)
    if bit == GLOSSARY:
        header = re.split(r"[,;\t]", job.pages[0].split("\n", 1)[0])
        return int(job.quantity not in header and ALIASES[job.quantity] in header)
    if bit == WINDOW:
        return int(any(day < job.start or day > job.end for day in _dates(job.pages)))
    if bit == MERGE:
        return int(bool(_dates(job.pages[1:]) - _dates(job.pages[:1])))
    raise ValueError("unknown diagnostic")
