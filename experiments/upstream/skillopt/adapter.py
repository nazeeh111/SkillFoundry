"""SkillOpt on a logged panel. Only the proposer is a deterministic local rule."""

import argparse
import math
import random
import runpy
from functools import lru_cache

if __package__:
    from .sources import SKILLOPT, materialize
else:
    from sources import SKILLOPT, materialize


@lru_cache(maxsize=1)
def _upstream():
    root = materialize(False, panel=True) / "skillopt"
    return (
        runpy.run_path(str(root / "optimizer/scheduler.py"))["build_scheduler"],
        runpy.run_path(str(root / "optimizer/skill.py"))["apply_patch_with_report"],
        runpy.run_path(str(root / "utils/scoring.py"))["compute_score"],
        runpy.run_path(str(root / "evaluation/gate.py"))["evaluate_gate"],
    )


def _values(row, width):
    if not width or len(row) != width:
        raise ValueError("Expected a nonempty rectangular score matrix")
    values = [float(v) for v in row]
    if any(not 0 <= v <= 1 or not math.isfinite(v) for v in values):
        raise ValueError("Expected finite scores in [0, 1]")
    return values


def _propose(order, current, train, rejected):
    """Favor training performance and fixes of remaining misses, discount repeated fixes."""

    def priority(i):
        fixes = [max(0.0, a - b) for a, b in zip(train[i], train[current], strict=True)]
        overlap = max(
            (sum(map(min, fixes, prior)) for prior in rejected),
            default=0.0,
        )
        return sum(train[i]) + 0.5 * sum(fixes) - 0.25 * overlap

    pick = max(order, key=priority)
    fixes = [max(0.0, a - b) for a, b in zip(train[pick], train[current], strict=True)]
    return pick, fixes


def optimize(
    programs: list[str],
    train: list[list[float]],
    valid: list[list[float]],
    *,
    seed: int = 17,
    budget: int = 24,
) -> dict:
    """Apply bounded text edits and a strict SkillOpt gate. No access to test scores.

    The budget counts proposed procedures, seed included. 'metrics' counts observed
    panel cells, including the entire training scan once. Later arithmetic reuses the
    cached training values. Validation rows are accessed only upon evaluation.
    """
    if type(budget) is not int or budget < 1:
        raise ValueError("Budget must include at least the seed procedure")
    n = len(programs)
    if not n or n != len(train) or n != len(valid):
        raise ValueError("One train and validation row required per program")
    if any(
        not isinstance(p, str) or not p or p != p.strip() or len(p.splitlines()) != 1
        for p in programs
    ):
        raise ValueError("Expected single-line procedures without extra whitespace")
    if len(set(programs)) != n:
        raise ValueError("Procedures must be distinct")

    scheduler, apply, compute, gate = _upstream()
    steps = min(n, budget) - 1
    lr = scheduler(mode="constant", max_lr=1, min_lr=1, total_steps=steps)
    visited, accepted, rejected = [], [], []
    width = len(valid[0])

    def evaluate(i):
        if len(visited) >= budget or i in visited:
            raise RuntimeError("Duplicate or over-budget validation lookup")
        values = _values(valid[i], width)
        visited.append(i)
        return compute([{"hard": v} for v in values])[0]

    current = 0
    best = evaluate(0)
    cached = [_values(row, len(train[0])) for row in train] if steps else []
    order = list(range(1, n))
    random.Random(seed).shuffle(order)
    for step in range(1, steps + 1):
        i, fixes = _propose(order, current, cached, rejected)
        order.remove(i)
        skill = programs[current]
        # Each compiled one-line procedure is one replaceable span.
        edits = [{"op": "replace", "target": skill, "content": programs[i]}]
        if len(edits) > lr.step():
            raise RuntimeError("Edit budget exceeded")
        proposal, log = apply(skill, {"edits": edits})
        if proposal != programs[i] or log[0]["status"] != "applied_replace":
            raise ValueError("Procedure could not be expressed as an exact SkillOpt edit")
        result = gate(
            proposal, evaluate(i), skill, best, skill, best, accepted[-1] if accepted else 0, step
        )
        if result.action == "accept_new_best":
            current, best = i, result.best_score
            accepted.append(step)
        elif result.action == "reject":
            rejected.append(fixes)
        else:
            raise RuntimeError("Incumbent and best diverged unexpectedly")

    train_reads = sum(map(len, cached))
    valid_reads = width * len(visited)
    return {
        "best": current,
        "visited": visited,
        "metrics": train_reads + valid_reads,
        "train_lookups": train_reads,
        "valid_lookups": valid_reads,
        "reflections": steps,
        "accepted_steps": accepted,
        "rejections": len(rejected),
        "engine": "SkillOpt bounded rewrite and strict gate with a deterministic panel proposer",
        "revision": SKILLOPT,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch the exact revision if absent")
    materialize(parser.parse_args().fetch, panel=True)
    result = optimize(["seed", "tie", "fix"], [[0, 0], [1, 1], [1, 0]], [[0, 0], [0, 0], [1, 0]])
    if (result["visited"], result["best"], result["rejections"], result["metrics"]) != (
        [0, 1, 2],
        2,
        1,
        12,
    ):
        raise RuntimeError("SkillOpt smoke check failed")
    print(f"SkillOpt {SKILLOPT} — tie rejected, improvement accepted, 12 score lookups")
