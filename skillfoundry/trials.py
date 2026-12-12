"""Collect closed host trials with delayed feedback and resumable, digest-only state."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from .core import canonical, digest, disjoint
from .journal import Paused, boolean, journal, sign
from .panel import PHASES, Panel, _hash, catalog


def collect(
    directory: Path | str,
    specification: dict,
    cohort: Sequence[tuple[str, str]],
    *,
    execute: Callable[[str, tuple[str, ...]], str],
    observe: Callable[[str, str], int],
    grade: Callable[[str, str], bool],
    limit: int | None = None,
) -> dict | None:
    """Run an operator-owned experiment. Return a panel or None at the callback limit.

    Each cohort row is (phase, input digest). The operator resolves digests
    locally, runs the reviewed implementation and keeps any work products.
    An executor returns a SHA-256 artifact digest. A grader sees only the
    input and artifact digests, never the proposed action. Repeated artifacts
    for the same input share one grade. No callback runs from the catalog.
    Use one trusted host per directory and idempotent callbacks. A crash in
    a callback before its receipt commits can cause a retry.
    """
    spec = json.loads(canonical(specification))
    menu, labels, probes = catalog(spec)
    sequence = tuple((phase, _hash(key)) for phase, key in cohort)
    if tuple(dict.fromkeys(s for s, _ in sequence)) != PHASES or list(sequence) != sorted(
        sequence, key=lambda x: PHASES.index(x[0])
    ):
        raise ValueError("need ordered, nonempty train, transfer and regression blocks")
    disjoint([k for _, k in sequence])
    identity = digest(["closed-trials/1", spec, sequence])
    with journal(Path(directory) / "trials.sqlite3", identity, limit) as (once, commit):
        try:
            closed = []
            for phase, uid in sequence:
                artifacts = {
                    label: once(f"run/{uid}/{label}", execute, (uid, changes), _hash)
                    for changes, label in zip(menu, labels, strict=True)
                }
                signs = {p: once(f"probe/{uid}/{p}", observe, (uid, p), sign) for p in probes}
                closed.append((phase, uid, artifacts, signs))
            commit("seal", closed)
            rows = []
            for phase, uid, artifacts, signs in closed:
                scores = {
                    label: once(f"grade/{uid}/{sha}", grade, (uid, sha), boolean)
                    for label, sha in artifacts.items()
                }
                rows.append({"phase": phase, "input": uid, "signs": signs, "scores": scores})
        except Paused:
            return None
        panel = {**spec, "cases": rows}
        Panel(panel)  # Validate even when the policy is quarantined.
        return panel
