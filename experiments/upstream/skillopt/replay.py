"""Paired deployment of the released LiveMath skill on a second, frozen model."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

if __package__:
    from . import sources
    from .stats import paired, verify
else:
    import sources
    from stats import paired, verify

ROOT, WORK, SOURCE = sources.ROOT, sources.WORK, sources.SOURCE

WEIGHTS = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
CONTEXT, THREADS, LIMIT, SEED = 8192, 1, 16, 42
ARMS = ("no_skill", "checkpoint")
PROMPTS = "80248942ee6a668d7a7c5abd92c89a5262e8854e2cf5ac441e908cb882fd7f60"


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def load_study():
    # Imports use the digest-verified files, with no cloud provider modules loaded.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SOURCE))
    from skillopt.envs.livemathematicianbench.dataloader import (
        LiveMathematicianBenchDataLoader,
        load_items,
    )
    from skillopt.envs.livemathematicianbench.evaluator import evaluate
    from skillopt.prompts import load_prompt

    raw = load_items(str(SOURCE / "data"))
    by_id = {row["id"]: row for row in raw}
    require(
        len(raw) == len(by_id) == len({r["paper_link"] for r in raw}) == 177, "Bad source roster"
    )
    manifest = json.loads((SOURCE / sources.SPLIT / "split_manifest.json").read_text())
    official, seen = {}, set()
    loader = LiveMathematicianBenchDataLoader(shuffle_choices=True)
    for split in ("train", "val", "test"):
        entries = json.loads((SOURCE / sources.SPLIT / split / "items.json").read_text())
        require(len(entries) == manifest["counts"][split], "Split size mismatch")
        for entry in entries:
            row = by_id[entry["id"]]
            require(
                entry["id"] not in seen and row["paper_link"] == entry["paper_link"], "Bad ID join"
            )
            seen.add(entry["id"])
        official[split] = loader._materialize_batch([by_id[entry["id"]] for entry in entries], SEED)
    require(seen == set(by_id), "Incomplete join")
    # Regenerate the alternate split only to measure drift. It never selects the skill.
    alt = LiveMathematicianBenchDataLoader(
        data_path=str(SOURCE / "data"),
        split_mode="ratio",
        split_seed=manifest["split_seed"],
        split_ratio=manifest["split_ratio"],
        split_output_dir=str(WORK / "ratio_check"),
    )
    alt.setup({})
    alternate = {s: {r["id"] for r in alt.get_split_items(s)} for s in official}
    test_ids = {row["id"] for row in official["test"]}
    require(
        len(test_ids - alternate["test"]) == 1 and alternate["test"] < test_ids,
        "Unexpected split drift",
    )

    editor = runpy.run_path(str(SOURCE / "skillopt/optimizer/skill.py"))
    checkpoint = (SOURCE / sources.SKILL).read_text().strip()
    body, marker, tail = checkpoint.partition(editor["SLOW_UPDATE_START"])
    require(marker and tail.strip() == editor["SLOW_UPDATE_END"], "Unexpected protected block")
    candidate, log = editor["apply_patch_with_report"](
        marker + tail,
        {"edits": [{"op": "append", "content": body}, {"op": "delete", "target": marker}]},
    )
    require(
        candidate.strip() == checkpoint and log[1]["status"] == "skipped_protected_region",
        "Checkpoint reconstruction or protection check failed",
    )
    template = load_prompt("rollout_system", env="livemathematicianbench")
    systems = (
        template.format(skill_section=""),
        template.format(skill_section=f"## Skill\n{candidate.strip()}\n\n"),
    )

    # Only the question and shuffled choices reach the worker. Keep truth separate.
    requests, truth = {}, {}
    for split in ("val", "test"):
        for i, row in enumerate(official[split]):
            choices, gold = row["choices"], row["correct_choice"]
            require(
                [c["label"] for c in choices] == list("ABCDE")
                and len({c["text"] for c in choices}) == 5,
                "Ambiguous choice set",
            )
            require(
                by_id[row["id"]]["correct_choice"]["text"] == gold["text"], "Shuffle changed truth"
            )
            for choice in choices:
                result = evaluate(f"<answer>{choice['label']}</answer>", gold, choices)
                require(
                    result["em"] == (choice["text"] == gold["text"]),
                    "Scorer failed a label control",
                )
            labels = "\n".join(c["label"] + ". " + c["text"] for c in choices)
            question = f"## Question\n{row['question']}\n\n## Choices\n{labels}"
            key = f"{split}/{i:03d}"
            truth[key] = (choices, gold, row["id"] in alternate["test"])
            for name, system in zip(ARMS, systems, strict=True):
                require(
                    not re.search(r"<\|[^<>\n]{1,96}\|>", system + question),
                    "Reserved model delimiter",
                )
                requests[f"{key}/{name}"] = (system, question)
    require(digest(requests) == PROMPTS, "Prompt serialization drift")
    meta = {
        "source_sha256": sources.SOURCE_SHA256,
        "skillopt_revision": sources.SKILLOPT,
        "livemath_revision": sources.LIVEMATH,
        "checkpoint_sha256": hashlib.sha256((SOURCE / sources.SKILL).read_bytes()).hexdigest(),
        "official_counts": manifest["counts"],
        "regenerated_counts": {s: len(ids) for s, ids in alternate.items()},
        "editor_controls": [x["status"] for x in log],
        "matched_unique_papers": len(seen),
        "prompt_sha256": PROMPTS,
        "shuffle_seed": SEED,
        "weights_sha256": WEIGHTS,
        "max_output": LIMIT,
        "context": CONTEXT,
        "cpu_threads": THREADS,
        "system_prefix_cache": True,
    }
    return requests, truth, meta, checkpoint


def infer(db, requests, meta, binary, weights, limit, arm=None, shard=0, shards=1):
    sys.path.insert(0, str(ROOT))
    from skillfoundry.gguf import LocalModel

    fingerprint = hashlib.sha256(binary.read_bytes()).hexdigest()
    db.execute(
        "CREATE TABLE IF NOT EXISTS protocol (id INTEGER PRIMARY KEY, config TEXT, binary TEXT)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, response TEXT)")
    with db:
        db.execute("INSERT OR IGNORE INTO protocol VALUES (1, ?, ?)", (digest(meta), fingerprint))
    require(
        db.execute("SELECT config,binary FROM protocol").fetchall()
        == [(digest(meta), fingerprint)],
        "Refusing to mix requests, models or binaries across resumes",
    )
    done = {k for (k,) in db.execute("SELECT id FROM calls")}
    ordered = [
        k
        for label in ARMS
        if arm is None or arm == label
        for k in [t for t in requests if t.endswith("/" + label)][shard::shards]
    ]
    todo = [k for k in ordered if k not in done]
    print(f"Pending {len(todo)} of {len(ordered)} calls on shard {shard}/{shards}", flush=True)
    if not todo:
        return True
    with LocalModel(
        binary,
        weights,
        context=CONTEXT,
        threads=THREADS,
        expected_sha256=WEIGHTS,
        reuse_system=True,
        # Long prompts on a shared host can spend over 90 minutes in prefill.
        # This is a wall-clock watchdog only. Token and decoding limits stay fixed.
        timeout=10800,
    ) as lm:
        for i, key in enumerate(todo[:limit], start=1):
            reply = lm.chat(*requests[key], max_tokens=LIMIT)
            with db:
                db.execute(
                    "INSERT INTO calls VALUES (?, ?)", (key, json.dumps(reply, allow_nan=False))
                )
            print(
                f"Checkpointed {key} ({i}/{len(todo)}) in {reply['seconds']:.2f}s, "
                f"{reply['input_tokens']}+{reply['output_tokens']} tokens",
                flush=True,
            )
    return limit is None or limit >= len(todo)


def score(db, requests, truth, meta, checkpoint):
    from skillopt.envs.livemathematicianbench.evaluator import evaluate
    from skillopt.evaluation.gate import evaluate_gate

    config, binary = db.execute("SELECT config,binary FROM protocol WHERE id=1").fetchone()
    require(config == digest(meta), "Protocol has changed")
    calls = {k: json.loads(r) for k, r in db.execute("SELECT id,response FROM calls")}
    require(set(requests) == set(calls), "Incomplete or mixed run. Resume before scoring.")
    compute = runpy.run_path(str(SOURCE / "skillopt/utils/scoring.py"))["compute_score"]
    costs = {arm: Counter() for arm in ARMS}
    test_checks = {arm: Counter() for arm in ARMS}
    pairs = {"val": [], "test": [], "test_overlap": []}

    def grade(split):
        for key, (choices, gold, overlap) in truth.items():
            if not key.startswith(split + "/"):
                continue
            outcomes = []
            for name in ARMS:
                reply = calls[f"{key}/{name}"]
                result = evaluate(reply["text"], gold, choices)
                require(
                    result["em"] == (result["predicted_text"] == gold["text"]),
                    "Inconsistent scorer",
                )
                outcomes.append(int(result["em"]))
                costs[name].update(
                    calls=1,
                    input_tokens=reply["input_tokens"],
                    output_tokens=reply["output_tokens"],
                    seconds=reply["seconds"],
                )
                if split == "test":
                    # A separate, stricter parser accepts only the requested final tag.
                    tag = re.search(r"<answer>([A-E])</answer>\s*\Z", reply["text"])
                    test_checks[name].update(
                        at_token_cap=int(reply["output_tokens"] == LIMIT),
                        invalid_native_labels=int(not result["predicted_text"]),
                        final_tag=int(tag is not None),
                        final_tag_correct=int(tag is not None and tag[1] == gold["label"]),
                    )
            pairs[split].append(tuple(outcomes))
            if overlap:
                pairs["test_overlap"].append(tuple(outcomes))

    grade("val")
    old, new = [compute([{"hard": pair[a]} for pair in pairs["val"]])[0] for a in (0, 1)]
    gate = evaluate_gate(checkpoint, new, "", old, "", old, 0, 1)
    require((gate.action == "accept_new_best") == (new > old), "Strict validation gate failure")
    require(
        evaluate_gate(checkpoint, old, "", old, "", old, 0, 1).action == "reject",
        "Gate accepted a tie",
    )
    grade("test")
    for detail in costs.values():
        detail["seconds"] = round(detail["seconds"], 3)
    report = {s: paired(p) for s, p in pairs.items()}
    return {
        "scope": "Qwen3-0.6B greedy, released GPT-5.5 checkpoint transfer, no optimizer training",
        "protocol": meta,
        "binary_sha256": binary,
        "costs_including_validation": costs,
        "scores": report,
        "test_answer_checks": test_checks,
        "validation_gate": gate.action,
        "gate_selected_test_correct": report["test"]["new_correct" if new > old else "old_correct"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "run", "score"])
    parser.add_argument("--fetch", action="store_true", help="Fetch missing pinned Git objects")
    parser.add_argument("--binary", type=Path, default=ROOT / "work/bin/sf-gguf")
    parser.add_argument("--weights", type=Path)
    parser.add_argument(
        "--limit", type=int, help="Pause after this many new calls. Omit to finish."
    )
    parser.add_argument(
        "--arm", choices=ARMS, help="Process one study arm, then pause before scoring"
    )
    parser.add_argument("--shard", type=int, default=0, help="Zero-based strided shard of each arm")
    parser.add_argument("--shards", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards <= 142:
        parser.error("expected 0 <= shard < shards <= 142")
    if args.action == "run" and (
        args.weights is None or (args.limit is not None and args.limit < 1)
    ):
        parser.error("run requires --weights and a positive --limit if supplied")
    WORK.mkdir(exist_ok=True, parents=True)
    sources.materialize(args.fetch)
    requests, truth, meta, checkpoint = load_study()
    if args.action == "prepare":
        print(json.dumps(meta, indent=2))
        return
    state = WORK / "generation.sqlite"
    if args.action == "score" and not state.exists():
        parser.error("No checkpoint found. Finish run before scoring.")
    with closing(sqlite3.connect(state, timeout=120)) as db:
        if args.action == "run" and not infer(
            db,
            requests,
            meta,
            args.binary,
            args.weights,
            args.limit,
            args.arm,
            args.shard,
            args.shards,
        ):
            return
        if args.arm or args.shards > 1:
            return
        report = score(db, requests, truth, meta, checkpoint)
    verify(report)
    output = json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
    (WORK / "summary.json").write_text(output + "\n")
    print(output)


if __name__ == "__main__":
    main()
