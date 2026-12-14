"""Run the complete offline verification from a source checkout or extracted sdist."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ("compact", "qwen", "qwen-first", "qwen-words")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quick",
        action="store_true",
        help="replay the demonstration and regrade sealed reports only",
    )
    parser.add_argument(
        "--run",
        default="verification",
        help="a directory name under work for journals and logs. Repeat the name to resume",
    )
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace("-", "").replace("_", "").isalnum():
        parser.error("choose a plain name with letters, digits, dash or underscore")
    work = ROOT / "work"
    out = work / args.run
    if work.is_symlink() or out.is_symlink():
        parser.error("use a project-local directory")
    out.mkdir(parents=True, exist_ok=True)
    python = [sys.executable, "-BS"]
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")

    def run(stage, *command, expected=None):
        print(f"Checking {stage}", flush=True)
        path = out / f"{stage}.log"
        with path.open("wb") as log:
            result = subprocess.run(
                [*python, *map(str, command)],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE if expected else log,
                stderr=log,
                check=False,
            )
        if result.returncode:
            detail = path.read_text(encoding="utf-8", errors="replace")
            raise SystemExit(f"{stage} failed. See {path}\n{detail[-1600:]}")
        if expected:
            require_receipt(result.stdout, expected)
            (out / f"{stage}.json").write_bytes(result.stdout)

    def require_receipt(raw, expected):
        reference = ROOT / "evidence" / expected
        if json.loads(raw) != json.loads(reference.read_bytes()):
            raise SystemExit(f"Mismatch against {reference}")

    run(
        "demonstration",
        "-m",
        "skillfoundry",
        "--state",
        out / "demo",
        "replay",
        expected="compact/replay.json",
    )
    print("Empty report, 16 configurations, 25.50 repair and 20.50 transfer verified.", flush=True)
    for condition in CONDITIONS:
        flags = ["--analyze-only"] if args.quick else ["--out", out / condition]
        run(condition, "-m", "experiments.reproduce", condition, *flags)
    if args.quick:
        print("Verified the sealed grades and main statistics in all four reporting conditions.")
        return
    run("library-tests", "-m", "unittest", "discover", "-s", "tests", "-v")
    modules = [
        f"experiments.{file.stem}" for file in sorted((ROOT / "experiments").glob("test_*.py"))
    ]
    run(
        "research-tests",
        "-m",
        "unittest",
        *modules,
        "experiments.upstream.skillopt.test_position",
        "-v",
    )
    run("published", "-m", "experiments.upstream.skillopt.published", "--check")
    run("livemath", "-m", "experiments.upstream.skillopt.audit")
    run("command-line", "tools/verify_cli.py")
    for name in ("constant", "history", "ties"):
        run(name, "-m", f"experiments.{name}", "--out", out / name, "--check")
    run(
        "tags",
        "-m",
        "examples.transfer",
        out / "tag-state",
        "--audit",
        expected="tags/transfer.json",
    )
    run("withdrawal", "-m", "experiments.retire_tags", "--out", out / "withdrawal.json", "--check")
    run(
        "seeds",
        "-m",
        "experiments.seeds",
        "--out",
        out / "seeds.json",
        "--state",
        out / "seeds.sqlite3",
    )
    require_receipt((out / "seeds.json").read_bytes(), "seeds/summary.json")
    run("viewer", "-m", "experiments.inspector", "--out", out / "trials.html")
    run("tables", "paper/tables.py", "--check")
    print(
        "Verified four report replays, controls, 32 seeds, packages, upgrades, viewer data and tables."
    )
    print(f"Logs, journals and viewer are in {out}")
    print(
        "Upstream optimizers, archive joins and new model calls have separate reproduction commands."
    )


if __name__ == "__main__":
    main()
