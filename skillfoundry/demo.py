"""A complete public replay with a separately authored, later target."""

from __future__ import annotations

from .library import Library
from .report import Job, Report, execute
from .suite import Case, cases, certify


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
    # A documented witness, not an estimate of effectiveness.
    first = next(c for c in cases("train", library.seed) if c.uid == "seattle-2012-04-05")
    before = execute(first.job, 0, library.planner)
    proof = certify(first.job, first.expected, library.planner)
    if before == first.expected or not proof["minimum"]:
        raise ValueError("no failed-and-repaired witness for this configuration")
    progress = library.train()
    answer = library.run(first.job)
    target = unfamiliar()
    # The transfer answer is committed before opening the independent key.
    later = library.run(target.job)
    proof_new = certify(target.job, target.expected, library.planner)
    good = (
        answer["change"] in proof["minimum"]
        and answer["after"] == first.expected.serialize()
        and later["after"] == target.expected.serialize()
        and later["change"] in proof_new["minimum"]
    )
    return {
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
