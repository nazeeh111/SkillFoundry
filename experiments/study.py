"""Chronological, checkpointed precommit-and-score experiment.

Commands use only public inputs. See docs/reproduction.md for pinned optimizer
sources. The held-out job interface carries neither labels nor identifiers.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import sqlite3
from dataclasses import asdict
from pathlib import Path

from skillfoundry.core import (
    BITS,
    GUIDE,
    MENU,
    PROBE_LIMIT,
    PROTOCOL,
    Record,
    canonical,
    digest,
    disjoint,
)
from skillfoundry.library import STAGES, check_gate, fingerprint
from skillfoundry.report import diagnose, execute, symptom
from skillfoundry.router import Compact, instruct
from skillfoundry.suite import SOURCE_SHA, SPLITS, audit, cases, corrections

from .arms import apply, suite
from .infer import CHALLENGE, frozen, independent

EVALUATION = ("recovery", "reuse", "retention", "hard", "independent")
SEED = 17


def _stages():
    return {**{s: cases(s, SEED) for s in SPLITS}, "independent": independent()}


def _source():
    base = Path(__file__).parent
    parts = ["arms.py", "study.py", "infer.py"]
    parts += [f"upstream/{d}/adapter.py" for d in ("gepa", "skillopt", "harness2")]
    return digest({k: (base / k).read_text("utf-8") for k in parts})


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n", "utf-8")


def archive(path, rows):
    blob = "".join(canonical(row) + "\n" for row in rows).encode("utf-8")
    # Empty filename, constant timestamp, one row per task.
    with (
        path.open("wb") as handle,
        gzip.GzipFile(filename="", mode="wb", fileobj=handle, mtime=0) as fp,
    ):
        fp.write(blob)
    return hashlib.sha256(blob).hexdigest()


def read_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as fp:
        return [json.loads(line) for line in fp]


class Ledger:
    def __init__(self, path, binding):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, doc TEXT, sha TEXT)"
        )
        self.save("binding", binding)

    def get(self, key):
        row = self.db.execute("SELECT doc,sha FROM events WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row[0])
        if row[1] != digest([key, payload]):
            raise ValueError(f"corrupt record {key}")
        return payload

    def save(self, key, payload):
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO events VALUES (?,?,?)",
                (key, canonical(payload), digest([key, payload])),
            )
            if canonical(self.get(key)) != canonical(payload):
                raise ValueError(f"conflicting checkpoint {key}, use a new work directory")


def commit(job, planner, arms, pair):
    """This function deliberately accepts no expected answer, score or split."""
    base = execute(job, 0, planner)
    signal = symptom(job, base)
    predictions = apply(arms, signal, lambda b: diagnose(job, base, planner, b), pair)
    outputs = {0: digest(asdict(base))}
    for d in predictions.values():
        if d.mask not in outputs:
            outputs[d.mask] = digest(asdict(execute(job, d.mask, planner)))
    return {k: {**asdict(d), "artifact": outputs[d.mask]} for k, d in predictions.items()}


def _usage(job, usage, decision):
    queries = [job.request]
    if any(b == GUIDE for b, _ in decision["probes"]):
        queries.append(instruct(job.request, True))
    if decision["mask"]:
        queries.append(instruct(job.request, bool(decision["mask"] & GUIDE)))
    if len(queries) > 3 or len(decision["probes"]) > PROBE_LIMIT:
        raise RuntimeError("budget exceeded")
    return {
        "routes": len(queries),
        "tokens": sum(
            usage[q]["input_tokens"] + usage[q]["output_tokens"] for q in queries if usage
        ),
    }


def grade(case, stage, predictions, planner, usage):
    """Generate all counterfactuals only after the global commitment."""
    record = audit(case, planner)
    outputs = {}
    by_mask = {}
    for mask in MENU:
        report = execute(case.job, mask, planner)
        key = digest(asdict(report))
        by_mask[str(mask)] = key
        outputs[key] = {"report": asdict(report), "corrections": corrections(case.expected, report)}
    for d in predictions.values():
        if d["artifact"] != by_mask[str(d["mask"])]:
            raise ValueError("prediction does not replay")
        for b, z in d["probes"]:
            if record.observe(b) != z:
                raise ValueError("probe does not replay")
    return {
        "stage": stage,
        "date": case.job.end,
        "case": case.uid,
        "job_sha256": digest(asdict(case.job)),
        "expected": asdict(case.expected),
        "record": record.serialize(),
        "artifacts": outputs,
        "counterfactuals": by_mask,
        "predictions": {k: {**d, **_usage(case.job, usage, d)} for k, d in predictions.items()},
    }


def _run(args, ledger, groups, planner, usage):
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    prefix = {}
    for stage in STAGES[:2]:
        prefix[stage] = []
        for case in groups[stage]:
            key = "calibrate/" + case.uid
            if not ledger.get(key):
                ledger.save(key, audit(case, planner).serialize())
            prefix[stage].append(Record.load(ledger.get(key)))
    trace = ledger.get("frozen")
    if trace is None and args.replay:
        trace = json.loads((args.replay / "search.json").read_text())
    arms, result = suite(
        prefix["train"],
        prefix["valid"],
        SEED,
        replay_search=None if trace is None else trace["optimizers"],
    )
    if trace is not None and canonical(trace) != canonical(result):
        raise ValueError("optimizer panel drift")
    ledger.save("frozen", result)
    dump(out / "search.json", result)
    archive(out / "experience.jsonl.gz", [r.serialize() for s in prefix.values() for r in s])
    print("Frozen", len(arms), "policies", digest(result), flush=True)

    rng = random.Random(SEED)
    pairs = {
        c.uid: tuple(rng.sample(BITS, 2))
        for stage in (*STAGES[2:], *EVALUATION)
        for c in groups[stage]
    }
    pending = args.limit
    all_rows = []
    seals = {}
    for block, stages in (("gate", STAGES[2:]), ("held_out", EVALUATION)):
        committed = {}
        for stage in stages:
            for case in groups[stage]:
                key = "commit/" + case.uid
                if ledger.get(key) is None:
                    if pending is not None:
                        if pending <= 0:
                            print("Checkpointed before scoring", block, flush=True)
                            return
                        pending -= 1
                    ledger.save(key, commit(case.job, planner, arms, pairs[case.uid]))
                committed[case.uid] = ledger.get(key)
        seals[block] = digest(committed)
        ledger.save("seal/" + block, seals[block])
        print("Sealed", block, len(committed), seals[block], flush=True)
        for stage in stages:
            for case in groups[stage]:
                key = "grade/" + case.uid
                if ledger.get(key) is None:
                    ledger.save(key, grade(case, stage, committed[case.uid], planner, usage))
                all_rows.append(ledger.get(key))
        if block == "gate":
            # No tuning after these checks. All comparative results are kept,
            # including quarantined procedures, to avoid survivor bias.
            subsets = [
                [Record.load(r["record"]) for r in all_rows if r["stage"] == s] for s in STAGES[2:]
            ]
            gates = {
                k: check_gate(*subsets, {uid: picks[k]["mask"] for uid, picks in committed.items()})
                for k in arms
            }
            ledger.save("checks", gates)
            dump(out / "checks.json", gates)
        else:
            # Feedback remains outside the frozen policies during replay.
            repeat = {}
            for case in groups["recovery"]:
                repeat[case.uid] = commit(case.job, planner, arms, pairs[case.uid])
            original = {uid: committed[uid] for uid in repeat}
            if digest(repeat) != digest(original):
                raise ValueError("earlier actions changed under frozen replay")
            ledger.save("retained", digest(repeat))

    common = [c for s in STAGES for c in groups[s]]

    def cost(q):
        return usage[q]["input_tokens"] + usage[q]["output_tokens"] if usage else 0

    def budget(c):
        raw, guide = (cost(instruct(c.job.request, g)) for g in (False, True))
        return raw + guide + max(raw, guide)

    # Per prefix case: 16 configurations with 5 containing GUIDE; one extra guided probe.
    prefix_cost = sum(
        11 * cost(c.job.request) + 6 * cost(instruct(c.job.request, True)) for c in common
    )
    tests = [c for s in EVALUATION for c in groups[s]]
    header = {
        **ledger.get("binding"),
        "search": digest(result),
        "seals": seals,
        "cases": {s: len(cases_) for s, cases_ in groups.items()},
        "arms": list(arms),
        "retained": ledger.get("retained"),
        "calibration_sha256": digest([r.serialize() for s in prefix.values() for r in s]),
        "audit_sha256": archive(out / "audit.jsonl.gz", all_rows),
        "budgets": {
            "prior_cases": len(common),
            "prior_scored_reports": len(common) * len(MENU),
            "prior_probes": len(common) * len(BITS),
            "prior_routes": len(common) * 17,
            "prior_tokens": prefix_cost,
            "max_proposals": 24,
            "evaluation_cases": len(tests),
            "max_evaluation_probes": len(tests) * 2,
            "max_evaluation_routes": len(tests) * 3,
            "max_evaluation_tokens": sum(budget(c) for c in tests),
            "post_score_audit_reports": len(tests) * len(MENU),
            "post_score_audit_probes": len(tests) * len(BITS),
        },
    }
    dump(out / "manifest.json", header)
    print("Final audit", header["audit_sha256"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--responses", type=Path, help="recorded Qwen3 responses; default compact v1"
    )
    parser.add_argument("--replay", type=Path, help="reuse pinned native optimizer choices")
    parser.add_argument("--limit", type=int, help="stop after this many new sealed decisions")
    args = parser.parse_args()
    if args.replay and args.out.resolve() == args.replay.resolve():
        raise ValueError("write the replay to a fresh location")
    planner, usage = frozen(args.responses) if args.responses else (Compact(), {})
    groups = _stages()
    disjoint(*([c.uid for c in group] for group in groups.values()))
    binding = {
        "protocol": PROTOCOL,
        "implementation": fingerprint(),
        "experiment": _source(),
        "weather": SOURCE_SHA,
        "challenge": CHALLENGE,
        "seed": SEED,
        "model": planner.model_id,
        "usage": digest(usage),
    }
    ledger = Ledger(args.state, binding)
    try:
        _run(args, ledger, groups, planner, usage)
    finally:
        ledger.db.close()


if __name__ == "__main__":
    main()
