"""Two-probe, one-composition calibration of the Harness² k=1 schedule.

The main comparison uses the in-memory form. Running this file also checks the
rule through the pinned upstream workflow. Only the probes consult observe().
The caller executes and scores the resulting composition under its own cap.
"""

from collections.abc import Callable
from itertools import permutations, product
from pathlib import Path

PATCHES = (1, 2, 4, 8, 16)


def compose(
    base: int,
    candidates: list[int],
    observe: Callable[[int], int],
    fallback: int,
    *,
    root: Path,
) -> dict:
    """Apply positive changes together, otherwise use the precommitted fallback."""
    del root  # Same signature as the isolated checker, with no filesystem side effects.
    if type(base) is not int or base != 0:
        raise ValueError("expected unmodified base")
    probes = list(candidates)
    if (
        len(probes) != 2
        or probes[0] == probes[1]
        or any(type(c) is not int or c not in PATCHES for c in probes)
    ):
        raise ValueError("expected two distinct one-bit patches")
    if type(fallback) is not int or fallback & ~31 or fallback.bit_count() > 2:
        raise ValueError("fallback outside bounded patch set")
    choice = 0
    for candidate in probes:
        change = observe(candidate)
        if type(change) is not int or change not in (-1, 0, 1):
            raise ValueError("probe must return a signed behavioral contrast")
        if change > 0:
            choice |= candidate
    return {"choice": choice or fallback, "visited": probes}


def native(base, candidates, observe, fallback, *, root):
    """Use the actual file-based runner with deterministic, data-only edits."""
    from harness2.core import tree
    from harness2.core.proposer import Proposer, Reply
    from harness2.core.schedule import run_task
    from harness2.core.spec import BenchPrompts, BenchSpec, ChannelSpec
    from harness2.demo import DemoAdapter
    from harness2.substrate.opencode import OpencodeSubstrate

    proposals = dict(zip(("inv1", "dom1"), candidates, strict=True))
    visits = {}
    channel = ChannelSpec("opencode", "local/contrasts")

    class Editor(Proposer):
        def call(self, mission, context_dir, label, **kwargs):
            stage = label.split(".")[0]
            workspace = context_dir / "harness"
            if stage == "agg1":
                positives = []
                for name in proposals:
                    entry = context_dir / "pool" / name
                    if int((entry / "rollout.md").read_text()) == 1:
                        positives.append(int((entry / "harness/systemprompt.md").read_text()))
                # Distinct one-bit patches have disjoint supports.
                value = sum(positives) if positives else fallback
            else:
                value = proposals[stage]
            (workspace / "systemprompt.md").write_text(str(value))
            return Reply(label, "bounded edit", True, attempts=1, workspace=workspace)

    class MaskAdapter(DemoAdapter):
        def __init__(self):
            self.root = root
            self.substrate = OpencodeSubstrate()
            self.spec = BenchSpec(
                "mask",
                root / "runs",
                "workspace_config",
                BenchPrompts(work="select compatible operating instructions"),
                {"proposer": channel, "selector": channel},
            )
            surface = self.substrate.surface()
            initial = dict.fromkeys(surface.always_on, "")
            initial["systemprompt.md"] = str(base)
            tree.write_tree(surface, initial, self.base_harness(), stubs=False)

        def domain_of(self, task_id):
            return "operations"

        def task_prompt(self, task_id):
            return "Combine the changes with positive observed effects."

        def validate_tree(self, proposal):
            if set(proposal) != set(self.substrate.surface().always_on):
                raise ValueError("unexpected component")

        def execute(self, task_id, harness_dir, run_id, **kwargs):
            value = int(((harness_dir or self.base_harness()) / "systemprompt.md").read_text())
            stage = run_id.split("/")[-1]
            if stage in proposals:
                visits[stage] = value
                value = observe(value)
            out = root / "executions" / run_id
            out.mkdir(parents=True)
            (out / "trajectory.md").write_text(str(value))
            (out / "answer.txt").write_text(str(value))
            return out

    adapter = MaskAdapter()
    result = run_task(
        "case",
        1,
        adapter=adapter,
        prop=Editor(channel),
        runs_root=adapter.spec.runs_root,
        modes=("agg",),
    )
    if result.status != "ok" or result.modes["agg"]["fell_back"]:
        raise RuntimeError(result.errors or "upstream fallback")
    sel = result.selections["agg"]
    if sel["chosen_label"] != "agg1" or result.modes["agg"]["ledger"]["R"] != 4:
        raise AssertionError("upstream schedule changed")
    choice = int((Path(sel["chosen_run_dir"]) / "answer.txt").read_text())
    return {"choice": choice, "visited": [visits[label] for label in proposals]}


def verify():
    import tempfile

    from pinned import SOURCE, WORK, activate, publish, require

    root = Path(tempfile.mkdtemp(dir=WORK, prefix="equivalence-"))
    activate(root)
    outcomes = list(product((-1, 0, 1), repeat=2))
    pairs = list(permutations(PATCHES, 2))
    fallbacks = [f for f in range(32) if f.bit_count() <= 2]
    checked = 0
    for pair, signs, fallback in product(pairs, outcomes, fallbacks):
        expected = sum(bit for bit, sign in zip(pair, signs) if sign > 0) or fallback
        received = []

        def observe(mask, received=received, signs=signs, pair=pair):
            received.append(mask)
            return signs[pair.index(mask)]

        answer = compose(0, list(pair), observe, fallback, root=root)
        require(answer == {"choice": expected, "visited": list(pair)}, "rule drift")
        require(received == list(pair), "wrong observation count or order")
        checked += 1

    for i, signs in enumerate(outcomes):
        pair = list(pairs[(i * 7) % len(pairs)])
        fallback = (0, 16, 3)[i % 3]
        contrasts = dict(zip(pair, signs))
        seen = []

        def observe_native(mask, seen=seen, contrasts=contrasts):
            seen.append(mask)
            return contrasts[mask]

        wanted = compose(0, pair, contrasts.__getitem__, fallback, root=root)
        got = native(0, pair, observe_native, fallback, root=root / str(i))
        require(got == wanted and sorted(seen) == sorted(pair), "upstream divergence")
    publish(
        {
            "source": SOURCE,
            "rule_checks": checked,
            "native_sign_patterns": len(outcomes),
            "native_observations": 2 * len(outcomes),
            "model_calls": 0,
        }
    )


if __name__ == "__main__":
    verify()
