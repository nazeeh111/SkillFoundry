"""Gated promotion, inspectable artifacts and reversible local state."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path

from .core import (
    BITS,
    MENU,
    PROTOCOL,
    VERSION,
    Record,
    canonical,
    decide,
    digest,
    disjoint,
    name,
    parse,
)
from .learn import Selector, Strategy, fit
from .report import Job, diagnose, execute, symptom
from .router import Compact, Planner
from .suite import SOURCE_SHA, audit, cases

STAGES = ("train", "valid", "transfer_gate", "regression_gate")
CHANGE = {
    "guide": ("skill", "Rewrite idioms for the statistic planner using the weekly report guide."),
    "dialect": ("tool", "Detect semicolon or tab separators and normalize decimal commas."),
    "glossary": ("memory", "Consult the station code dictionary for absent column names."),
    "window": ("context", "Limit dated rows to the inclusive requested interval."),
    "merge": ("orchestration", "Read every export in order and keep the last value per date."),
    "selector": ("strategy", "Select queries and changes with the validated diagnostic policy."),
}


def fingerprint() -> str:
    """Pin execution, evaluation and learning, including the outer gate itself."""
    modules = ("core", "learn", "report", "router", "suite", "library")
    return digest({k: Path(__file__).with_name(k + ".py").read_text("utf-8") for k in modules})


def check_gate(
    transfer: Sequence[Record], controls: Sequence[Record], choose: Callable[[Record], int]
) -> dict:
    """Require independent benefit and non-vacuous regression protection."""
    disjoint([r.uid for r in transfer], [r.uid for r in controls])
    groups = {}
    for key, rows in (("transfer", transfer), ("regression", controls)):
        trials = [
            {"case": r.uid, "native": 0 in r.passed, "patched": choose(r) in r.passed} for r in rows
        ]
        groups[key] = {
            "total": len(rows),
            "baseline": sum(t["native"] for t in trials),
            "passed": sum(t["patched"] for t in trials),
            "wins": [t["case"] for t in trials if t["patched"] and not t["native"]],
            "losses": [t["case"] for t in trials if not t["patched"] and t["native"]],
            "digest": digest(trials),
        }
    ok = bool(
        groups["transfer"]["wins"]
        and groups["regression"]["baseline"]
        and not any(g["losses"] for g in groups.values())
    )
    return {**groups, "accepted": ok}


def eligible(records: dict[str, Sequence[Record]]):
    """Test each component. New compositions remain local to one job."""
    disjoint(*([r.uid for r in records[s]] for s in STAGES))
    gates = {
        name(b): check_gate(records["transfer_gate"], records["regression_gate"], lambda _, m=b: m)
        for b in BITS
    }
    enabled = sum(b for b in BITS if gates[name(b)]["accepted"])
    return gates, tuple(m for m in MENU if m & enabled == m)


def train_library(records: dict[str, Sequence[Record]], binding: dict) -> dict:
    selector, attempts = fit(records["train"], records["valid"])
    gates, menu = eligible(records)
    # Veto unapproved components without tuning the strategy on gate outcomes.
    selector = Selector(records["train"], selector.strategy, menu)
    gates["selector"] = check_gate(
        records["transfer_gate"],
        records["regression_gate"],
        lambda r: decide(selector, r.signal, r.observe, allowed=menu).mask,
    )
    provenance = {
        **binding,
        "experience": digest([r.serialize() for s in ("train", "valid") for r in records[s]]),
        "gate_inputs": digest([r.serialize() for s in STAGES[2:] for r in records[s]]),
    }
    packages = {}
    for key, gate in gates.items():
        if not gate["accepted"]:
            continue
        kind, change = CHANGE[key]
        manifest = {
            "name": key,
            "kind": kind,
            "version": VERSION,
            "description": change,
            "scope": PROTOCOL,
            "applies_to": "Daily decimal CSV exports, ISO dates, reviewed station fields",
            "provenance": provenance,
            "dependencies": list(packages) if key == "selector" else [],
            "checks": {"command": "skillfoundry verify", **gate},
            "rollback": ["skillfoundry", "rollback", key],
            "payload": selector.describe() if key == "selector" else {"action": key},
        }
        packages[key] = {**manifest, "sha256": digest(manifest)}
    return {"packages": packages, "strategy_trials": attempts, "gates": gates}


class Library:
    """A project-local store for one model and protocol. Use as a context manager.

    Only the pinned public calibration suite can populate this reusable state.
    User jobs and their answers are never inserted in the library database.
    """

    def __init__(
        self,
        directory: str | Path = ".skillfoundry",
        *,
        planner: Planner | None = None,
        seed: int = 17,
    ):
        path = Path(directory)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = path / "library.sqlite3"
        if path.is_symlink() or db.is_symlink():
            raise ValueError("refusing a symlinked library")
        self.planner = planner or Compact()
        self.seed = seed
        self.binding = {
            "protocol": PROTOCOL,
            "implementation": fingerprint(),
            "source": SOURCE_SHA,
            "model": self.planner.model_id,
            "seed": seed,
        }
        self.conn = sqlite3.connect(db, timeout=20)
        try:
            self.conn.execute("PRAGMA trusted_schema=OFF")
            with self.conn:
                self.conn.execute(
                    "CREATE TABLE IF NOT EXISTS state "
                    "(k TEXT PRIMARY KEY, v TEXT NOT NULL, checksum TEXT NOT NULL)"
                )
                self._put("binding", self.binding)
        except BaseException:
            self.conn.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.conn.close()

    def _get(self, key):
        row = self.conn.execute("SELECT v,checksum FROM state WHERE k=?", (key,)).fetchone()
        if row is None:
            return None
        value = json.loads(row[0])
        if digest([key, value]) != row[1]:
            raise ValueError(f"checkpoint integrity failure at {key}")
        return value

    def _put(self, key, obj):
        self.conn.execute(
            "INSERT OR IGNORE INTO state VALUES (?,?,?)", (key, canonical(obj), digest([key, obj]))
        )
        if canonical(self._get(key)) != canonical(obj):
            raise ValueError(f"{key} differs from this run; use a separate library")

    def progress(self):
        return {
            "completed": self.conn.execute(
                "SELECT COUNT(*) FROM state WHERE k LIKE 'case/%'"
            ).fetchone()[0],
            "total": sum(len(cases(s, self.seed)) for s in STAGES),
            "frozen": self._get("result") is not None,
        }

    def _records(self, *, fresh=False, limit=None):
        records = {s: [] for s in STAGES}
        for stage in STAGES:
            for case in cases(stage, self.seed):
                key = f"case/{stage}/{case.uid}"
                data = None if fresh else self._get(key)
                if data is None:
                    if limit is not None:
                        if limit <= 0:
                            return None
                        limit -= 1
                    record = audit(case, self.planner)
                    if not fresh:
                        with self.conn:
                            self._put(key, record.serialize())
                else:
                    record = Record.load(data)
                if record.uid != case.uid:
                    raise ValueError("case manifest mismatch")
                records[stage].append(record)
        return records

    def train(self, limit: int | None = None):
        """Resume at the first incomplete trial. Publication is all-or-nothing."""
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("limit must be a nonnegative integer")
        if self._get("result") is None:
            records = self._records(limit=limit)
            if records is not None:
                result = train_library(records, self.binding)
                with self.conn:
                    self._put("result", result)
        return self.progress()

    def result(self):
        result = self._get("result")
        if not result:
            raise ValueError("no completed calibration; run train to resume")
        for key, manifest in result["packages"].items():
            unsigned = {k: v for k, v in manifest.items() if k != "sha256"}
            if (
                key not in CHANGE
                or manifest.get("name") != key
                or digest(unsigned) != manifest.get("sha256")
            ):
                raise ValueError("invalid package or digest")
        return result

    def verify(self, exported: dict | None = None):
        """Recompute from the source. Never execute imported data."""
        rows = self._records(fresh=True)
        expected = train_library(rows, self.binding)
        if canonical(expected) != canonical(self.result()):
            raise ValueError("library failed full replay")
        for stage in STAGES:
            for record in rows[stage]:
                stored = self._get(f"case/{stage}/{record.uid}")
                if canonical(stored) != canonical(record.serialize()):
                    raise ValueError("stored experience differs from replay")
        if exported is not None and canonical(exported) != canonical(expected["packages"]):
            raise ValueError("export differs from recomputed packages")
        return {"verified": list(expected["packages"]), "sha256": digest(expected["packages"])}

    def active(self) -> dict:
        return {
            k: v for k, v in self.result()["packages"].items() if self._get("revoked/" + k) is None
        }

    def rollback(self, key: str):
        """Disable a component and its consumers in a single transaction."""
        if key not in self.result()["packages"]:
            raise ValueError("no such package")
        revoked = {key}
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            while True:
                before = set(revoked)
                for k, manifest in self.active().items():
                    if revoked.intersection(manifest["dependencies"]):
                        revoked.add(k)
                if before == revoked:
                    break
            for k in sorted(revoked):
                self._put("revoked/" + k, True)
        return sorted(revoked)

    def selector(self):
        """Reconstitute the learned policy from public, checksummed experience."""
        packages = self.active()
        if "selector" not in packages:
            raise ValueError("no active selector")
        dependencies = set(packages["selector"]["dependencies"])
        if not dependencies.issubset(packages):
            raise ValueError("disabled dependency")
        enabled = sum(parse(a) for a in dependencies)
        allowed = tuple(m for m in MENU if m & enabled == m)
        payload = packages["selector"]["payload"]
        records = self._records(limit=0)
        if not records:
            raise ValueError("incomplete experience")
        model = Selector(records["train"], Strategy(**payload["strategy"]), allowed)
        if canonical(model.describe()) != canonical(payload):
            raise ValueError("reconstructed policy differs from package")
        return model

    def run(self, job: Job):
        """Apply a frozen policy. No target is accepted and no task content is stored."""
        base = execute(job, 0, self.planner)
        policy = self.selector()
        signal = symptom(job, base)
        choice = decide(
            policy,
            signal,
            lambda bit: diagnose(job, base, self.planner, bit),
            allowed=policy.allowed,
        )
        report = execute(job, choice.mask, self.planner) if choice.mask else base
        return {
            "symptom": signal.symptom,
            "change": name(choice.mask),
            "probes": [[name(b), z] for b, z in choice.probes],
            "before": asdict(base),
            "after": asdict(report),
        }
