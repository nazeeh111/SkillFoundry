"""Check two independent planner runs against the released public response tables."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from skillfoundry.core import digest
from skillfoundry.wire import loads

from .. import formats, infer

ROOT = Path(__file__).resolve().parents[2]


def extract(path):
    package = loads(path.read_bytes())
    if (
        set(package) != {"header", "rows", "sha256"}
        or digest([package["header"], package["rows"]]) != package["sha256"]
    ):
        raise ValueError("changed planner receipt")
    normalized = []
    seconds = []
    for row in package["rows"]:
        if set(row) != {"input_tokens", "output_tokens", "request", "text", "seconds"}:
            raise ValueError("unexpected response fields")
        for key in ("input_tokens", "output_tokens"):
            if type(row[key]) is not int or row[key] < 1:
                raise ValueError("bad token count")
        if (
            type(row["seconds"]) not in (int, float)
            or not math.isfinite(row["seconds"])
            or row["seconds"] < 0
        ):
            raise ValueError("invalid duration")
        if type(row["request"]) is not str or type(row["text"]) is not str:
            raise ValueError("non-text response")
        seconds.append(row["seconds"])
        normalized.append({k: v for k, v in row.items() if k != "seconds"})
    return (
        package["header"],
        normalized,
        {
            "receipt": package["sha256"],
            "content": digest([package["header"], normalized]),
            "input_tokens": sum(r["input_tokens"] for r in normalized),
            "output_tokens": sum(r["output_tokens"] for r in normalized),
            "seconds": round(math.fsum(seconds), 6),
        },
    )


def compare(reference, candidate):
    a, left, first = extract(reference)
    b, right, second = extract(candidate)
    if digest(a) != digest(b) or [r["request"] for r in left] != [r["request"] for r in right]:
        raise ValueError("protocol or prompt order differs")
    pairs = list(zip(left, right, strict=True))
    return {
        "original": first,
        "rebuild": second,
        "requests": len(pairs),
        "unchanged": sum(a == b for a, b in pairs),
        "reply_differences": [i for i, (a, b) in enumerate(pairs) if a["text"] != b["text"]],
        "token_differences": [
            i
            for i, (a, b) in enumerate(pairs)
            if a["input_tokens"] != b["input_tokens"] or a["output_tokens"] != b["output_tokens"]
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("letters", type=Path)
    p.add_argument("words", type=Path)
    p.add_argument("--binary", type=Path, required=True, help="local worker used for both runs")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    infer.frozen(args.letters)
    formats.frozen("words", args.words)
    results = {
        k: compare(ROOT / "evidence" / k / "responses.json", v)
        for k, v in (("qwen", args.letters), ("qwen-words", args.words))
    }
    report = {
        "worker_source": hashlib.sha256((ROOT / "integrations/gguf.cpp").read_bytes()).hexdigest(),
        "reported_binary": hashlib.sha256(args.binary.read_bytes()).hexdigest(),
        "weights": infer.WEIGHTS,
        "ignored_fields": ["seconds"],
        "checks": results,
    }
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", "utf-8"
    )
    for k, v in results.items():
        print(k, v["unchanged"], "of", v["requests"], "prompts, replies and token counts matched")
    if any(v["requests"] != v["unchanged"] for v in results.values()):
        raise SystemExit("inference differed; inspect the saved zero-based row indices")


if __name__ == "__main__":
    main()
