"""Learn a portable policy from a host's own closed trials.

The operator supplies the actual implementations and scoring harness. This
module can only return identifiers for already reviewed changes, never call
an imported tool or read a path named in the input.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from .active import Observation, certify_policy, induce
from .core import PROBE_LIMIT, VERSION, canonical, digest, disjoint

PHASES = ("train", "transfer", "regression")
KINDS = frozenset({"skill", "tool", "memory", "context", "orchestration", "strategy"})


def _strict(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError("unexpected object fields")


def _slug(value):
    if type(value) is not str or not re.fullmatch("[a-z][a-z0-9-]{0,47}", value):
        raise ValueError("expected a short lowercase identifier")
    return value


def _hash(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("expected a SHA-256 digest")
    return value


def _list(value):
    if type(value) is not list:
        raise ValueError("expected an array")
    return value


def _closure(actions):
    by_id = {}
    for a in _list(actions):
        _strict(a, ("id", "kind", "sha256", "requires"))
        key = _slug(a["id"])
        _hash(a["sha256"])
        deps = [_slug(d) for d in _list(a["requires"])]
        if (
            key in by_id
            or key == "native"
            or a["kind"] not in KINDS
            or len(deps) != len(set(deps))
            or not set(deps) <= by_id.keys()
        ):
            raise ValueError("invalid action, duplicate, or unsatisfied dependency")
        by_id[key] = set(deps)
    if not 1 <= len(by_id) <= 12:
        raise ValueError("expected 1 to 12 reviewed actions")
    menu = [()] + [
        c
        for k in (1, 2)
        for c in itertools.combinations(by_id, k)
        if all(by_id[a].issubset(c) for a in c)
    ]
    if set.union(*(set(t) for t in menu)) != set(by_id):
        raise ValueError("dependency closure exceeds the two-edit limit")
    return menu


def _reachable(node):
    return {node.fallback}.union(*(_reachable(child) for _, child in node.children))


def catalog(data):
    """Check an operator's catalog without executing or importing any identifier."""
    _strict(data, ("scope", "model", "checker", "actions", "probes"))
    _slug(data["scope"])
    _hash(data["model"])
    _hash(data["checker"])
    menu = tuple(_closure(data["actions"]))
    labels = tuple("+".join(item) or "native" for item in menu)
    probes = tuple(_slug(p) for p in _list(data["probes"]))
    if not 1 <= len(probes) == len(set(probes)) <= 12:
        raise ValueError("duplicate or missing probes")
    return menu, labels, probes


class Panel:
    """A frozen action catalog, diagnostic tree and independently scored evidence."""

    def __init__(self, data: dict):
        # Copy before validating so a mutating external mapping cannot rewrite a decision.
        data = json.loads(canonical(data))
        if type(data) is not dict or "cases" not in data:
            raise ValueError("a complete scored panel is required")
        self.menu, labels, self.probes = catalog({k: v for k, v in data.items() if k != "cases"})
        rows = {key: [] for key in PHASES}
        prior = -1
        for row in _list(data["cases"]):
            _strict(row, ("input", "phase", "signs", "scores"))
            stage = PHASES.index(row["phase"])
            if stage < prior:
                raise ValueError("need ordered train, transfer and regression blocks")
            prior = stage
            _strict(row["signs"], self.probes)
            _strict(row["scores"], labels)
            rows[row["phase"]].append(
                Observation(
                    _hash(row["input"]),
                    tuple(row["signs"][p] for p in self.probes),
                    tuple(row["scores"][key] for key in labels),
                )
            )
        disjoint(*([r.uid for r in rows[k]] for k in PHASES))
        sizes = tuple(map(len, self.menu))
        self.policy = induce(rows["train"], depth=PROBE_LIMIT, sizes=sizes, minimize_edits=True)
        gate = certify_policy(
            self.policy, [r.uid for r in rows["train"]], rows["transfer"], rows["regression"]
        )
        # Require a separate minimum-size witness for every non-native route,
        # including internal fallbacks reached on unseen signs.
        witnessed = {}
        for row in rows["transfer"]:
            action, _ = self.policy.select(row.signs.__getitem__)
            if (
                action
                and row.wins[action]
                and all(not ok or sizes[i] >= sizes[action] for i, ok in enumerate(row.wins))
            ):
                witnessed.setdefault(labels[action], row.uid)
        needed = sorted(labels[m] for m in _reachable(self.policy) if m)
        gate["minimum_witnesses"] = witnessed
        gate["unsupported"] = sorted(set(needed) - set(witnessed))
        gate["passed"] = gate["passed"] and not gate["unsupported"]
        self._history = {r.uid: r for group in rows.values() for r in group}
        self._manifest = {
            "format": "skillfoundry-panel/1",
            "version": VERSION,
            "scope": data["scope"],
            "model": data["model"],
            "checker": data["checker"],
            "evidence": digest(data),
            "phase_sizes": {k: len(v) for k, v in rows.items()},
            "actions": data["actions"],
            "probes": self.probes,
            "menu": labels,
            "tree": asdict(self.policy),
            "checks": gate,
            "verify": ["skillfoundry", "panel", "verify"],
            "rollback": ["skillfoundry", "panel", "rollback"],
        }
        self.identity = digest(self._manifest)

    @property
    def prior_ids(self):
        return frozenset(self._history)

    @property
    def labels(self):
        return self._manifest["menu"]

    def manifest(self):
        return json.loads(canonical({**self._manifest, "sha256": self.identity}))

    def explain(self, case_sha256):
        """Describe a closed intervention grid. Never select an action for a new input."""
        row = self._history.get(_hash(case_sha256))
        if row is None:
            raise ValueError("no completed trial for this input")
        scores = dict(zip(self.labels, row.wins, strict=True))
        return {"input": case_sha256, "panel": self.identity, **self._audit(scores)}

    def _audit(self, scores):
        winners = [
            item for item, label in zip(self.menu, self.labels, strict=True) if scores[label]
        ]
        size = min(map(len, winners), default=None)
        minima = [item for item in winners if len(item) == size]
        pairs = [
            item
            for item in winners
            if len(item) == 2
            and not scores["native"]
            and not any(scores.get(k, False) for k in item)
        ]
        return {
            "trials": scores,
            "minimum_size": size,
            "minimum": [list(c) for c in minima],
            "joint_only": [list(c) for c in pairs if all(k in scores for k in c)],
            "dependency_constrained": [list(c) for c in pairs if any(k not in scores for k in c)],
        }


class PanelStore:
    """Single-policy project state. Deactivation lasts until a new store is chosen."""

    def __init__(self, directory: Path | str, panel: Panel):
        self.path = Path(directory) / "policy.json"
        self.panel = panel

    def _encoded(self, active):
        value = {"active": active, "package": self.panel.manifest()}
        return (canonical({**value, "checksum": digest(value)}) + "\n").encode()

    def read(self):
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("refusing symlinked policy")
        with self.path.open("rb") as stream:
            raw = stream.read(len(self._encoded(False)) + 1)
        for active in (True, False):
            if raw == self._encoded(active):
                return active
        raise ValueError("policy differs from this evidence or is corrupt")

    def activate(self):
        if not self.panel.manifest()["checks"]["passed"]:
            raise ValueError("failed gate; nothing activated")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.parent.is_symlink():
            raise ValueError("refusing symlinked state")
        try:
            with self.path.open("xb") as f:
                f.write(self._encoded(True))
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            pass
        if not self.read():
            raise ValueError("this policy was revoked")
        return self.panel.manifest()

    def rollback(self):
        if self.read():
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as f:
                f.write(self._encoded(False))
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, self.path)
        return {"active": self.read(), "policy": self.panel.identity}

    def next(self, case_sha256: str, observed: Sequence[tuple[str, int]] = ()):
        """Issue a new proposal only for a checked, active deployment."""
        try:
            active = self.read()
        except FileNotFoundError as error:
            raise ValueError("no activated policy") from error
        if not active:
            raise ValueError("policy revoked; use the unchanged agent")
        panel = self.panel
        if (
            asdict(panel.policy) != panel._manifest["tree"]
            or panel.probes != panel._manifest["probes"]
            or panel.menu != tuple(_closure(panel._manifest["actions"]))
        ):
            raise ValueError("runtime policy differs from checked manifest")
        if not panel._manifest["checks"]["passed"]:
            raise ValueError("policy quarantined; review the failed checks")
        if _hash(case_sha256) in panel._history:
            raise ValueError("a prior case cannot count as transfer")
        node = panel.policy
        context = {"input": case_sha256, "policy": panel.identity}
        for key, sign in observed:
            if (
                node.query is None
                or panel.probes[node.query] != key
                or type(sign) is not int
                or sign not in (-1, 0, 1)
            ):
                raise ValueError("unexpected observation")
            node = dict(node.children).get(sign, type(node)(node.fallback))
        if node.query is not None:
            return {**context, "probe": panel.probes[node.query]}
        return {**context, "changes": list(panel.menu[node.fallback])}


def command(args, data):
    panel = Panel(data)
    store = PanelStore(args.state, panel)
    action = args.operation
    if action == "explain":
        return panel.explain(args.input_digest)
    if action == "fit":
        return panel.manifest()
    if action == "activate":
        return store.activate()
    if action == "verify":
        return {
            "verified": panel.identity,
            "active": store.read(),
            "checks": panel.manifest()["checks"],
        }
    if action == "rollback":
        return store.rollback()
    if action == "next":
        observed = []
        for response in args.answer:
            key, sep, sign = response.partition("=")
            if not sep or sign not in ("-1", "0", "1"):
                raise ValueError("expected probe=-1, probe=0, or probe=1")
            observed.append((key, int(sign)))
        return store.next(args.input_digest, observed)
    raise ValueError("unknown operation")
