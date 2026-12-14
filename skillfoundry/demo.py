"""A complete public replay with a separately authored, later target."""

from __future__ import annotations

from tempfile import TemporaryDirectory

from .core import canonical, digest, name, parse
from .library import Library
from .report import Job, Report, execute
from .suite import Case, cases, certificate, trial_reports
from .wire import loads


def unfamiliar() -> Case:
    job = Job(
        "Find the maximum for this period.",
        "temp_max",
        "2020-03-01",
        "2020-03-04",
        (
            "date,TMAX\n2020-03-01,12.0\n2020-03-02,16.0\n",
            "date,TMAX\n2020-03-02,16.0\n2020-03-03,20.5\n2020-03-04,15.0\n",
        ),
    )
    truth = Report(
        "max",
        (
            ("2020-03-01", "12.0"),
            ("2020-03-02", "16.0"),
            ("2020-03-03", "20.5"),
            ("2020-03-04", "15.0"),
        ),
        "20.50",
    )
    return Case("new-four-day-export", job, truth)


def replay(library: Library) -> dict:
    return _replay(library)[0]


def _replay(library):
    # A documented witness, not an estimate of effectiveness.
    first = next(c for c in cases("train", library.seed) if c.uid == "seattle-2012-04-05")
    before = execute(first.job, 0, library.planner)
    reports = trial_reports(first.job, library.planner)
    proof = certificate(reports, first.expected)
    if before == first.expected or not proof["minimum"]:
        raise ValueError("no failed-and-repaired witness for this configuration")
    progress = library.train()
    answer = library.run(first.job)
    target = unfamiliar()
    # Only the job goes to the selector. Grade its answer afterward.
    later = library.run(target.job)
    reports_new = trial_reports(target.job, library.planner)
    proof_new = certificate(reports_new, target.expected)
    good = (
        answer["change"] in proof["minimum"]
        and answer["after"] == first.expected.serialize()
        and later["after"] == target.expected.serialize()
        and later["change"] in proof_new["minimum"]
    )
    receipt = {
        "calibration": progress,
        "pass": good,
        "failure": {"case": first.uid, "request": first.job.request, "report": before.serialize()},
        "repair": {
            "change": answer["change"],
            "report": answer["after"],
            "probes": answer["probes"],
            **proof,
        },
        "unfamiliar": {
            "case": target.uid,
            "request": target.job.request,
            **later,
            "minimum": proof_new["minimum"],
            "pass": later["after"] == target.expected.serialize(),
        },
    }
    return receipt, (first, reports, proof), (target, reports_new, proof_new)


def _compare(expected, observed, field="replay"):
    """Locate the first mismatch without echoing any supplied job data."""
    if isinstance(expected, dict) and isinstance(observed, dict):
        for key, value in expected.items():
            if key not in observed:
                raise ValueError(f"missing {field}.{key}")
            _compare(value, observed[key], f"{field}.{key}")
        if len(expected) != len(observed):
            raise ValueError(f"unexpected field in {field}")
    elif isinstance(expected, list) and isinstance(observed, list):
        if len(expected) != len(observed):
            raise ValueError(f"wrong length at {field}")
        for i, (left, right) in enumerate(zip(expected, observed)):
            _compare(left, right, f"{field}[{i}]")
    elif type(expected) is not type(observed) or expected != observed:
        raise ValueError(f"compact replay differs at {field}")


def _contrast(case, reports, proof, chosen):
    mask = parse(chosen)
    target_dates = {date for date, _ in case.expected.entries}
    return {
        "case": case.uid,
        "operation": case.expected.operation,
        "expected_rows": len(case.expected.entries),
        "chosen": chosen,
        "trials_checked": len(reports),
        "successful": [key for key, passed in proof["trials"].items() if passed],
        "minimum": proof["minimum"],
        "joint_only": proof["joint_only"],
        "subsets": {
            name(action): {
                "rows": len(report.entries),
                "missing_dates": sorted(target_dates - {date for date, _ in report.entries}),
                "value": report.value,
                "pass": proof["trials"][name(action)],
            }
            for action, report in reports.items()
            if action & mask == action
        },
    }


def verify_replay(receipt: dict) -> dict:
    """Reproduce the two public compact cases in isolation, never running the supplied data."""
    if type(receipt) is not dict:
        raise ValueError("expected a compact replay JSON object")
    # Normalize tuples returned by the Python API to their JSON array representation.
    submitted = loads(canonical(receipt))
    with TemporaryDirectory() as directory, Library(directory) as library:
        fresh, first, later = _replay(library)
        _compare(loads(canonical(fresh)), submitted)
        if not fresh["pass"]:
            raise ValueError("the current selector no longer reproduces both minimum repairs")
        return {
            "verified": True,
            "scope": "public compact demonstration",
            "canonical_receipt_sha256": digest(fresh),
            "reconstruction": {
                **library.binding,
                "calibration_cases": fresh["calibration"]["completed"],
                "active_packages_sha256": digest(library.active()),
            },
            "cases": [
                _contrast(*first, fresh["repair"]["change"]),
                _contrast(*later, fresh["unfamiliar"]["change"]),
            ],
        }
