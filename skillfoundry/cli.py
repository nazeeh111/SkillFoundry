"""Resumable CLI. JSON is the output contract; errors go to stderr."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .core import VERSION
from .demo import replay
from .library import Library
from .report import Job
from .router import Compact
from .suite import SPLITS, cases
from .upgrade import retirement


def _read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("input too large")
    return json.loads(raw)


def _parser():
    p = argparse.ArgumentParser(
        prog="skillfoundry", description="Learn bounded repairs for a frozen agent."
    )
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument(
        "--state", type=Path, default=Path(".skillfoundry"), help="project-local state directory"
    )
    cmd = p.add_subparsers(dest="action", required=True)
    cmd.add_parser("replay", help="replay a failure, smallest repair, and unfamiliar report")
    train = cmd.add_parser("train", help="start or resume public calibration")
    train.add_argument("--limit", type=int, help="checkpoint after this many new calibration cases")
    cmd.add_parser("status", help="show checkpoint progress")
    cmd.add_parser("library", help="inspect active manifests and policy statistics")
    cmd.add_parser("trials", help="show all strategy attempts and gate outcomes")
    verify = cmd.add_parser("verify", help="re-execute calibration and check an optional export")
    verify.add_argument("--export", type=Path)
    cmd.add_parser("rollback", help="disable a package and its consumers").add_argument("package")
    cmd.add_parser("run", help="run one job without learning").add_argument("job", type=Path)
    cmd.add_parser("upgrade", help="test single and joint retirement on compact v2")
    return p


def main(argv=None):
    args = _parser().parse_args(argv)
    action = args.action
    try:
        if action == "upgrade":
            result = retirement(tuple(c for s in SPLITS for c in cases(s)), Compact(), Compact(2))
        else:
            with Library(args.state) as lib:
                if action == "replay":
                    result = replay(lib)
                elif action == "train":
                    result = lib.train(args.limit)
                elif action == "status":
                    result = lib.progress()
                elif action == "library":
                    result = lib.active()
                elif action == "trials":
                    result = lib.result()
                elif action == "verify":
                    result = lib.verify(_read(args.export) if args.export else None)
                elif action == "rollback":
                    result = {"disabled": lib.rollback(args.package)}
                elif action == "run":
                    result = lib.run(Job.load(_read(args.job)))
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return int(action == "replay" and not result["pass"])
    except (OSError, ValueError, KeyError, sqlite3.Error, TypeError, RuntimeError) as error:
        print(f"skillfoundry: {error}", file=sys.stderr)
        return 2
