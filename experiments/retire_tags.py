"""Exercise a shortlisted removal on independent public catalogs in an isolated runtime."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from examples import releases, transfer
from skillfoundry import Panel, PanelStore, panel_retirement
from skillfoundry.core import canonical, digest

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "evidence/tags"
REDUCED = ROOT / "examples/reduced.py"


def saved(key):
    return json.loads((ARCHIVE / f"{key}.json").read_text())


def isolated(root, jobs):
    """Send only tag lists to a clean interpreter and copy only the reduced runtime."""
    clean = root / "isolated"
    clean.mkdir()
    stripped = clean / "parser.py"
    stripped.write_bytes(REDUCED.read_bytes())
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-B", stripped.name],
        input=canonical(jobs).encode(),
        stdout=subprocess.PIPE,
        check=True,
        cwd=clean,
        env={},
        timeout=120,
    )
    return json.loads(proc.stdout)


def smaller_panel(rows):
    source = REDUCED.read_text("utf-8")
    cases = []
    for (stage, tags, key), outputs in zip(releases.DATA, rows, strict=True):
        cases.append(
            {
                "phase": stage,
                "input": digest(tags),
                "signs": {"ordering": outputs["ordering"]},
                "scores": {k: outputs[k] == key for k in ("native", "numeric-order")},
            }
        )
    return {
        "scope": "three-part-tags",
        "model": digest(["reduced-parser", source]),
        "checker": digest([releases.checker_id(), Path(__file__).read_text("utf-8")]),
        "actions": [
            {
                "id": "numeric-order",
                "kind": "tool",
                "requires": [],
                "sha256": digest(["numeric-order", source]),
            }
        ],
        "probes": ["ordering"],
        "cases": cases,
    }


def select(store, tags, decisions):
    uid = digest(tags)
    trail = []
    message = store.next(uid)
    while "probe" in message:
        question = message["probe"]
        trail.append((question, decisions[question]))
        message = store.next(uid, trail)
    return {"workflow": "+".join(message["changes"]) or "native", "observed": trail}


def verify(root):
    before, after = saved("old"), saved("new")
    proposed = panel_retirement(before, after)
    if proposed != saved("upgrade") or proposed["retire_now"] != [["strip-prefix"]]:
        raise ValueError("changed upgrade or earlier recommendation")
    training = [tags for stage, tags, key in releases.DATA]
    jobs = transfer.inputs()
    outputs = isolated(root, training + list(jobs.values()))
    small = smaller_panel(outputs[: len(training)])
    stores = [
        PanelStore(root / name, Panel(raw))
        for name, raw in zip(
            ("initial", "replacement", "reduced"), (before, after, small), strict=True
        )
    ]
    for state in stores:
        state.activate()

    # Reconstruct all configurations on fresh inputs. Sign access below
    # is a lookup. None of these choices consults an answer or score.
    tasks = {}
    for (project, tags), reduced in zip(jobs.items(), outputs[len(training) :], strict=True):
        new_tags = [x.removeprefix("v") for x in tags]
        original = {k: releases.probe(tags, k) for k in releases.PROBES}
        route = [
            select(stores[0], tags, original),
            select(stores[1], tags, original),
            select(stores[2], tags, {"ordering": reduced["ordering"]}),
        ]
        grid = {}
        for action in releases.CHANGES:
            label = "+".join(action) or "native"
            remaining = "numeric-order" if "numeric-order" in action else "native"
            grid[label] = [
                releases.run(tags, action),
                releases.run(new_tags, action),
                reduced[remaining],
            ]
        tasks[project] = {"routes": route, "artifacts": grid}
    seal = digest(tasks)
    grades = {}
    for name, row in tasks.items():
        key = transfer.reference(jobs[name])
        outcomes = {
            label: [a == key for a in answers] for label, answers in row["artifacts"].items()
        }
        routed = [outcomes[p["workflow"]][i] for i, p in enumerate(row["routes"])]
        grades[name] = {
            "forced_successes": [sum(col) for col in zip(*outcomes.values())],
            "upgrade_losses": [k for k, (a, b, c) in outcomes.items() if a and not b],
            "removal_losses": [k for k, (a, b, c) in outcomes.items() if b and not c],
            "removing_both_losses": [
                k for k, (_, b, _) in outcomes.items() if b and not outcomes["native"][2]
            ],
            "rerouted_successes": routed,
            "selected": [p["workflow"] for p in row["routes"]],
        }
    if digest(tasks) != seal:
        raise ValueError("answers changed in grading")
    archived = {row["project"]: row for row in saved("transfer")["cases"]}
    for name, report in grades.items():
        if report["rerouted_successes"][0] != archived[name]["selected_passed"] or report[
            "selected"
        ][0] != ("+".join(archived[name]["changes"]) or "native"):
            raise ValueError("original deployment changed")
    routing_losses = [
        name
        for name, report in grades.items()
        if any(
            left and not right
            for left, right in zip(report["rerouted_successes"], report["rerouted_successes"][1:])
        )
    ]
    forced_losses = any(r["upgrade_losses"] or r["removal_losses"] for r in grades.values())
    return {
        "confirmed": not (forced_losses or routing_losses),
        "routing_losses": routing_losses,
        "versions": ["original", "replacement", "reduced"],
        "policy_ids": [s.panel.identity for s in stores],
        "reduced_catalog": small,
        "reduced_policy": stores[2].panel.manifest(),
        "snapshot_sha256": transfer.SNAPSHOT,
        "pregrade": seal,
        "independent_projects": len(jobs),
        "original_workflows": len(jobs) * len(releases.CHANGES),
        "distinct_reduced_workflows": len(jobs) * 2,
        "forced_successes": [
            sum(col) for col in zip(*(a["forced_successes"] for a in grades.values()))
        ],
        "rerouted_successes": [
            sum(col) for col in zip(*(a["rerouted_successes"] for a in grades.values()))
        ],
        **{
            k: sum(len(a[k]) for a in grades.values())
            for k in ("upgrade_losses", "removal_losses", "removing_both_losses")
        },
        "projects": grades,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("work/withdrawal.json"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as tmp:
        report = verify(Path(tmp))
    if args.check and report != saved("withdrawal"):
        raise ValueError("retirement verification drift")
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print({k: v for k, v in report.items() if k.endswith(("losses", "successes"))})


if __name__ == "__main__":
    main()
