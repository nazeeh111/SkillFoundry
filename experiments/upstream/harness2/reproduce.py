"""Run the released demo, audit LAB discovery and replay reported arithmetic."""

import contextlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from pinned import (
    LAB,
    NIKLAUS,
    ORIGINAL,
    SOURCE,
    WORK,
    activate,
    digest,
    git,
    metadata,
    publish,
    require,
)


def total_cents(ledger):
    """An integer oracle independent of the demo's Decimal arithmetic."""
    values = []
    for line in ledger.read_text().splitlines()[1:]:
        major, minor = line.lstrip("-").split(".")
        require(len(minor) == 2, "unexpected fixture precision")
        values.append((-1 if line.startswith("-") else 1) * (100 * int(major) + int(minor)))
    total = sum(values)
    sign = "-" if total < 0 else ""
    return f"Total: {sign}{abs(total) // 100}.{abs(total) % 100:02d}"


def demo(root):
    from harness2.cli.demo import main
    from harness2.core.schedule import run_domain
    from harness2.demo import DemoAdapter, DemoProposer

    def run_demo():
        with contextlib.redirect_stdout(sys.stderr):
            code = main(["--output", str(root), "--k", "2", "--mode", "both"])
        require(code == 0, "upstream demo failed")
        return json.loads((root / "demo.json").read_text())

    result = run_demo()
    count = len(list((root / "executions").rglob("answer.txt")))
    require(
        count == result["execution_count"] == 28 and result["editor_calls"] == 32,
        "call count",
    )
    correct = Counter()
    prior = []
    for task in result["tasks"]:
        tid = task["task"]
        summary = json.loads((root / "runs/demo-oc-agg2" / tid / "summary.json").read_text())
        reference = total_cents(root / "sources" / tid / "ledger.csv")
        prior.append(task["library_entries_before"])
        for entry in summary["base"]:
            correct["base"] += (
                Path(entry["run_dir"]) / "answer.txt"
            ).read_text().strip() == reference
        for mode in ("agg", "seq"):
            run = summary["modes"][mode]
            sel = summary["selections"][mode]
            ledger = run["ledger"]
            require(run["ok"] and not run["fell_back"] and not sel["fallback"], "fallback")
            require((ledger["R"], ledger["P"]) == (8, 6), "mode budget drift")
            require(sel["chosen_label"] in run["finals"], "selector escaped pool")
            correct[mode] += (
                Path(sel["chosen_run_dir"]) / "answer.txt"
            ).read_text().strip() == reference
    require(correct == {"agg": 2, "seq": 2, "base": 0}, "wrong ledger totals")
    require(prior == [{"agg": i, "seq": i} for i in (0, 1)], "unexpected library timeline")
    # Rebuild the prefix library from selected checkpoints in a fresh namespace.
    # Never depend on successful deletion of a previous run's later entries.
    adapter = DemoAdapter(root)
    editor = DemoProposer(adapter.spec.channels["proposer"])
    with contextlib.redirect_stdout(sys.stderr):
        resumed = run_domain(
            "accounting",
            adapter.tasks(),
            2,
            adapter=adapter,
            prop=editor,
            runs_root=adapter.spec.runs_root,
            library_root=root / "restored",
            modes=("agg", "seq"),
        )
    require(adapter.execution_count == len(editor._calls) == 0, "resume repeated calls")
    require(
        [t["library_entries_before"] for t in resumed["tasks"]] == prior, "resume library leaked"
    )
    require(
        [t["status"] for t in resumed["tasks"]] == ["skipped", "skipped"],
        "resume failed",
    )
    return {
        "k": 2,
        "tasks": 2,
        "base_executions": 4,
        "correct": dict(correct),
        "unique_executions": count,
        "scripted_calls": result["editor_calls"],
        "prior_entries": prior,
        "resume_calls": 0,
        "resume_prefix_verified": True,
        "model_calls": 0,
    }


def inventory(revision):
    """Read paths and object IDs only, without fetching any dataset blobs."""
    raw = git(WORK / "lab", "ls-tree", "-r", "-z", revision, "--", "tasks")
    records = {}
    for line in raw.split(b"\0"):
        if not line.endswith(b"/task.json"):
            continue
        meta, path = line.decode().split("\t", 1)
        task = path.removeprefix("tasks/").removesuffix("/task.json")
        require(not Path(task).is_absolute() and ".." not in Path(task).parts, "bad path")
        records[task] = meta.split()[2]
    return records


def audit(root):
    from harness2 import config
    from harness2.benchmarks.tasks import discover, select
    from harness2.core.judge import Scored
    from harness2.core.report import summarise

    require(config.DEPENDENCY_PINS["harvey-labs"] == LAB, "wrong release data pin")
    profile = {x["id"]: x for x in metadata("task_profile.json")}
    manifest = metadata("lab_split.json")
    require(manifest["source_commit"] == ORIGINAL, "split provenance mismatch")
    test, dev = manifest["test"], manifest["dev"]
    old, new = inventory(ORIGINAL), inventory(LAB)
    require(old.keys() == profile.keys(), "profile census differs")
    require(
        len(test) == 100 and len(dev) == 24 and set(test).isdisjoint(dev),
        "split mismatch",
    )
    require(all(old[t] == new[t] for t in test + dev), "selected task metadata changed")

    # Reify only the names needed by discover(). Never materialize instructions or criteria.
    tasks = config.lab_repo() / "tasks"
    for item in new:
        directory = tasks / item
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "task.json").touch(exist_ok=False)
    flat = discover("lab")
    restored = {
        p.parent.relative_to(tasks).as_posix(): p.relative_to(tasks).parts[0]
        for p in tasks.rglob("task.json")
    }
    require(restored.keys() == new.keys(), "incomplete recursive catalog")

    split = root / "split.json"
    split.write_text(json.dumps({"benchmark": "lab", "train": dev, "test": test}))
    try:
        select(flat, "test", split, benchmark="lab")
    except ValueError as exc:
        require("task IDs absent" in str(exc), "wrong rejection reason")
    else:
        raise AssertionError("expected the stock discoverer to miss nested scenarios")
    require(
        select(restored, "test", split, benchmark="lab") == sorted(test),
        "lost test IDs",
    )
    require(select(restored, "train", split, benchmark="lab") == sorted(dev), "lost dev IDs")

    def coverage(items):
        missing = set(items) - flat.keys()
        return {
            "cited": len(items),
            "stock_discovered": len(items) - len(missing),
            "criteria": sum(profile[t]["n_criteria"] for t in items),
            "omitted_criteria": sum(profile[t]["n_criteria"] for t in missing),
            "areas": len({profile[t]["area"] for t in items}),
            "work_types": dict(Counter(profile[t]["work_type"] for t in items)),
            "max_profile_tokens": max(profile[t]["est_tokens"] for t in items),
        }

    # Figure 14 reports 57 failed checks on the transfer-pricing assignment.
    # The denominator comes independently from the cited benchmark profile.
    case = "tax/draft-transfer-pricing-documentation"
    require(case in test, "case is not in the test split")
    n = profile[case]["n_criteria"]
    row = Scored(
        case,
        "figure14",
        0,
        "selected",
        "count-replay",
        False,
        n_passed=n - 57,
        n_criteria=n,
    )
    partial = summarise([row])[0].score
    require(n == 77 and partial == 25.97 and round(partial) == 26, "case score drift")
    return {
        "original_tasks": len(old),
        "pinned_paths": len(new),
        "stock_discovered": len(flat),
        "stock_split_rejected": True,
        "verified_task_json_blobs": len(test + dev),
        "test_sha256": digest(test),
        "test": coverage(test),
        "dev": coverage(dev),
        "figure14_count_replay": {
            "criteria": n,
            "failures_reported": 57,
            "partial": partial,
        },
    }


def contrasts():
    """Transcribed public inputs from Tables 1, 2 and 6. Never treated as model runs."""

    def macro(row):
        return round(sum(row) / len(row), 1)

    # WorkBuddy GLM-5 / OpenCode. Subtract separately rounded table averages.
    base = macro([58.4, 59.2, 75.1])
    single = macro([77.1, 69.1, 80.8])
    # Gemini 3.5 Flash / OpenCode JobBench, GLM-5 / OpenCode LAB.
    gaps = [round(x - y, 1) for x, y in ((single, base), (36.0, 31.5), (71.4, 59.6))]
    require(gaps == [11.5, 4.5, 11.8], "one-step contrast mismatch")
    full = macro([80.8, 78.3, 83.4])
    ablations = {
        "prompt": [78.8, 76.0, 83.1],
        "skills": [77.2, 71.4, 77.9],
        "scripts": [79.3, 76.0, 76.0],
    }
    losses = {k: round(full - macro(v), 1) for k, v in ablations.items()}
    require(losses == {"prompt": 1.5, "skills": 5.3, "scripts": 3.7}, "ablation mismatch")
    return {
        "tables1_2_contrasts": dict(zip(("wb", "jb", "lab"), gaps)),
        "table6_macro_losses": losses,
    }


def main():
    root = Path(tempfile.mkdtemp(dir=WORK, prefix="reproduction-"))
    activate(root)
    publish(
        {
            "source": SOURCE,
            "split": NIKLAUS,
            "original_data": ORIGINAL,
            "released_data": LAB,
            "demo": demo(root / "demo"),
            "lab_metadata": audit(root),
            "table_arithmetic": contrasts(),
        }
    )


if __name__ == "__main__":
    main()
