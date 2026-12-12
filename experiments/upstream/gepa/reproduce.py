"""Prepare, run or verify one deterministic reproduction."""

import argparse
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import replay
from sources import DIGESTS, PINS, ROOT, WORK, source

import paper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "gepa", "dspy", "paper"])
    parser.add_argument(
        "--fetch", action="store_true", help="allow fetching exact commits from GitHub"
    )
    parser.add_argument("--all", action="store_true", help="prepare all three sources")
    parser.add_argument("--check", action="store_true", help="compare with the published JSON")
    args = parser.parse_args()
    if (args.action != "prepare" and args.all) or (args.action == "prepare" and args.check):
        parser.error("--all is for prepare, --check is for reproductions")
    names = {
        "prepare": tuple(PINS) if args.all else ("gepa",),
        "gepa": ("gepa",),
        "dspy": ("gepa", "dspy"),
        "paper": ("artifact",),
    }[args.action]
    inputs = {n: source(n, args.fetch) for n in names}
    info = {"sources": {n: {"commit": PINS[n][1], "files_sha256": DIGESTS[n]} for n in names}}
    if args.action != "prepare":
        home = WORK / "home"
        home.mkdir(exist_ok=True)
        os.environ.clear()
        os.environ.update(HOME=str(home), PATH=os.defpath, LITELLM_LOCAL_MODEL_COST_MAP="True")
        os.chdir(home)
        if "gepa" in inputs:
            sys.path.insert(0, str(inputs["gepa"] / "src"))
        # No raw model text or task inputs in the report.
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            if args.action == "paper":
                result = paper.analyze(inputs["artifact"])
            elif args.action == "gepa":
                result = replay.aime(inputs["gepa"])
            else:
                sys.path.insert(0, str(inputs["dspy"]))
                result = replay.dspy_example(inputs["dspy"])
        info.update(result)
    report = json.dumps(info, allow_nan=False, sort_keys=True, indent=2) + "\n"
    if args.check:
        expected = ROOT / "evidence/upstream/gepa" / (args.action + ".json")
        if expected.read_text() != report:
            raise SystemExit(f"{args.action} reproduction differs from published evidence")
    print(report, end="")


if __name__ == "__main__":
    main()
