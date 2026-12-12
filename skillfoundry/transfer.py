"""Evaluate a previously admitted host policy on a fresh block with delayed feedback."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from .core import canonical, digest, disjoint
from .journal import Paused, boolean, journal, sign
from .panel import PanelStore, _hash, catalog

Executor = Callable[[str, tuple[str, ...]], str]


def evaluate(
    directory: Path | str,
    store: PanelStore,
    specification: dict,
    inputs: Sequence[str],
    *,
    execute: Executor,
    observe: Callable[[str, str], int],
    grade: Callable[[str, str], bool],
    audit: Executor | None = None,
    limit: int | None = None,
) -> dict | None:
    """Run an ordered block without learning. Return None at the new-callback limit.

    The reviewed host supplies the same catalog and digest-only callbacks
    as collect(). Only the unchanged and selected configurations execute
    before the first commitment. Supplying audit explicitly permits every
    remaining reviewed configuration in a separate local evaluation.
    The grader sees only an input digest and an artifact digest, after the
    entire block is fixed. The operator owns all callback code and must make
    it safe to repeat an interrupted call. Use one owner per directory.
    """
    spec = json.loads(canonical(specification))
    menu, labels, _ = catalog(spec)
    panel = store.panel
    package = panel.manifest()
    if spec != {k: package[k] for k in spec}:
        raise ValueError("host catalog differs from checked policy")
    cohort = tuple(_hash(key) for key in inputs)
    if not cohort:
        raise ValueError("empty evaluation block")
    disjoint(list(panel.prior_ids), cohort)
    store.next(cohort[0])
    identity = digest(["transfer/1", panel.identity, spec, cohort, audit is not None])

    def active():
        if (
            store.panel is not panel
            or store.panel.identity != package["sha256"]
            or panel.menu != menu
            or panel.labels != labels
            or not store.read()
        ):
            raise ValueError("policy changed or revoked during evaluation")

    def checked_call(callback):
        def invoke(*args):
            active()
            return callback(*args)

        return invoke

    directory = Path(directory)
    with journal(directory / "transfer.sqlite3", identity, limit, staged=True) as (once, commit):
        try:
            choices = []
            for uid in cohort:
                observed = []
                proposal = store.next(uid)
                original = once(f"run/{uid}/native", checked_call(execute), (uid, ()), _hash)
                while "probe" in proposal:
                    q = proposal["probe"]
                    answer = once(f"probe/{uid}/{q}", checked_call(observe), (uid, q), sign)
                    observed.append([q, answer])
                    proposal = store.next(uid, observed)
                changes = tuple(proposal["changes"])
                key = "+".join(changes) or "native"
                artifact = once(f"run/{uid}/{key}", checked_call(execute), (uid, changes), _hash)
                choices.append(
                    {
                        "input": uid,
                        "before": original,
                        "probes": observed,
                        "changes": list(changes),
                        "after": artifact,
                    }
                )
            active()
            decision_seal = commit("decisions", [panel.identity, choices])

            # The owner may open the rest of the grid only after all choices
            # are fixed. Never rerun an already observed configuration.
            recorded = []
            for row in choices:
                uid = row["input"]
                selected = "+".join(row["changes"]) or "native"
                outputs = {"native": row["before"], selected: row["after"]}
                if audit is not None:
                    for key, changes in zip(labels, menu, strict=True):
                        if key not in outputs:
                            outputs[key] = once(
                                f"audit/{uid}/{key}", checked_call(audit), (uid, changes), _hash
                            )
                recorded.append(outputs)
            active()
            seal = commit("seal", [decision_seal, recorded])

            # Score duplicate artifacts just once per input, in digest order.
            judgments = []
            for row, outputs in zip(choices, recorded, strict=True):
                uid = row["input"]
                results = {
                    value: once(f"grade/{uid}/{value}", checked_call(grade), (uid, value), boolean)
                    for value in sorted(set(outputs.values()))
                }
                judgments.append(results)
            active()
        except Paused:
            return None

    cases = []
    for row, outputs, grades in zip(choices, recorded, judgments, strict=True):
        proof = None
        if audit is not None:
            proof = panel._audit({key: grades[outputs[key]] for key in labels})
        cases.append(
            {
                **row,
                "native_passed": grades[row["before"]],
                "selected_passed": grades[row["after"]],
                "audit": proof,
            }
        )

    failed = [r for r in cases if not r["native_passed"]]
    changed = sum(bool(r["changes"]) for r in cases)
    return {
        "format": "skillfoundry-transfer/1",
        "policy": panel.identity,
        "decisions": decision_seal,
        "seal": seal,
        "summary": {
            "jobs": len(cases),
            "native": len(cases) - len(failed),
            "selected": sum(r["selected_passed"] for r in cases),
            "rescued": sum(r["selected_passed"] for r in failed),
            "regressions": sum(r["native_passed"] and not r["selected_passed"] for r in cases),
            "minimum_repairs": (
                sum(r["changes"] in r["audit"]["minimum"] for r in failed)
                if audit is not None
                else None
            ),
            "joint_only_repairs": (
                sum(r["changes"] in r["audit"]["joint_only"] for r in failed)
                if audit is not None
                else None
            ),
        },
        "usage": {
            "originals": len(cases),
            "changed_runs": changed,
            "probes": sum(len(r["probes"]) for r in cases),
            "additional_trials": sum(map(len, recorded)) - len(cases) - changed,
            "distinct_grades": sum(map(len, judgments)),
        },
        "cases": cases,
    }
