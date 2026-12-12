"""Gated promotion, inspectable artifacts and reversible local state."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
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
    validate,
)
from .learn import Selector, Strategy, fit
from .report import Job, diagnose, execute, symptom
from .router import Compact, Planner
from .suite import SOURCE_SHA, audit, cases

_OMITTED = object()
SCHEMA = "CREATE TABLE state (k TEXT PRIMARY KEY, v TEXT NOT NULL, checksum TEXT NOT NULL)"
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
    transfer: Sequence[Record], controls: Sequence[Record], decisions: Mapping[str, int]
) -> dict:
    """Grade precommitted actions, never invoke a learner with the answer key."""
    disjoint([r.uid for r in transfer], [r.uid for r in controls])
    sealed = {r.uid: validate(decisions[r.uid]) for r in (*transfer, *controls)}
    if set(decisions) != set(sealed):
        raise ValueError("incomplete or extraneous gate decisions")
    groups = {}
    for key, rows in (("transfer", transfer), ("regression", controls)):
        trials = [
            {"case": r.uid, "native": 0 in r.passed, "patched": sealed[r.uid] in r.passed}
            for r in rows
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
    return {**groups, "accepted": ok, "decisions": digest(sealed)}


def train_library(records: dict[str, Sequence[Record]], binding: dict) -> dict:
    disjoint(*([r.uid for r in records[s]] for s in STAGES))
    selector, attempts = fit(records["train"], records["valid"])
    tests = records["transfer_gate"], records["regression_gate"]
    cases_to_check = (*tests[0], *tests[1])
    # Freeze the menu, strategy and every action before either gate. Any veto
    # blocks the dependent selector. A revised menu would require a new panel.
    proposals = {name(b): {r.uid: b for r in cases_to_check} for b in BITS}
    proposals["selector"] = {
        r.uid: decide(selector, r.signal, r.observe).mask for r in cases_to_check
    }
    gates = {key: check_gate(*tests, choices) for key, choices in proposals.items()}
    blocked = [name(b) for b in BITS if not gates[name(b)]["accepted"]]
    gates["selector"]["blocked_by"] = blocked
    if blocked:
        gates["selector"]["accepted"] = False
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
        exists = db.exists()
        self.conn = sqlite3.connect(db, timeout=20)
        try:
            self.conn.execute("PRAGMA trusted_schema=OFF")
            with self.conn:
                self.conn.execute("BEGIN IMMEDIATE")
                schema = self.conn.execute(
                    "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL"
                ).fetchall()
                if not exists and not schema:
                    self.conn.execute(SCHEMA)
                    self._put("binding", self.binding)
                    self._put("revocations", [])
                elif schema != [("table", "state", SCHEMA)]:
                    raise ValueError("unrecognized library; use a new state directory")
                self._validate_control()
                if self._get("result") is not None:
                    self.result()
        except BaseException:
            self.conn.close()
            raise

    def _validate_control(self):
        if self._get("binding") != self.binding or self.planner.model_id != self.binding["model"]:
            raise ValueError("model, seed or implementation mismatch; use a separate library")
        revoked = self._get("revocations")
        if (
            type(revoked) is not list
            or not all(isinstance(k, str) and k in CHANGE for k in revoked)
            or revoked != sorted(set(revoked))
        ):
            raise ValueError("missing or invalid revocation record; use a separate library")
        return frozenset(revoked)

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
        self._validate_control()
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
        revoked = self._validate_control()
        result = self._get("result")
        if not result:
            raise ValueError("no completed calibration; run train to resume")
        packages = result["packages"]
        if not revoked.issubset(packages):
            raise ValueError("unknown revoked package")
        for key, manifest in packages.items():
            unsigned = {k: v for k, v in manifest.items() if k != "sha256"}
            if (
                key not in CHANGE
                or manifest.get("name") != key
                or digest(unsigned) != manifest.get("sha256")
                or any(manifest["provenance"].get(k) != v for k, v in self.binding.items())
                or manifest["checks"].get("accepted") is not True
            ):
                raise ValueError("invalid package, binding or digest")
            required = set(manifest["dependencies"])
            if not required.issubset(packages) or (key not in revoked and required & revoked):
                raise ValueError("invalid dependency state")
        return result

    def verify(self, exported=_OMITTED):
        """Recompute the original catalog and compare only the currently active export."""
        if exported is not _OMITTED and type(exported) is not dict:
            raise ValueError("a package export must be a JSON object")
        current = self.result()
        rows = self._records(fresh=True)
        expected = train_library(rows, self.binding)
        if canonical(expected) != canonical(current):
            raise ValueError("library failed full replay")
        for stage in STAGES:
            for record in rows[stage]:
                stored = self._get(f"case/{stage}/{record.uid}")
                if canonical(stored) != canonical(record.serialize()):
                    raise ValueError("stored experience differs from replay")
        active = self.active()
        if exported is not _OMITTED and canonical(exported) != canonical(active):
            raise ValueError("export differs from verified active packages")
        return {
            "verified": sorted(active),
            "disabled": sorted(set(current["packages"]) - set(active)),
            "sha256": digest(active),
        }

    def active(self) -> dict:
        packages = self.result()["packages"]
        revoked = self._validate_control()
        return {k: v for k, v in packages.items() if k not in revoked}

    def rollback(self, key: str):
        """Disable a component and every consumer atomically."""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            packages = self.result()["packages"]
            if key not in packages:
                raise ValueError("no such package")
            prior = self._validate_control()
            revoked = {key}
            while True:
                before = set(revoked)
                for k, manifest in packages.items():
                    if revoked.intersection(manifest["dependencies"]):
                        revoked.add(k)
                if before == revoked:
                    break
            value = sorted(revoked | prior)
            self.conn.execute(
                "UPDATE state SET v=?,checksum=? WHERE k='revocations'",
                (canonical(value), digest(["revocations", value])),
            )
            if self._validate_control() != set(value):
                raise ValueError("could not confirm rollback")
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
