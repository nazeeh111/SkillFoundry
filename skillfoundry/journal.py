"""Durable, digest-bound receipts for single-owner, callback-based experiments."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .core import canonical, digest

_SCHEMA = "CREATE TABLE receipts (id TEXT PRIMARY KEY, value TEXT NOT NULL, sha TEXT NOT NULL)"


class Paused(Exception):
    """A caller's allowance for new callbacks has been spent."""


def sign(value):
    return type(value) is int and value in (-1, 0, 1)


def boolean(value):
    return type(value) is bool


@contextmanager
def journal(path: Path, identity: str, limit: int | None, *, staged=False):
    """Yield a memoized callback runner and an immutable phase-commit function.

    Calibration has one barrier before grading. Transfer also commits all
    selected answers before opening any optional counterfactual trials.
    """
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("expected a nonnegative callback limit")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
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
            value = json.loads(raw)
            if value is None:
                raise ValueError("empty trial receipt")
            return value

        def store(key, value):
            raw = canonical(value)
            db.execute(
                "INSERT INTO receipts VALUES (?,?,?)",
                (key, raw, digest([identity, key, raw])),
            )
            return value

        def has_prefix(prefix):
            return (
                db.execute(
                    "SELECT 1 FROM receipts WHERE id LIKE ? LIMIT 1", (prefix + "/%",)
                ).fetchone()
                is not None
            )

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
            if read("seal") is None and has_prefix("grade"):
                raise ValueError("graded data without a seal")
            if (
                staged
                and read("decisions") is None
                and (read("seal") is not None or has_prefix("audit"))
            ):
                raise ValueError("audited data without a decision commitment")

        def once(key, callback, args, check):
            nonlocal limit
            with db:
                db.execute("BEGIN IMMEDIATE")
                if key.startswith("grade/") and read("seal") is None:
                    raise ValueError("cannot grade without a seal")
                if key.startswith("audit/") and read("decisions") is None:
                    raise ValueError("cannot audit before decisions")
                prior = read(key)
                if prior is not None:
                    if not check(prior):
                        raise ValueError("invalid callback receipt")
                    return prior
                if not key.startswith("grade/") and (
                    read("seal") is not None
                    or (staged and not key.startswith("audit/") and read("decisions") is not None)
                ):
                    raise ValueError("incomplete sealed trial")
                if limit is not None:
                    if limit == 0:
                        raise Paused
                    limit -= 1
                value = callback(*args)
                if not check(value):
                    raise ValueError("invalid callback result")
                return store(key, value)

        def commit(key, data):
            commitment = digest(data)
            with db:
                db.execute("BEGIN IMMEDIATE")
                if read(key) is None:
                    store(key, commitment)
                if read(key) != commitment:
                    raise ValueError("changed pre-score commitment")
            return commitment

        yield once, commit
