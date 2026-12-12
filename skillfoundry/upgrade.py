"""Post-upgrade counterfactual checks. Never remove a user's files automatically."""

from __future__ import annotations

from itertools import combinations

from .core import BITS, MENU, digest, name
from .report import execute
from .suite import Case


def retirement(cases: tuple[Case, ...], old, new) -> dict:
    """Test every joint removal, including workflows that use multiple components.

    A change must have a dependency witness on the old system. A safe removal
    preserves every success of the fully equipped replacement. Separately veto
    deployment if even the replacement loses a previously correct workflow.
    """
    if not cases or len({c.uid for c in cases}) != len(cases) or old.model_id == new.model_id:
        raise ValueError("need distinct nonempty tasks and two different frozen models")
    coverage = {b: 0 for b in BITS}
    witnesses = []
    upgrade_losses = []
    for case in cases:
        previous = {m for m in MENU if execute(case.job, m, old) == case.expected}
        upgraded = {m for m in MENU if execute(case.job, m, new) == case.expected}
        for m in sorted(previous - upgraded):
            upgrade_losses.append([case.uid, name(m)])
        for m in previous:
            for b in BITS:
                if b & m and (m ^ b) not in previous:
                    coverage[b] += 1
        witnesses.append((case.uid, upgraded))

    attempts = []
    for size in range(1, len(BITS) + 1):
        for subset in combinations(BITS, size):
            remove = sum(subset)
            lost = [
                [uid, name(m)]
                for uid, successful in witnesses
                for m in sorted(successful)
                if (m & ~remove) not in successful
            ]
            observed = all(coverage[b] for b in subset)
            attempts.append(
                {
                    "remove": [name(b) for b in subset],
                    "lost": len(lost),
                    "first_loss": lost[0] if lost else None,
                    "loss_digest": digest(lost),
                    "covered": observed,
                    "safe_on_replacement": observed and not lost,
                }
            )
    safe = [t["remove"] for t in attempts if t["safe_on_replacement"]]
    choices = [group for group in safe if not any(set(group) < set(other) for other in safe)]
    return {
        "from": old.model_id,
        "to": new.model_id,
        "cases": len(cases),
        "workflows": len(MENU) * len(cases),
        "baseline_dependencies": {name(b): n for b, n in coverage.items()},
        "upgrade_losses": upgrade_losses,
        "maximal_safe_sets_on_replacement": choices,
        "retire_now": [] if upgrade_losses else choices,
        "attempts": attempts,
    }
