"""Test every observed workflow and both policy paths across a real executor change."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from skillfoundry.core import digest

from .archived import (
    MODELS,
    PIN,
    PROJECTS,
    ROOT,
    fit_select,
    load_pair,
    read_inputs,
    run_folder,
    sha,
    times,
    train,
)

EVIDENCE = ROOT / "evidence/upstream/gepa"


def contrast(left, right):
    if not left or left.keys() != right.keys():
        raise ValueError("unpaired workflows")
    lost = sorted(k for k in left if left[k] and not right[k])
    return {
        "n": len(left),
        "before": sum(left.values()),
        "after": sum(right.values()),
        "gains": sum(right[k] and not left[k] for k in left),
        "losses": len(lost),
        "lost_ids_sha256": digest(lost),
    }


def screen(old, new, paths):
    """Grades are keyed by issue, with native and skill outcomes in that order."""
    if not old or old.keys() != new.keys():
        raise ValueError("unpaired tasks")
    if not paths:
        raise ValueError("no selected paths")
    for part in (old, new):
        if any(len(pair) != 2 or any(type(x) is not bool for x in pair) for pair in part.values()):
            raise ValueError("expected paired binary grades")
    n0 = {k: v[0] for k, v in old.items()}
    n1 = {k: v[0] for k, v in new.items()}
    s0 = {k: v[1] for k, v in old.items()}
    s1 = {k: v[1] for k, v in new.items()}
    changes = {
        "original_skill_effect": contrast(n0, s0),
        "switch_native": contrast(n0, n1),
        "switch_assisted": contrast(s0, s1),
        "remove_after_switch": contrast(s1, n1),
        "switch_and_remove_assisted": contrast(s0, n1),
    }
    observed = changes["original_skill_effect"]["gains"] > 0
    preserved = all(x["losses"] == 0 for k, x in changes.items() if k != "original_skill_effect")
    results = {}
    for label, (first, second) in paths.items():
        for actions in (first, second):
            if actions.keys() != old.keys() or any(
                type(x) is not int or x not in (0, 1) for x in actions.values()
            ):
                raise ValueError("incomplete choices")
        previous = {k: old[k][first[k]] for k in old}
        current = {k: new[k][second[k]] for k in new}
        results[label] = {
            "old_retries": sum(first.values()),
            "new_retries": sum(second.values()),
            "switch": contrast(previous, current),
            "remove_after_switch": contrast(current, n1),
            "switch_and_remove": contrast(previous, n1),
        }
    retained = all(
        row[key]["losses"] == 0
        for row in results.values()
        for key in ("switch", "remove_after_switch", "switch_and_remove")
    )
    return {
        "tasks": len(old),
        "original_workflows": 2 * len(old),
        "choices_sha256": digest(paths),
        "roster_sha256": digest(sorted(old)),
        "workflows": changes,
        "issues_losing_both_native_switch_and_removal": sum(
            n0[k] and not n1[k] and s1[k] for k in old
        ),
        "selected": results,
        "witnessed": observed,
        "preserves_forced": preserved,
        "preserves_selected": retained,
        "candidate_for_fresh_withdrawal_trial": observed and preserved and retained,
    }


def timeout_sensitivity(data, project, old, new, paths):
    """Preserve the full-sample fits. Vary only the destination grading roster."""
    flags = {}
    timing = {}
    for model, attempts in (("haiku", old), ("sonnet", new)):
        affected = set()
        for assisted in (False, True):
            rows = json.loads(data[run_folder(project, model, assisted) + "summary.json"])[
                "results"
            ]
            for r in rows:
                if r["error"] is not None:
                    if r["error"] != "Timeout after 1800 seconds":
                        raise ValueError("unexpected error flag")
                    affected.add(r["instance_id"])
        flags[model] = affected
        timing[model] = times([pair for k, pair in attempts.items() if k not in affected])
    summary = {"time_excluding_same_family_timeouts": timing}
    exclusions = {"sonnet": flags["sonnet"], "either": flags["sonnet"] | flags["haiku"]}
    for key, excluded in exclusions.items():
        if not excluded:
            continue

        def keep(rows, skip=excluded):
            return {k: v for k, v in rows.items() if k not in skip}

        def retained(rows):
            return {k: (a.ok, b.ok) for k, (a, b) in keep(rows).items()}

        subset = {k: (keep(a), keep(b)) for k, (a, b) in paths.items()}
        check = screen(retained(old), retained(new), subset)
        summary[key] = {
            "excluded_tasks": len(excluded),
            "tasks": check["tasks"],
            "workflows": check["workflows"],
            "selected": check["selected"],
            "candidate_for_fresh_withdrawal_trial": check["candidate_for_fresh_withdrawal_trial"],
        }
    return summary


def analyze(data, previous):
    if (
        previous["git_revision"] != PIN
        or digest({name: sha(blob) for name, blob in data.items()}) != previous["inputs_sha256"]
    ):
        raise ValueError("not the original archive")
    runs = {(p, m): load_pair(data, p, m)[0] for p in PROJECTS for m in MODELS}
    result = {}
    for project in PROJECTS:
        if train(data, project) != previous["training_test"][project]:
            raise ValueError("skills or source changed")
        (source,) = PROJECTS.keys() - {project}
        old = runs[project, "haiku"]
        new = runs[project, "sonnet"]
        x0 = {k: a.features() for k, (a, _) in old.items()}
        x1 = {k: a.features() for k, (a, _) in new.items()}
        old_actions, before = fit_select(runs[source, "haiku"], x0)
        fixed, locked = fit_select(runs[source, "haiku"], x1)
        fitted, after = fit_select(runs[source, "sonnet"], x1)
        if locked["tree"] != before["tree"] or locked["cuts"] != before["cuts"]:
            raise ValueError("original thresholds or policy changed")
        for family, receipt in (("haiku", before), ("sonnet", after)):
            reference = previous["cross_project"][family][project]
            for name, value in receipt.items():
                if digest(reference["selection"][name]) != digest(value):
                    raise ValueError("original policy replay mismatch")
        paths = {
            "fixed_tree": (old_actions, fixed),
            "refitted_tree": (old_actions, fitted),
            "retry_empty": (
                {k: int(not v[1]) for k, v in x0.items()},
                {k: int(not v[1]) for k, v in x1.items()},
            ),
        }
        seal = digest(paths)

        def grades(rows):
            return {k: (a.ok, b.ok) for k, (a, b) in rows.items()}

        record = screen(grades(old), grades(new), paths)
        if record["choices_sha256"] != seal:
            raise ValueError("selection changed during scoring")
        record["posthoc_excluding_timeouts"] = timeout_sensitivity(data, project, old, new, paths)
        result[project] = record
    return {
        "git_revision": PIN,
        "archive_inputs_sha256": previous["inputs_sha256"],
        "from": "haiku",
        "to": "sonnet",
        "projects": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--repo", type=Path, default=ROOT / "work/opt-any/upstream")
    args = parser.parse_args()
    report = analyze(read_inputs(args.repo), json.loads((EVIDENCE / "transfer.json").read_text()))
    rendered = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.check:
        if rendered != (EVIDENCE / "upgrade.json").read_text():
            raise SystemExit("archived upgrade differs")
        print("Reproduced both withdrawal screens and choice paths.")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
