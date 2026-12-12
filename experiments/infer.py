"""Collect the finite Qwen3 planner table, recording responses before any grading.

Runs without an API key or network. A successful call is durable before the
next one. Input content is restricted to the distributed public suite.
"""

import argparse
import json
import sqlite3
from pathlib import Path

from skillfoundry.core import canonical, digest
from skillfoundry.gguf import LocalModel
from skillfoundry.router import SYSTEM, ChatPlanner, FrozenTable, instruct
from skillfoundry.suite import SPLITS, cases

WEIGHTS = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
MODEL = "qwen3-0.6b-q4_k_m/" + WEIGHTS
CHALLENGE = "df34518be536a66f4058f2619f174688e2647cccc4edc144da0110c633c96f8e"


def independent():
    import hashlib

    from skillfoundry.report import Job, Report
    from skillfoundry.suite import Case

    path = Path(__file__).with_name("fixtures") / "challenge.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CHALLENGE:
        raise ValueError("independent challenge has changed")
    out = []
    for item in json.loads(raw):
        e = item["expected"]
        out.append(
            Case(
                item["uid"],
                Job.load(item["job"]),
                Report(e["operation"], tuple(map(tuple, e["entries"])), e["value"]),
            )
        )
    return tuple(out)


def universe():
    for stage in SPLITS:
        yield from cases(stage)
    yield from independent()


def requests():
    return list(
        dict.fromkeys(
            instruct(case.job.request, guided) for case in universe() for guided in (False, True)
        )
    )


class _Replay:
    def __init__(self, text):
        self.text = text

    def chat(self, *args, **kwargs):
        return {"text": self.text}


def frozen(path):
    package = json.loads(Path(path).read_text())
    header = package["header"]
    if header["model"] != MODEL or header["system"] != SYSTEM or header["limit"] != 4:
        raise ValueError("wrong planner or response limit")
    if digest([header, package["rows"]]) != package["sha256"]:
        raise ValueError("corrupt response table")
    usage = {r["request"]: r for r in package["rows"]}
    if list(usage) != requests() or len(usage) != len(package["rows"]):
        raise ValueError("incomplete or reordered prompt set")
    routes = {}
    for q, item in usage.items():
        planner = ChatPlanner(_Replay(item["text"]), MODEL)
        routes[q] = planner.plan(q)
        if item["input_tokens"] <= 0 or not 1 <= item["output_tokens"] <= 4:
            raise ValueError("invalid token accounting")
    return FrozenTable(routes, MODEL), usage


def collect(args):
    questions = requests()
    header = {
        "system": SYSTEM,
        "model": MODEL,
        "limit": 4,
        "decoding": "greedy; Qwen3 non-thinking prefix; empty KV per request",
        "context": 1024,
        "threads": args.threads,
        "gpu_layers": args.gpu_layers,
        "llama_cpp": "1579b02545274244eb159d204218d8dfab37baf0",
        "questions": digest(questions),
    }
    args.state.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(args.state)
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS receipts (id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
        )
        db.execute("INSERT OR IGNORE INTO receipts VALUES (-1,?)", (canonical(header),))
        if db.execute("SELECT data FROM receipts WHERE id=-1").fetchone()[0] != canonical(header):
            raise ValueError("checkpoint binding changed")
    todo = [
        (i, q)
        for i, q in enumerate(questions)
        if not db.execute("SELECT 1 FROM receipts WHERE id=?", (i,)).fetchone()
    ]
    if todo:
        print(f"Resuming {len(todo)} of {len(questions)} prompts", flush=True)
        with LocalModel(
            args.binary,
            args.weights,
            context=1024,
            threads=args.threads,
            gpu_layers=args.gpu_layers,
            expected_sha256=WEIGHTS,
        ) as backend:
            for n, (i, q) in enumerate(todo):
                if args.limit is not None and n >= args.limit:
                    db.close()
                    return
                result = backend.chat(SYSTEM, q, max_tokens=4)
                with db:
                    db.execute(
                        "INSERT INTO receipts VALUES (?,?)",
                        (i, canonical({"request": q, **result})),
                    )
                print(i + 1, len(questions), round(result["seconds"], 3), flush=True)
    rows = [
        json.loads(r[0]) for r in db.execute("SELECT data FROM receipts WHERE id>=0 ORDER BY id")
    ]
    db.close()
    if [r["request"] for r in rows] != questions:
        raise ValueError("unexpected receipts")
    package = {"header": header, "rows": rows, "sha256": digest([header, rows])}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n")
    frozen(args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--gpu-layers", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--state", type=Path, default=Path("work/qwen.sqlite3"))
    parser.add_argument("--out", type=Path, default=Path("work/qwen.json"))
    collect(parser.parse_args())
