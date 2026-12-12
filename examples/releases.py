"""A second, synthetic task. Find the largest stable three-number release tag.

Run from the checkout with python3 -m examples.releases. Target answers
are explicit fixtures. Every intervention and probe is operator-owned.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from skillfoundry.core import digest

ACTIONS = ("strip-prefix", "numeric-order")
CHANGES = ((), ACTIONS[:1], ACTIONS[1:], ACTIONS)
PROBES = ("tagged", "ordering")
# Generated examples, no downloads. Repeats and build metadata are out of scope.
DATA = [
    ("train", ["1.2.3", "1.2.4"], "1.2.4"),
    ("train", ["v1.0.0", "v1.0.1"], "1.0.1"),
    ("train", ["2.9.0", "2.12.0"], "2.12.0"),
    ("train", ["v2.9.0", "v2.10.0"], "2.10.0"),
    ("transfer", ["v3.0.4", "v3.1.5", "v2.0.0"], "3.1.5"),
    ("transfer", ["3.0.12", "3.0.6"], "3.0.12"),
    ("transfer", ["v11.4.3", "v9.4.4"], "11.4.3"),
    ("regression", ["1.0.0", "2.0.0", "1.0.1"], "2.0.0"),
    ("regression", ["1.0.1", "1.1.0", "1.2.0"], "1.2.0"),
]


def run(tags, changes):
    values = [v.removeprefix("v") if "strip-prefix" in changes else v for v in tags]
    versions = [v for v in values if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v)]
    if not versions:
        return None
    if "numeric-order" in changes:
        return max(versions, key=lambda v: tuple(map(int, v.split("."))))
    return max(versions)


def probe(tags, probe_id):
    if probe_id == "tagged":
        return int(any(s.startswith("v") for s in tags))
    if probe_id == "ordering":
        return int(run(tags, ACTIONS) != run(tags, ACTIONS[:1]))
    raise ValueError("unknown diagnostic")


def checker_id():
    """Pin the reference implementation and both hosts that can grade a result."""
    files = ("releases.py", "collection.py", "transfer.py")
    implementation = {n: Path(__file__).with_name(n).read_text(encoding="utf-8") for n in files}
    return digest(["exact-tag/2", DATA, implementation])


def panel():
    rows = []
    for phase, tags, expected in DATA:
        reports = {"+".join(c) or "native": run(tags, c) for c in CHANGES}
        rows.append(
            {
                "input": digest(tags),
                "phase": phase,
                "signs": {key: probe(tags, key) for key in PROBES},
                "scores": {key: answer == expected for key, answer in reports.items()},
            }
        )
    # This executor is deterministic and has no language model. Pin the program
    # that determines the behavior instead of naming a mutable service alias.
    source = Path(__file__).read_text(encoding="utf-8")
    return {
        "scope": "three-part-tags",
        "model": digest(["native", source]),
        "checker": checker_id(),
        "actions": [
            {"id": key, "kind": kind, "sha256": digest([key, source]), "requires": []}
            for key, kind in zip(ACTIONS, ("skill", "tool"))
        ],
        "probes": list(PROBES),
        "cases": rows,
    }


if __name__ == "__main__":
    print(json.dumps(panel(), indent=2))
