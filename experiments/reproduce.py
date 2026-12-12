"""Recompute predictions and statistics with no weights or network access.

By default verify the upstream optimizer traces and replay their selected
policies. --native reruns the upstream optimizers from prepared local sources.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

from skillfoundry import Compact, Library, retirement
from skillfoundry.core import canonical
from skillfoundry.demo import replay
from skillfoundry.suite import SPLITS, cases

from .accounting import reconcile
from .analyze import summarize
from .compare import contrasts
from .diagnosis import diagnose
from .effort import review
from .infer import frozen
from .sensitivity import secondary
from .study import dump
from .twins import paired

ROOT = Path(__file__).resolve().parents[1]


def finish(folder, responses=None, *, planner=None):
    """Use only the completed, sealed ledger. Never rerun an external executor."""
    dump(folder / "summary.json", summarize(folder))
    dump(folder / "accounting.json", reconcile(folder, responses))
    dump(folder / "diagnosis.json", diagnose(folder))
    dump(folder / "secondary.json", secondary(folder))
    dump(folder / "effort.json", review(folder))
    dump(folder / "contrasts.json", contrasts(folder))
    jobs = tuple(c for split in SPLITS for c in cases(split))
    newer = planner or (frozen(responses)[0] if responses else Compact(2))
    dump(folder / "upgrade.json", retirement(jobs, Compact(), newer))
    dump(folder / "twins.json", paired(folder, newer if responses else Compact()))
    if responses is None:
        with Library(folder / "state") as lib:
            witness = replay(lib)
            if not witness["pass"]:
                raise RuntimeError("repair witness failed")
            dump(folder / "replay.json", witness)
            dump(folder / "packages.json", lib.active())
            lib.verify(lib.active())


def check(out, reference):
    expected = [
        "summary.json",
        "accounting.json",
        "diagnosis.json",
        "secondary.json",
        "effort.json",
        "contrasts.json",
        "experience.jsonl.gz",
        "audit.jsonl.gz",
        "checks.json",
        "manifest.json",
        "search.json",
        "upgrade.json",
        "twins.json",
    ]
    if reference.name == "compact":
        expected.extend(["replay.json", "packages.json"])
    for path in expected:
        a, b = (x / path for x in (out, reference))
        if path.endswith(".gz"):
            same = gzip.decompress(a.read_bytes()) == gzip.decompress(b.read_bytes())
        else:
            same = canonical(json.loads(a.read_text())) == canonical(json.loads(b.read_text()))
        if not same:
            raise ValueError(f"{path} did not reproduce")
        print("Verified", path, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "model",
        choices=["compact", "qwen", "qwen-first", "qwen-words"],
        nargs="?",
        default="compact",
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--native", action="store_true", help="run the pinned optimizers")
    p.add_argument(
        "--analyze-only", action="store_true", help="check sealed decisions and regrade outputs"
    )
    args = p.parse_args()
    ref = ROOT / "evidence" / args.model
    variant = args.model.removeprefix("qwen-") if args.model.startswith("qwen-") else None
    response_dir = ref.parent / "qwen" if variant == "first" else ref
    responses = response_dir / "responses.json" if args.model != "compact" else None
    if args.analyze_only:
        if args.native:
            p.error("use --native for a full run")
        for function, name in (
            (summarize, "summary"),
            (diagnose, "diagnosis"),
            (lambda folder: reconcile(folder, responses), "accounting"),
            (secondary, "secondary"),
            (review, "effort"),
            (contrasts, "contrasts"),
        ):
            if canonical(function(ref)) != canonical(
                json.loads((ref / (name + ".json")).read_text())
            ):
                raise ValueError(f"{name} differs")
            print("Verified", name, flush=True)
        return
    mode = "native" if args.native else "replay"
    out = (args.out or ROOT / "work" / f"{args.model}-{mode}").resolve()
    if out.is_relative_to(ROOT / "evidence"):
        p.error("use a separate output directory")
    out.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-B",
        "-m",
        *(["experiments.formats", variant] if variant else ["experiments.study"]),
        "--state",
        str(out / "journal.sqlite3"),
        "--out",
        str(out),
    ]
    if responses:
        command.extend(["--responses", str(responses)])
    env = os.environ.copy()
    if args.native:
        from .upstream.gepa.sources import source

        # The owner prefetches upstream code. Check its content before adding it to sys.path.
        pinned = source("gepa", False)
        env["PYTHONPATH"] = str(pinned / "src")
    else:
        command.extend(["--replay", str(ref)])
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    planner = None
    if variant:
        from .formats import frozen as format_planner

        planner = format_planner(variant, responses)[0]
    finish(out, responses, planner=planner)
    check(out, ref)


if __name__ == "__main__":
    main()
