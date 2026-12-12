"""Exploratory tests of sensitivity to the planner interface.

The primary Qwen comparison always requires one exact A--F answer. These
protocols get separate journals, immutable policies and reported scores.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from skillfoundry.core import PROTOCOL, digest, disjoint
from skillfoundry.gguf import LocalModel
from skillfoundry.library import fingerprint
from skillfoundry.router import OPS, FrozenTable
from skillfoundry.suite import SOURCE_SHA

from . import infer, study

VOCABULARY = ("sum", "mean", "minimum", "maximum", "range", "median")
SYSTEM = (
    "Name the statistic the user wants. Reply with one word, without punctuation. "
    "Allowed words: sum, mean, minimum, maximum, range, median.\n"
    "Examples:\nAdd the observations. -> sum\n"
    "Give the arithmetic average. -> mean\n"
    "Pick the lowest number. -> minimum\n"
    "Pick the highest number. -> maximum\n"
    "How far apart are the extremes? -> range\n"
    "Which number is in the middle once ordered? -> median"
)
HEADER = {
    "model": infer.MODEL,
    "system": SYSTEM,
    "limit": 4,
    "context": 1024,
    "threads": 1,
    "gpu_layers": 0,
    "decoding": "greedy; Qwen3 non-thinking prefix; system-only cache",
    "llama_cpp": "1579b02545274244eb159d204218d8dfab37baf0",
}


def decode(text, kind):
    if kind == "first":
        hit = re.match(r"([A-F])\b", text.strip())
        return OPS[ord(hit[1]) - ord("A")] if hit else "invalid"
    if kind == "words":
        word = text.strip().casefold()
        return OPS[VOCABULARY.index(word)] if word in VOCABULARY else "invalid"
    raise ValueError("unknown sensitivity study")


def _outputs(path):
    pkg = json.loads(path.read_text())
    header, rows = pkg["header"], pkg["rows"]
    if header != HEADER or digest([header, rows]) != pkg["sha256"]:
        raise ValueError("changed word-task protocol")
    if [r["request"] for r in rows] != infer.requests():
        raise ValueError("unexpected word-task input")
    for row in rows:
        if (
            set(row) != {"request", "text", "seconds", "input_tokens", "output_tokens"}
            or row["input_tokens"] <= 0
            or not 1 <= row["output_tokens"] <= HEADER["limit"]
        ):
            raise ValueError("bad cost record")
    return {r["request"]: r for r in rows}


def frozen(kind, path):
    usage = infer.frozen(path)[1] if kind == "first" else _outputs(path)
    routes = {q: decode(item["text"], kind) for q, item in usage.items()}
    return FrozenTable(routes, infer.MODEL + "/" + kind), usage


def generate(args):
    questions = infer.requests()
    binding = {
        "header": HEADER,
        "input": digest(questions),
        "binary": hashlib.sha256(args.binary.read_bytes()).hexdigest(),
    }
    ledger = study.Ledger(args.state, binding)
    try:
        keys = {q: "prompt/" + digest(q) for q in questions}
        pending = [q for q in questions if ledger.get(keys[q]) is None]
        if pending:
            with LocalModel(
                args.binary,
                args.weights,
                expected_sha256=infer.WEIGHTS,
                context=HEADER["context"],
                threads=HEADER["threads"],
                reuse_system=True,
                timeout=1200,
            ) as lm:
                for i, q in enumerate(pending[: args.limit], start=1):
                    reply = lm.chat(SYSTEM, q, max_tokens=HEADER["limit"])
                    ledger.save(keys[q], {"request": q, **reply})
                    print(
                        len(questions) - len(pending) + i,
                        len(questions),
                        round(reply["seconds"], 3),
                        flush=True,
                    )
        rows = [ledger.get(keys[q]) for q in questions]
        if None not in rows:
            pkg = {"header": HEADER, "rows": rows, "sha256": digest([HEADER, rows])}
            args.out.parent.mkdir(parents=True, exist_ok=True)
            study.dump(args.out, pkg)
            frozen("words", args.out)
    finally:
        ledger.db.close()


def run(args):
    planner, usage = frozen(args.kind, args.responses)
    groups = study._stages()
    disjoint(*([c.uid for c in group] for group in groups.values()))
    binding = {
        "protocol": PROTOCOL,
        "implementation": fingerprint(),
        "experiment": study._source(),
        "supplement": digest(Path(__file__).read_text("utf-8")),
        "format": args.kind,
        "weather": SOURCE_SHA,
        "challenge": infer.CHALLENGE,
        "seed": study.SEED,
        "model": planner.model_id,
        "usage": digest(usage),
    }
    ledger = study.Ledger(args.state, binding)
    try:
        study._run(args, ledger, groups, planner, usage)
    finally:
        ledger.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("generate", "first", "words"))
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--responses", type=Path)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("limit must be positive")
    if args.out.resolve().is_relative_to(Path("evidence").resolve()):
        parser.error("use a fresh output directory")
    if args.kind == "generate":
        if not args.binary or not args.weights:
            parser.error("the word prompt study needs --binary and --weights")
        generate(args)
    else:
        if not args.responses:
            parser.error("study requires sealed --responses")
        run(args)
