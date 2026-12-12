"""Independent reference answers for dated observations.

Run `python3 assess.py jobs.jsonl > answers.json` for a JSON object keyed by id.
Each input line holds an id and a job. Call reference() on the inner job.
Only the request determines the operation. The vocabulary and source formats
here describe the supplied requests, with ambiguous or unknown matches rejected.
"""

import argparse
import csv
import io
import json
import re
import statistics
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

# "Roll up" is underspecified in isolation. Use the additive interpretation,
# as for combined or cumulative readings. "Spread" denotes the full range
# among the six available statistics.
_CUES = {
    "sum": (
        "sum",
        "summation",
        "total",
        "cumulative reading",
        "roll up",
        "combined reading",
        "altogether",
        "add up",
        "accumulated amount",
    ),
    "mean": ("mean", "average", "equal daily share", "evenly shared level"),
    "min": (
        "minimum",
        "lowest",
        "smallest",
        "bottom observation",
        "lower envelope",
        "floor",
        "least",
    ),
    "max": ("maximum", "highest", "top observation", "ceiling", "wettest", "top a ranking"),
    "range": (
        "range",
        "distance between extremes",
        "full swing",
        "spread",
        "peak to trough gap",
        "degrees apart",
        "subtract the coldest low from the mildest low",
    ),
    "median": ("median", "central rank", "middle value", "middle after sorting"),
}

_HEADINGS = {
    # The rain-only request explicitly asks for millimetres.
    "precipitation": {"precipitation", "prcp", "rain_mm"},
    "wind": {"wind", "awnd"},
    "temp_min": {"temp_min", "tmin"},
    "temp_max": {"temp_max", "tmax"},
}


def _operation(request):
    words = " " + " ".join(re.findall(r"[a-z]+", request.casefold())) + " "
    matches = [
        name for name, cues in _CUES.items() if any(f" {phrase} " in words for phrase in cues)
    ]
    if len(matches) != 1:
        raise ValueError(f"Cannot choose a unique statistic for {request!r}")
    return matches[0]


def _page_rows(page, quantity):
    # Inspect the header separately on every page, avoiding decimal commas.
    header = page.split("\n", 1)[0]
    delimiters = [d for d in ",;\t|" if d in header]
    if len(delimiters) != 1:
        raise ValueError(f"Unclear delimiter for {header!r}")
    reader = csv.reader(io.StringIO(page, newline=""), delimiter=delimiters[0], strict=True)
    columns = [name.strip().casefold() for name in next(reader)]
    readings = [i for i, name in enumerate(columns) if name in _HEADINGS[quantity]]
    if columns.count("date") != 1 or len(readings) != 1:
        raise ValueError(f"Cannot identify date and {quantity} in {header!r}")
    day = columns.index("date")
    for row in reader:
        if len(row) != len(columns):
            raise ValueError(f"Unexpected column count at line {reader.line_num}")
        yield date.fromisoformat(row[day].strip()), row[readings[0]].strip()


def _statistic(operation, values):
    functions = {
        "sum": sum,
        "mean": statistics.mean,
        "min": min,
        "max": max,
        "range": lambda xs: max(xs) - min(xs),
        "median": statistics.median,
    }
    # Exact rational arithmetic through rounding to the nearest even cent.
    cents = round(functions[operation](values) * 100)
    units, hundredths = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{units}.{hundredths:02d}"


def reference(job):
    """Return the requested statistic and ordered, normalized observations."""
    operation = _operation(job["request"])
    start = date.fromisoformat(job["start"])
    end = date.fromisoformat(job["end"])
    if end < start:
        raise ValueError("End precedes start")
    latest = {}
    for page in job["pages"]:
        for day, reading in _page_rows(page, job["quantity"]):
            if start <= day <= end:
                latest[day] = reading.replace(",", ".")

    entries = []
    values = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        reading = latest.get(day, "")
        if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", reading):
            raise ValueError(f"Missing or invalid observation on {day}")
        entries.append([day.isoformat(), reading])
        values.append(Fraction(reading))
    return {"operation": operation, "entries": entries, "value": _statistic(operation, values)}


def effort(reference, output):
    """Count hypothetical edits to the three requested fields, ignoring metadata.

    One action changes the operation or final string, or inserts, removes or
    replaces one dated pair. Sequence edit distance handles shifts and duplicates.
    Missing or malformed reports supply no fields. A non-list supplies no rows.
    Rebuild flags reports with no reusable field or pair, without adding a cost.
    These counts measure visible differences only. No timing data is implied.
    """
    report = output if isinstance(output, dict) else {}
    operation_edits = int(report.get("operation") != reference["operation"])
    value_edits = int(report.get("value") != reference["value"])
    wanted = reference["entries"]
    given = report.get("entries")
    if not isinstance(given, list):
        given = []

    # Minimum edits from each successive prefix of given to every prefix of wanted.
    previous = list(range(len(wanted) + 1))
    reusable_pair = False
    for i, row in enumerate(given, start=1):
        current = [i]
        for j, expected in enumerate(wanted, start=1):
            equal = row == expected
            reusable_pair |= equal
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + int(not equal))
            )
        previous = current
    entry_edits = previous[-1]
    return {
        "operation_edits": operation_edits,
        "entry_edits": entry_edits,
        "value_edits": value_edits,
        "actions": operation_edits + entry_edits + value_edits,
        "rebuild": int(operation_edits and value_edits and not reusable_pair),
    }


def answers(lines):
    """Read JSON lines and produce one reference per unique request id."""
    result = {}
    for line in lines:
        record = json.loads(line)
        key = record["id"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError(f"Invalid or repeated id {key!r}")
        result[key] = reference(record["job"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    with parser.parse_args().jobs.open(encoding="utf-8") as jobs:
        print(json.dumps(answers(jobs), indent=2))
