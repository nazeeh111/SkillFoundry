"""A fixed-model routing subtask on the 100 test identifiers from the cited LAB split."""

import argparse
import hashlib
import json
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path
from threading import Lock

from pinned import (
    NIKLAUS,
    ROOT,
    SOURCE,
    WORK,
    activate,
    digest,
    metadata,
    publish,
    require,
)

WEIGHTS = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
LABELS = ("analyze", "draft", "research", "review")
STAGES = ("base1", "inv1", "dom1", "agg1")
BASE = "You route legal assignments by their main requested activity."
INVARIANT = "Use the primary action verb. Ignore secondary steps. Answer in one lowercase word."
DOMAIN = (
    "Analyze means draw conclusions from records. Draft means create a new document. "
    "Research means look up authorities. Review means check an existing document for issues."
)


def classify(text):
    word = text.strip().lower()
    return word if word in LABELS else "invalid"


def prompt(identifier):
    area, title, *_ = identifier.split("/")
    return (
        f"Practice area: {area.replace('-', ' ')}\nAssignment: {title.replace('-', ' ')}\n"
        "Return exactly one label: analyze, draft, research, or review."
    )


def edit(context, stage):
    """Read only the ungraded predictions. No model text is used as code or a path."""
    base = classify((context / "rollouts/base1.md").read_text())
    if stage == "inv1":
        return INVARIANT if base != "invalid" else "Output only one allowed word, no punctuation."
    if stage == "dom1":
        return DOMAIN
    require(stage == "agg1", "unexpected editor stage")
    pool = context / "pool"
    general, domain = [classify((pool / s / "rollout.md").read_text()) for s in ("inv1", "dom1")]
    # Prefer the shorter amendment on agreement, otherwise merge the two tested edits.
    inv = (pool / "inv1/harness/systemprompt.md").read_text().removeprefix(BASE + " ")
    if general != "invalid" and general == domain:
        return inv
    if general == "invalid" and domain != "invalid":
        return DOMAIN
    return inv + " " + DOMAIN


def run_stream(directory, lm, ids, binary_sha):
    from harness2.core import tree
    from harness2.core.proposer import Proposer, Reply
    from harness2.core.schedule import run_task
    from harness2.core.spec import BenchPrompts, BenchSpec, ChannelSpec
    from harness2.demo import DemoAdapter
    from harness2.substrate.opencode import OpencodeSubstrate

    cache = WORK / "routing-calls"
    cache.mkdir(exist_ok=True)
    lock = Lock()  # One serial local inference worker, two upstream proposal threads.
    calls = {}
    channel = ChannelSpec("opencode", "local/scripted")

    class Editor(Proposer):
        def call(self, mission, context_dir, label, **kwargs):
            path = Path(context_dir)
            amendment = edit(path, label.split(".")[0])
            (path / "harness/systemprompt.md").write_text(BASE + " " + amendment)
            return Reply(
                label,
                f"<notes>{amendment}</notes>",
                True,
                attempts=1,
                workspace=path / "harness",
            )

    class Router(DemoAdapter):
        def __init__(self):
            self.root = directory
            self.substrate = OpencodeSubstrate()
            self.spec = BenchSpec(
                "route",
                directory / "runs",
                "workspace_config",
                BenchPrompts(work=BASE),
                {"proposer": channel, "selector": channel},
            )
            surface = self.substrate.surface()
            initial = dict.fromkeys(surface.always_on, "")
            initial["systemprompt.md"] = BASE
            tree.write_tree(surface, initial, self.base_harness(), stubs=False)

        def domain_of(self, task_id):
            return "routing"

        def task_prompt(self, task_id):
            return prompt(ids[task_id])

        def validate_tree(self, edited):
            require(
                set(edited) == set(self.substrate.surface().always_on),
                "unexpected edit",
            )

        def execute(self, task_id, harness_dir, run_id, **kwargs):
            system = ((harness_dir or self.base_harness()) / "systemprompt.md").read_text()
            user = self.task_prompt(task_id)
            key = digest([SOURCE, WEIGHTS, binary_sha, run_id, system, user, 2048, 1, 8])
            file = cache / f"{key}.json"
            stage = run_id.split("/")[-1]
            with lock:
                if file.exists():
                    entry = json.loads(file.read_text())
                else:
                    result = lm.chat(system, user, max_tokens=8)
                    entry = {
                        "key": key,
                        "label": classify(result["text"]),
                        "input": result["input_tokens"],
                        "output": result["output_tokens"],
                        "seconds": result["seconds"],
                    }
                    tmp = file.with_suffix(".partial")
                    tmp.write_text(json.dumps(entry))
                    tmp.replace(file)
                require(
                    entry["key"] == key and entry["label"] in (*LABELS, "invalid"),
                    "bad checkpoint",
                )
                calls[task_id, stage] = entry
            out = directory / "executions" / run_id
            out.mkdir(parents=True)
            for name in ("trajectory.md", "answer.txt"):
                (out / name).write_text(entry["label"])
            return out

    adapter, prop = Router(), Editor(channel)
    for i, task in enumerate(ids, 1):
        result = run_task(
            task,
            1,
            adapter=adapter,
            prop=prop,
            runs_root=adapter.spec.runs_root,
            modes=("agg",),
        )
        require(result.status == "ok", f"task {i} failed: {result.errors}")
        mode = result.modes["agg"]
        require(
            not mode["fell_back"] and mode["ledger"]["session_attempts"] == 3,
            "editor failure",
        )
        require(result.selections["agg"]["chosen_label"] == "agg1", "wrong selection")
        require(all((task, s) in calls for s in STAGES), "incomplete rollout set")
        if i == 1 or i % 10 == 0:
            print(f"{i} / {len(ids)} tasks checkpointed", file=sys.stderr, flush=True)
    return calls


def score(ids, calls):
    # First read of work-type labels follows all task-level selections.
    reference = {r["id"]: r["work_type"] for r in metadata("task_profile.json")}
    gold = [reference[t] for t in ids.values()]
    require(set(gold) == set(LABELS), "unexpected reference labels")
    predictions = {stage: [calls[t, stage]["label"] for t in ids] for stage in STAGES}
    # A no-composition decision from the same pool, with ties broken by original order.
    predictions["vote"] = [
        Counter(p for p in row if p != "invalid").most_common(1)[0][0]
        if any(p != "invalid" for p in row)
        else "invalid"
        for row in zip(*(predictions[s] for s in STAGES[:3]))
    ]
    hits = {s: [x == y for x, y in zip(pred, gold)] for s, pred in predictions.items()}
    groups = [t.split("/")[0] for t in ids.values()]
    verbs = [classify(t.split("/")[1].split("-")[0]) for t in ids.values()]

    def paired(control):
        n10 = sum(a and not b for a, b in zip(hits["agg1"], hits[control]))
        n01 = sum(b and not a for a, b in zip(hits["agg1"], hits[control]))
        # Preserve both repeated titles and within-area correlations.
        areas = sorted(set(groups))
        sizes = Counter(groups)
        delta = Counter()
        for g, a, b in zip(groups, hits["agg1"], hits[control]):
            delta[g] += int(a) - int(b)
        rng = random.Random(14224)
        draws = []
        for _ in range(10000):
            sample = rng.choices(areas, k=len(areas))
            draws.append(100 * sum(map(delta.get, sample)) / sum(map(sizes.get, sample)))
        draws.sort()
        return {
            "gains": n10,
            "losses": n01,
            "delta_pp": 100 * (n10 - n01) / len(ids),
            "area_bootstrap_95_pp": [round(draws[j], 2) for j in (249, 9749)],
        }

    return {
        "tasks": len(ids),
        "distinct_prompts": len(set(map(prompt, ids.values()))),
        "practice_areas": len(set(groups)),
        "first_word_is_label": sum(v in LABELS for v in verbs),
        "first_word_correct": sum(v == y for v, y in zip(verbs, gold)),
        "gold_counts": dict(Counter(gold)),
        "correct": {s: sum(row) for s, row in hits.items()},
        "invalid": {s: pred.count("invalid") for s, pred in predictions.items()},
        "composition_vs_control": {s: paired(s) for s in ("base1", "vote", "inv1", "dom1")},
        "calls": len(calls),
        "editor_stages": 3 * len(ids),
        "tokens": {
            s: {k: sum(calls[t, s][k] for t in ids) for k in ("input", "output")} for s in STAGES
        },
        "inference_seconds": round(sum(call["seconds"] for call in calls.values()), 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("weights", type=Path)
    args = parser.parse_args()
    binary, weights = (
        args.binary.resolve(strict=True),
        args.weights.resolve(strict=True),
    )
    sys.path.insert(0, str(ROOT))
    from skillfoundry.gguf import LocalModel

    test = metadata("lab_split.json")["test"]
    require(len(set(test)) == len(test) == 100, "wrong split")
    ids = {f"case-{i:03d}": t for i, t in enumerate(test)}
    binary_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
    scratch = Path(tempfile.mkdtemp(dir=WORK, prefix="routing-"))
    activate(Path(scratch))
    with LocalModel(
        binary, weights, context=2048, threads=1, timeout=1200, expected_sha256=WEIGHTS
    ) as lm:
        calls = run_stream(Path(scratch), lm, ids, binary_sha)
    publish(
        {
            "study": "LAB identifier routing only, Harness² k=1 scripted editors, no library",
            "source": SOURCE,
            "split": NIKLAUS,
            "weights_sha256": WEIGHTS,
            "binary_sha256": binary_sha,
            "cpu_threads": 1,
            "order_sha256": digest(test),
            "prediction_sha256": digest([calls[t, s]["label"] for t in ids for s in STAGES]),
            **score(ids, calls),
        }
    )


if __name__ == "__main__":
    main()
