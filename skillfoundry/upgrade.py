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


def panel_retirement(before: dict, after: dict) -> dict:
    """Compare two complete host panels, including dependency cascades.

    A recommendation is conditional on this catalog and these workflows.
    A loss due to changing the model itself vetoes every removal. No state
    changes and no package is installed by this comparison.
    """
    import json
    from functools import lru_cache

    from .core import canonical
    from .panel import Panel

    old, new = (json.loads(canonical(p)) for p in (before, after))
    panel = Panel(old)
    replacement = Panel(new)
    if old["model"] == new["model"] or any(
        old[k] != new[k] for k in ("scope", "checker", "actions", "probes")
    ):
        raise ValueError("change only the model, holding the agent catalog and checker fixed")
    pairs = tuple(zip(old["cases"], new["cases"], strict=True))
    if any(a["input"] != b["input"] or a["phase"] != b["phase"] for a, b in pairs):
        raise ValueError("different workflow grids")
    if not (
        any(a["phase"] == "transfer" for a, _ in pairs)
        and any(a["phase"] == "regression" and a["scores"]["native"] for a, _ in pairs)
    ):
        raise ValueError("need transfer tasks and a previously successful regression control")
    actions = tuple(a["id"] for a in old["actions"])
    dependencies = {a["id"]: set(a["requires"]) for a in old["actions"]}
    labels = dict(zip(panel.menu, panel.labels, strict=True))

    def cascade(subset):
        disabled = set(subset)
        # The catalog requires each dependency to precede its consumers.
        for action in actions:
            if dependencies[action] & disabled:
                disabled.add(action)
        return tuple(k for k in actions if k in disabled)

    @lru_cache(None)
    def losses(version, source, destination):
        # Cache compact counts for the small number of distinct subworkflows.
        failures = [
            row[version]["input"]
            for row in pairs
            if row[version]["scores"][source] and not row[version]["scores"][destination]
        ]
        return len(failures), failures[0] if failures else None

    def remove(version, disabled):
        count, first = 0, None
        for workflow, label in labels.items():
            target = labels[tuple(k for k in workflow if k not in disabled)]
            if label != target:
                n, witness = losses(version, label, target)
                count += n
                if n and first is None:
                    first = {"input": witness, "workflow": label, "remaining": target}
        return count, first

    regression = [
        (a["input"], label)
        for a, b in pairs
        for label in panel.labels
        if a["scores"][label] and not b["scores"][label]
    ]

    # Holding each action fixed can miss losses when a new tree chooses
    # another action. Compare both independently fitted, gated policies.
    def selected(policy, enabled, row):
        if not enabled:
            return "native"
        signs = tuple(row["signs"][key] for key in policy.probes)
        choice, _ = policy.policy.select(signs.__getitem__)
        return policy.labels[choice]

    old_passed = panel.manifest()["checks"]["passed"]
    new_passed = replacement.manifest()["checks"]["passed"]
    routed_losses = []
    for a, b in pairs:
        original = selected(panel, old_passed, a)
        updated = selected(replacement, new_passed, b)
        if a["scores"][original] and not b["scores"][updated]:
            routed_losses.append([a["input"], original, updated])
    single = {key: cascade([key]) for key in actions}
    support = {key: remove(0, subset)[0] for key, subset in single.items()}
    attempts, visited, safe = [], set(), []
    for size in range(1, len(actions) + 1):
        for subset in combinations(actions, size):
            disabled = cascade(subset)
            if disabled in visited:
                continue
            visited.add(disabled)
            lost, first = remove(1, disabled)
            witnessed = all(support[k] for k in disabled)
            if witnessed and lost == 0:
                safe.append(disabled)
            attempts.append(
                {
                    "disabled": list(disabled),
                    "covered": witnessed,
                    "lost": lost,
                    "first_loss": first,
                    "safe_on_replacement": witnessed and lost == 0,
                }
            )
    maximal = []
    for subset in sorted(safe, key=len, reverse=True):
        if not any(set(subset) < set(other) for other in maximal):
            maximal.append(list(subset))
    return {
        "from": old["model"],
        "to": new["model"],
        "evidence": [digest(old), digest(new)],
        "scope": old["scope"],
        "cases": len(pairs),
        "workflows": len(pairs) * len(labels),
        "disables": {key: list(values) for key, values in single.items()},
        "baseline_dependencies": support,
        "upgrade_losses": len(regression),
        "first_upgrade_loss": list(regression[0]) if regression else None,
        "upgrade_loss_digest": digest(regression),
        "attempts": attempts,
        "maximal_safe_sets_on_replacement": maximal,
        "selected_policy": {
            "source_gate": old_passed,
            "replacement_gate": new_passed,
            "fallback_when_quarantined": "native",
            "lost": len(routed_losses),
            "first_loss": routed_losses[0] if routed_losses else None,
            "loss_digest": digest(routed_losses),
        },
        "retire_now": [] if regression or routed_losses else maximal,
    }
