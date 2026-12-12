"""Owner-side generation and grading. Only Case.job crosses the execution boundary."""

from __future__ import annotations

import csv
import hashlib
import io
import random
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from importlib.resources import files
from statistics import median

from .core import BITS, DIALECT, GLOSSARY, GUIDE, MENU, MERGE, WINDOW, Record, name
from .report import Job, Report, diagnose, execute, symptom
from .router import OPS, Planner

SOURCE_SHA = "27219f1ca8dbd94c9b6f4b9f4f52ab2f1eb33dfdcf719cd9fc6481ed50b74549"
SEEN = (0, *BITS, GUIDE | GLOSSARY, DIALECT | WINDOW, GLOSSARY | MERGE, GUIDE | MERGE)
HELD = tuple(m for m in MENU if m not in SEEN)
SPLITS = {
    "train": (0, 48),
    "valid": (48, 64),
    "transfer_gate": (64, 80),
    "regression_gate": (80, 96),
    "recovery": (96, 120),
    "reuse": (120, 144),
    "retention": (144, 158),
    "hard": (158, 182),
}
NAMES = (
    ("sum", "total", "summation"),
    ("average", "mean", "arithmetic mean"),
    ("minimum", "lowest", "smallest"),
    ("maximum", "highest", "largest"),
    ("range", "spread", "range"),
    ("median", "middle value", "median"),
)
TERMS = (
    ("roll up", "combined reading", "cumulative reading"),
    ("per-day equivalent", "evenly shared level", "equal daily share"),
    ("floor", "lower envelope", "bottom observation"),
    ("ceiling", "upper envelope", "top observation"),
    ("full swing", "distance between extremes", "peak-to-trough gap"),
    ("central rank", "middle after sorting", "second quartile"),
)
FIELDS = {"precipitation": "PRCP", "temp_min": "TMIN", "temp_max": "TMAX", "wind": "AWND"}


@dataclass(frozen=True)
class Case:
    uid: str
    job: Job
    expected: Report


def reference(entries: tuple[tuple[str, str], ...], op: str) -> Report:
    """Compute directly from unsliced source values using rational arithmetic."""
    values = [Fraction(x) for _, x in entries]
    statistic = {
        "sum": sum(values),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
        "range": max(values) - min(values),
        "median": median(values),
    }[op]
    cents = round(statistic * 100)
    result = f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"
    return Report(op, entries, result)


def corrections(expected: Report, actual: Report) -> int:
    """One edit per wrong field, missing or surplus dated value, or duplicate."""
    left, right = dict(expected.entries), dict(actual.entries)
    return (
        (expected.operation != actual.operation)
        + (expected.value != actual.value)
        + sum(left.get(k) != right.get(k) for k in left.keys() | right.keys())
        + len(actual.entries)
        - len(right)
    )


@lru_cache(maxsize=1)
def _stations():
    data = files("skillfoundry").joinpath("data/weather.csv").read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
        raise ValueError("weather source digest mismatch")
    stations = {"Seattle": [], "New York": []}
    for row in csv.DictReader(io.StringIO(data.decode())):
        stations[row["location"]].append(row)
    for rows in stations.values():
        if len(rows) != 1461 or [r["date"] for r in rows] != sorted({r["date"] for r in rows}):
            raise ValueError("unexpected station dates")
    return stations


def _export(rows, mask: int, sep: str) -> str:
    text = io.StringIO()
    writer = csv.writer(text, delimiter=sep, lineterminator="\n")
    writer.writerow(["date", *(FIELDS.values() if mask & GLOSSARY else FIELDS)])
    for row in rows:
        xs = [row[field] for field in FIELDS]
        if sep == ";":
            xs = [x.replace(".", ",") for x in xs]
        writer.writerow([row["date"], *xs])
    return text.getvalue()


def _case(week: int, station: str, variant: int, seed: int) -> Case:
    rng = random.Random(9_000_001 * seed + week)
    source = _stations()[station][week * 8 : week * 8 + 8]
    field = rng.choice(tuple(FIELDS))
    i = rng.randrange(len(OPS))
    group = TERMS if variant & GUIDE else NAMES
    phrase = rng.choice(group[i])
    request = rng.choice(
        (
            "Report the {} for the requested dates.",
            "Compute the weekly {}.",
            "Please return the {} of the daily readings.",
            "Find the {} for this period.",
        )
    ).format(phrase)
    target = reference(tuple((r["date"], r[field]) for r in source[1:]), OPS[i])
    rows = source if variant & WINDOW else source[1:]
    sep = rng.choice((";", "\t")) if variant & DIALECT else ","
    if variant & MERGE:
        n = rng.randrange(2, 6)
        chunks = [rows[:n], rows[n - rng.randrange(2) :]]
    else:
        chunks = [rows]
        if rng.random() < 0.33:
            chunks.append(rows[-2:])  # redundant export
    job = Job(
        request,
        field,
        source[1]["date"],
        source[-1]["date"],
        tuple(_export(part, variant, sep) for part in chunks),
    )
    return Case(station.replace(" ", "-").lower() + "-" + job.end, job, target)


def cases(split: str, seed: int = 17) -> tuple[Case, ...]:
    start, stop = SPLITS[split]
    options = SEEN
    if split == "regression_gate":
        options = (0,)
    elif split == "transfer_gate":
        options = BITS
    elif split == "hard":
        options = HELD
    rng = random.Random(seed + start)
    variants = [options[i % len(options)] for i in range(stop - start)]
    rng.shuffle(variants)
    stations = ("Seattle", "New York") if split == "hard" else ("Seattle",)
    return tuple(
        _case(week, station, variant, seed)
        for week, variant in enumerate(variants, start)
        for station in stations
    )


def audit(case: Case, planner: Planner) -> Record:
    """Owner-only full factorial audit within the budgeted menu, after scoring."""
    outputs = {mask: execute(case.job, mask, planner) for mask in MENU}
    base = outputs[0]
    signs = tuple(diagnose(case.job, base, planner, b) for b in BITS)
    passed = tuple(m for m, out in outputs.items() if out == case.expected)
    return Record(case.uid, symptom(case.job, base), signs, passed)


def certify(job: Job, expected: Report, planner: Planner) -> dict:
    """Try all smaller changes and peers. Report joint-only wins and failures."""
    record = audit(Case("local", job, expected), planner)
    joint = [
        name(m)
        for m in record.passed
        if m.bit_count() == 2
        and 0 not in record.passed
        and all(b not in record.passed for b in BITS if b & m)
    ]
    return {
        "trials": {name(m): m in record.passed for m in MENU},
        "minimum": [name(m) for m in record.minima],
        "joint_only": joint,
    }
