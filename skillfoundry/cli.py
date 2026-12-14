"""Resumable CLI. JSON is the output contract; errors go to stderr."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .core import VERSION
from .demo import replay, verify_replay
from .explain import explain
from .handoff import accept, assess, collect, load_key, request
from .library import Library
from .report import Job
from .router import Compact
from .suite import SPLITS, cases, trial_reports
from .upgrade import panel_retirement, retirement
from .wire import loads
from .words import QwenWords


def _read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("input too large")
    return loads(raw)


def _parser():
    p = argparse.ArgumentParser(
        prog="skillfoundry", description="Learn bounded repairs for a frozen agent."
    )
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument(
        "--state", type=Path, default=Path(".skillfoundry"), help="project-local state directory"
    )
    p.add_argument(
        "--word-table",
        type=Path,
        help="use the verified Qwen word recording with its own state directory",
    )
    cmd = p.add_subparsers(dest="action", required=True)
    cmd.add_parser("replay", help="replay a failure, smallest repair, and unfamiliar report")
    train = cmd.add_parser("train", help="start or resume public calibration")
    train.add_argument("--limit", type=int, help="checkpoint after this many new calibration cases")
    cmd.add_parser("status", help="show checkpoint progress")
    cmd.add_parser("library", help="inspect active manifests and policy statistics")
    cmd.add_parser("trials", help="show all strategy attempts and gate outcomes")
    verify = cmd.add_parser(
        "verify", help="check calibration, an active export or a compact replay"
    )
    artifact = verify.add_mutually_exclusive_group()
    artifact.add_argument(
        "--export", type=Path, help="compare an active package export with --state"
    )
    artifact.add_argument(
        "--replay",
        type=Path,
        metavar="FILE",
        help="rebuild the public compact demo in temporary storage and show component effects. Ignores --state.",
    )
    cmd.add_parser("rollback", help="disable a package and its consumers").add_argument("package")
    execute = cmd.add_parser("run", help="run one job without learning")
    execute.add_argument("job", type=Path)
    execute.add_argument(
        "--explain",
        action="store_true",
        help="show the question scores and updates without extra calls",
    )
    execute.add_argument(
        "--binary", type=Path, help="trusted local GGUF worker for a fresh Qwen job"
    )
    execute.add_argument("--weights", type=Path, help="Qwen3 0.6B weights for this worker")
    cmd.add_parser("upgrade", help="test replacement with compact v2 or the supplied Qwen planner")
    cmd.add_parser("request", help="prepare a minimal planner handoff").add_argument(
        "job", type=Path
    )
    trial = cmd.add_parser("trial", help="try all changes on one job without promotion")
    trial.add_argument("job", type=Path)
    trial.add_argument(
        "--executor", choices=("compact", "handoff", "codex", "gguf"), default="compact"
    )
    trial.add_argument(
        "--expected", type=Path, help="owner-side answer key opened only after planning"
    )
    trial.add_argument("--model", default="qwen3:0.6b", help="local provider model for Codex")
    trial.add_argument("--port", type=int, default=11434)
    trial.add_argument("--binary", type=Path, help="trusted GGUF worker binary")
    trial.add_argument("--weights", type=Path)
    trial.add_argument("--sha256")
    panel = cmd.add_parser(
        "panel", help="learn a decision tree from operator-supplied scored trials"
    )
    sub = panel.add_subparsers(dest="operation", required=True)
    for operation in ("fit", "activate", "verify", "next", "rollback"):
        item = sub.add_parser(operation)
        if operation in ("verify", "rollback"):
            item.add_argument(
                "panel_file", type=Path, nargs="?", help="read the panel from stdin if omitted"
            )
        else:
            item.add_argument("panel_file", type=Path)
        if operation == "next":
            item.add_argument("input_digest")
            item.add_argument("--answer", action="append", default=[], metavar="NAME=SIGN")
    history = sub.add_parser(
        "explain", help="inspect a past task and its smallest effective change"
    )
    history.add_argument("panel_file", type=Path)
    history.add_argument("input_digest")
    upgrade = sub.add_parser("upgrade", help="check dependent workflows on a replacement model")
    upgrade.add_argument("before", type=Path)
    upgrade.add_argument("after", type=Path)
    return p


def _trial(args):
    job = Job.load(_read(args.job))
    usage = {}
    if args.executor == "compact":
        planner = Compact()
    elif args.executor == "handoff":
        data = sys.stdin.read(4097)
        if len(data.encode()) > 4096:
            raise ValueError("oversized handoff")
        planner = accept(job, loads(data))
    elif args.executor == "codex":
        from .codex import Codex

        backend = Codex(args.model, port=args.port, scratch=args.state / "codex")
        planner, usage = collect(job, backend)
    else:
        from .gguf import LocalModel

        if not (args.binary and args.weights and args.sha256):
            raise ValueError("supply --binary, --weights and --sha256 for GGUF")
        with LocalModel(args.binary, args.weights, expected_sha256=args.sha256) as backend:
            planner, usage = collect(job, backend)
    reports = trial_reports(job, planner)
    key = load_key(_read(args.expected)) if args.expected else None
    return {**assess(reports, key), "executor": args.executor, "usage": usage}


def main(argv=None):
    args = _parser().parse_args(argv)
    action = args.action
    try:
        if args.word_table and action in ("panel", "request", "trial", "replay"):
            raise ValueError("--word-table applies to library operations, run and upgrade")
        if action == "verify" and args.replay and args.word_table:
            raise ValueError("--replay checks only the public compact example")
        planner = QwenWords(args.word_table) if args.word_table else None
        if (
            action == "run"
            and (args.binary or args.weights)
            and not (args.binary and args.weights and planner)
        ):
            raise ValueError("live execution requires --word-table, --binary and --weights")
        if action == "verify" and args.replay:
            result = verify_replay(_read(args.replay))
        elif action == "panel":
            from .panel import command

            if args.operation == "upgrade":
                result = panel_retirement(_read(args.before), _read(args.after))
            else:
                if args.panel_file is None:
                    stream = getattr(sys.stdin, "buffer", sys.stdin)
                    raw = stream.read(2_000_001)
                    if len(raw if isinstance(raw, bytes) else raw.encode()) > 2_000_000:
                        raise ValueError("input too large")
                    data = loads(raw)
                else:
                    data = _read(args.panel_file)
                result = command(args, data)
        elif action == "request":
            result = request(Job.load(_read(args.job)))
        elif action == "trial":
            result = _trial(args)
        elif action == "upgrade":
            result = retirement(
                tuple(c for s in SPLITS for c in cases(s)), Compact(), planner or Compact(2)
            )
        else:
            with Library(args.state, planner=planner) as lib:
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
                    result = lib.verify(_read(args.export)) if args.export else lib.verify()
                elif action == "rollback":
                    result = {"disabled": lib.rollback(args.package)}
                elif action == "run":
                    job = Job.load(_read(args.job))
                    # Check deployment before starting a worker.
                    checked = lib.selector()
                    if args.binary:
                        with planner.live(args.binary, args.weights) as usage:
                            result = {**lib.run(job), "usage": usage, "model": planner.model_id}
                    else:
                        result = lib.run(job)
                    if args.explain:
                        result["explanation"] = explain(checked, result)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return int(action == "replay" and not result["pass"])
    except (OSError, ValueError, KeyError, sqlite3.Error, TypeError, RuntimeError) as error:
        print(f"skillfoundry: {error}", file=sys.stderr)
        return 2
