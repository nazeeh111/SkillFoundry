"""Read the released ledger, independently validate scores, and summarize paired effects."""

from __future__ import annotations

import argparse
import collections
import functools
import gzip
import hashlib
import json
import math
import random
from pathlib import Path

from skillfoundry.core import BITS, MENU, digest

from .study import EVALUATION, dump, read_rows

DRAWS = 5000
CONTROL = (
    "native",
    "random",
    "fixed-probes",
    "fixed-strategy",
    "unprobed",
    "targeted+h2",
    "fresh",
    "history",
    "rule",
    "skillopt+gepa+h2",
)


def success(row, arm):
    return row["predictions"][arm]["mask"] in row["record"]["passed"]


def minimum(row):
    winners = row["record"]["passed"]
    size = min((m.bit_count() for m in winners), default=-1)
    return {m for m in winners if m.bit_count() == size}


def edits(row, arm):
    report = row["artifacts"][row["predictions"][arm]["artifact"]]
    return report["corrections"]


def validate(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    search = json.loads((directory / "search.json").read_text())
    if digest(search) != manifest["search"]:
        raise ValueError("search checksum mismatch")
    filename = directory / "audit.jsonl.gz"
    if (
        hashlib.sha256(gzip.decompress(filename.read_bytes())).hexdigest()
        != manifest["audit_sha256"]
    ):
        raise ValueError("audit checksum mismatch")
    rows = read_rows(filename)
    prefix = read_rows(directory / "experience.jsonl.gz")
    if digest(prefix) != manifest["calibration_sha256"]:
        raise ValueError("prior receipts differ")
    if len(rows) != sum(manifest["cases"].values()) - len(prefix):
        raise ValueError("incomplete ledger")
    ids = [r["uid"] for r in prefix] + [r["case"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("overlapping case IDs")
    blocks = {"gate": {}, "held_out": {}}
    for row in rows:
        expected = row["expected"]
        for key, result in row["artifacts"].items():
            actual = result["report"]
            target = dict(expected["entries"])
            delivered = dict(actual["entries"])
            cells = (
                len(target)
                + len(actual["entries"])
                - len(set(delivered) & set(target))
                - len(set(delivered.items()) & set(target.items()))
            )
            cells += sum(actual[field] != expected[field] for field in ("operation", "value"))
            if cells != result["corrections"] or digest(actual) != key:
                raise ValueError("edit count or artifact digest mismatch")
        wins = [
            m
            for m in MENU
            if row["artifacts"][row["counterfactuals"][str(m)]]["report"] == expected
        ]
        if row["record"]["passed"] != wins:
            raise ValueError("incorrect success vector")
        if set(row["predictions"]) != set(manifest["arms"]):
            raise ValueError("missing arm")
        commit = {}
        for key, pred in row["predictions"].items():
            if pred["artifact"] != row["counterfactuals"][str(pred["mask"])]:
                raise ValueError("incorrect prediction artifact")
            bs = [b for b, z in pred["probes"]]
            if not 0 <= len(bs) == len(set(bs)) <= 2 or not 1 <= pred["routes"] <= 3:
                raise ValueError("over budget")
            if any(row["record"]["signs"][BITS.index(b)] != z for b, z in pred["probes"]):
                raise ValueError("false diagnostic")
            commit[key] = {k: pred[k] for k in ("mask", "probes", "artifact")}
        block = "held_out" if row["stage"] in EVALUATION else "gate"
        blocks[block][row["case"]] = commit
    if {k: digest(v) for k, v in blocks.items()} != manifest["seals"]:
        raise ValueError("pre-score decision drift")
    earlier = {r["case"]: blocks["held_out"][r["case"]] for r in rows if r["stage"] == "recovery"}
    if digest(earlier) != manifest["retained"]:
        raise ValueError("repeatability checksum mismatch")
    return manifest, rows


def values(rows, arm):
    failed = [r for r in rows if 0 not in r["record"]["passed"]]
    joint = [r for r in failed if minimum(r) and min(minimum(r)).bit_count() == 2]
    valid = [r for r in rows if 0 in r["record"]["passed"]]
    return {
        "n": len(rows),
        "correct": sum(success(r, arm) for r in rows),
        "failed_natively": len(failed),
        "repaired": sum(success(r, arm) for r in failed),
        "minimal_repairs": sum(r["predictions"][arm]["mask"] in minimum(r) for r in failed),
        "joint_only": len(joint),
        "joint_repaired": sum(success(r, arm) for r in joint),
        "lost": sum(not success(r, arm) for r in valid),
        "unsolvable": sum(not r["record"]["passed"] for r in rows),
        "cell_edits": sum(edits(r, arm) for r in rows),
        "changes": sum(r["predictions"][arm]["mask"].bit_count() for r in rows),
        "probes": sum(len(r["predictions"][arm]["probes"]) for r in rows),
        "routes": sum(r["predictions"][arm]["routes"] for r in rows),
        "tokens": sum(r["predictions"][arm]["tokens"] for r in rows),
    }


def _group(row):
    return row["case"] if row["stage"] == "independent" else row["date"]


@functools.lru_cache(maxsize=128)
def _bootstrap(distribution):
    rng = random.Random(99173)
    count = len(distribution)
    if count == 0:
        return None
    values = []
    for _ in range(DRAWS):
        hits, n = 0, 0
        for score, size in rng.choices(distribution, k=count):
            hits += score
            n += size
        values.append(100 * hits / n)
    values.sort()
    return [round(values[math.floor((DRAWS - 1) * p)], 3) for p in (0.025, 0.975)]


def paired(rows, a, b):
    differences = collections.defaultdict(list)
    for r in rows:
        differences[_group(r)].append(int(success(r, a)) - int(success(r, b)))
    data = tuple(sorted((sum(xs), len(xs)) for xs in differences.values()))
    delta = sum(x for x, n in data)
    return {
        "n": len(rows),
        "clusters": len(data),
        "wins": sum(success(r, a) and not success(r, b) for r in rows),
        "losses": sum(not success(r, a) and success(r, b) for r in rows),
        "points": round(100 * delta / len(rows), 3) if rows else None,
        "ci95": _bootstrap(data),
    }


def bounds(rows, include_text):
    """Hindsight ceiling over all adaptive decision trees on this *finite* panel."""
    indices = collections.defaultdict(list)
    for i, r in enumerate(rows):
        s = r["record"]["signal"]
        indices[(s["symptom"], tuple(s["words"]) if include_text else ())].append(i)

    @functools.lru_cache(None)
    def attainable(group, remaining, depth):
        best = max(sum(m in rows[i]["record"]["passed"] for i in group) for m in MENU)
        if depth == 0 or best == len(group):
            return best
        for probe in remaining:
            partition = collections.defaultdict(list)
            for i in group:
                partition[rows[i]["record"]["signs"][probe]].append(i)
            if len(partition) > 1:
                rest = tuple(x for x in remaining if x != probe)
                best = max(
                    best, sum(attainable(tuple(g), rest, depth - 1) for g in partition.values())
                )
        return best

    scores = [
        sum(attainable(tuple(g), tuple(range(len(BITS))), depth) for g in indices.values())
        for depth in (0, 1, 2, 5)
    ]
    solvable = sum(bool(r["record"]["passed"]) for r in rows)
    collisions = []
    for group in indices.values():
        by_trace = collections.defaultdict(list)
        for i in group:
            if rows[i]["record"]["passed"]:
                by_trace[tuple(rows[i]["record"]["signs"])].append(i)
        for g in by_trace.values():
            if not set.intersection(*(set(rows[i]["record"]["passed"]) for i in g)):
                collisions.append([rows[i]["case"] for i in g])
    return {
        "solvable": solvable,
        "zero": scores[0],
        "one": scores[1],
        "two": scores[2],
        "five": scores[3],
        "two_probe_cost": scores[3] - scores[2],
        "indistinguishable_loss": solvable - scores[3],
        "conflicts": collisions,
    }


def summarize(directory):
    manifest, rows = validate(directory)
    held = [r for r in rows if r["stage"] in EVALUATION]
    dated = [r for r in held if r["stage"] != "independent"]
    data = {
        "model": manifest["model"],
        "draws": DRAWS,
        "scores": {},
        "contrasts": {},
        "ceiling": {},
        "replay": {"unchanged": manifest["cases"]["recovery"]},
    }
    for section in (*EVALUATION, "chronological", "all"):
        group = (
            held
            if section == "all"
            else dated
            if section == "chronological"
            else [r for r in held if r["stage"] == section]
        )
        data["scores"][section] = {a: values(group, a) for a in manifest["arms"]}
        # Recovery is defined on prior failures. Other columns include successes at risk.
        target = (
            [r for r in group if 0 not in r["record"]["passed"]] if section == "recovery" else group
        )
        data["contrasts"][section] = {a: paired(target, "targeted", a) for a in CONTROL}
        data["ceiling"][section] = {
            "symptom": bounds(group, False),
            "symptom_words": bounds(group, True),
        }
    b = manifest["budgets"]
    for record in data["scores"]["all"].values():
        if any(record[k] > b["max_evaluation_" + k] for k in ("routes", "tokens", "probes")):
            raise ValueError("lifetime budget mismatch")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = summarize(args.directory)
    if args.out:
        dump(args.out, out)
    scores = out["scores"]
    print("arm                      repaired    reuse  later  hard  independent  total")
    for key, v in scores["all"].items():
        record = scores["recovery"][key]
        print(
            f"{key:24} {record['repaired']:2}/{record['failed_natively']:<2}       "
            + "  ".join(
                f"{scores[s][key]['correct']:2}/{scores[s][key]['n']:<2}" for s in EVALUATION[1:]
            )
            + f"     {v['correct']:3}/{v['n']}"
        )
    print("Targeted minus matched random schedule, chronological sample")
    print(out["contrasts"]["chronological"]["random"])


if __name__ == "__main__":
    main()
