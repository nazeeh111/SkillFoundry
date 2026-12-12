"""Two-prompt handoff. No executor ever receives a grader, page or capability."""

from __future__ import annotations

from dataclasses import asdict

from .core import MENU, digest, name
from .report import Job, Report
from .router import OPS, SYSTEM, FrozenTable, instruct
from .suite import certificate, trial_reports


def request(job: Job) -> dict:
    prompts = list(dict.fromkeys((job.request, instruct(job.request, True))))
    return {
        "binding": digest([SYSTEM, prompts, asdict(job)]),
        "instruction": SYSTEM,
        "prompts": prompts,
    }


def accept(job: Job, message: dict) -> FrozenTable:
    spec = request(job)
    if (
        type(message) is not dict
        or set(message) != {"binding", "choices"}
        or message["binding"] != spec["binding"]
    ):
        raise ValueError("unexpected or stale executor reply")
    choices = message["choices"]
    if (
        type(choices) is not list
        or len(choices) != len(spec["prompts"])
        or any(type(c) is not str or len(c) != 1 or c not in "ABCDEF" for c in choices)
    ):
        raise ValueError("expected one A-F choice per prompt")
    plans = {q: OPS[ord(a) - 65] for q, a in zip(spec["prompts"], choices)}
    return FrozenTable(plans, "one-job")


def collect(job: Job, executor):
    """Ask each distinct planner question once. Never fall back to a cloud provider."""
    spec = request(job)
    replies = [executor.chat(SYSTEM, q, max_tokens=4) for q in spec["prompts"]]
    message = {"binding": spec["binding"], "choices": [r["text"].strip() for r in replies]}
    usage = {k: sum(r[k] for r in replies) for k in ("input_tokens", "output_tokens")}
    return accept(job, message), {"calls": len(replies), **usage}


def local_trial(job: Job, planner, expected: Report | None = None):
    """Evaluate bounded changes locally. This API cannot publish to a library."""
    return assess(trial_reports(job, planner), expected)


def assess(reports: dict[int, Report], expected: Report | None):
    result = {"scope": "task-local", "reports": {name(m): asdict(reports[m]) for m in MENU}}
    if expected is not None:
        result["certificate"] = certificate(reports, expected)
    return result


def load_key(data):
    if type(data) is not dict or set(data) != {"entries", "operation", "value"}:
        raise ValueError("unexpected answer key")
    if data["operation"] not in OPS or not isinstance(data["value"], str):
        raise ValueError("invalid target operation or value")
    entries = data["entries"]
    if (
        type(entries) is not list
        or not entries
        or any(
            type(x) is not list or len(x) != 2 or not all(isinstance(v, str) for v in x)
            for x in entries
        )
    ):
        raise ValueError("invalid expected entries")
    return Report(data["operation"], tuple(map(tuple, entries)), data["value"])
