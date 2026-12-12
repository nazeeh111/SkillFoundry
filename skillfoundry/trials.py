"""Collect closed host trials with delayed feedback and resumable, digest-only state."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from pathlib import Path

from .core import canonical, digest, disjoint
from .panel import PHASES, Panel, _hash, catalog

_SCHEMA = "CREATE TABLE receipts (id TEXT PRIMARY KEY, value TEXT NOT NULL, sha TEXT NOT NULL)"


class _Paused(Exception):
    pass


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
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("expected a nonnegative callback limit")
    identity = digest(["closed-trials/1", spec, sequence])
    root = Path(directory)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "trials.sqlite3"
    if root.is_symlink() or path.is_symlink():
        raise ValueError("refusing symlinked journal")
    exists = path.exists()
    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.execute("PRAGMA trusted_schema=OFF")

        def read(key):
            row = db.execute("SELECT value,sha FROM receipts WHERE id=?", (key,)).fetchone()
            if row is None:
                return None
            raw, fingerprint = row
            if digest([identity, key, raw]) != fingerprint:
                raise ValueError("invalid trial receipt or mismatched experiment")
            return json.loads(raw)

        def store(key, value):
            raw = canonical(value)
            db.execute(
                "INSERT INTO receipts VALUES (?,?,?)",
                (key, raw, digest([identity, key, raw])),
            )
            return value

        with db:
            db.execute("BEGIN IMMEDIATE")
            tables = db.execute(
                "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL"
            ).fetchall()
            if not exists and not tables:
                db.execute(_SCHEMA)
                store("binding", identity)
            elif tables != [("table", "receipts", _SCHEMA)] or read("binding") != identity:
                raise ValueError("unknown or incompatible journal")
            sealed = read("seal")
            if (
                not sealed
                and db.execute("SELECT 1 FROM receipts WHERE id LIKE 'grade/%' LIMIT 1").fetchone()
            ):
                raise ValueError("graded data without a seal")

        def once(key, callback, args, check):
            nonlocal limit
            with db:
                db.execute("BEGIN IMMEDIATE")
                prior = read(key)
                if prior is not None:
                    return prior
                if sealed and not key.startswith("grade/"):
                    raise ValueError("incomplete sealed trial")
                if limit is not None:
                    if limit == 0:
                        raise _Paused
                    limit -= 1
                value = callback(*args)
                if not check(value):
                    raise ValueError("invalid callback result")
                return store(key, value)

        def sign(z):
            return type(z) is int and z in (-1, 0, 1)

        try:
            closed = []
            for phase, uid in sequence:
                artifacts = {
                    label: once(f"run/{uid}/{label}", execute, (uid, changes), _hash)
                    for changes, label in zip(menu, labels, strict=True)
                }
                signs = {p: once(f"probe/{uid}/{p}", observe, (uid, p), sign) for p in probes}
                closed.append((phase, uid, artifacts, signs))
            commitment = digest(closed)
            with db:
                db.execute("BEGIN IMMEDIATE")
                if read("seal") is None:
                    store("seal", commitment)
                if read("seal") != commitment:
                    raise ValueError("changed pre-score commitment")
            rows = []
            for phase, uid, artifacts, signs in closed:
                scores = {
                    label: once(f"grade/{uid}/{sha}", grade, (uid, sha), lambda v: type(v) is bool)
                    for label, sha in artifacts.items()
                }
                rows.append({"phase": phase, "input": uid, "signs": signs, "scores": scores})
        except _Paused:
            return None
        panel = {**spec, "cases": rows}
        Panel(panel)  # Validate even when the policy is quarantined.
        return panel
