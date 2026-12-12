# Learning on a different agent

The weekly report is an executable reference domain. For another system,
start with a finite menu of reviewed configurations. You supply the runner,
the independent grader and the diagnostics. Each diagnostic returns a
negative, unchanged or positive behavioral contrast. Score the complete
calibration panel before fitting a policy. No text within a task is
interpreted as a program.

## From closed trials to a new decision

```python
from skillfoundry.active import Observation, certify_policy, induce

# Column zero leaves the agent unchanged. Columns one and two are reviewed alternatives.
past = [
    Observation("a", (1, 0), (False, True, False)),
    Observation("b", (0, 1), (False, False, True)),
    Observation("c", (0, 0), (True, False, False)),
]
policy = induce(past, depth=2, sizes=(0, 1, 1))
gate = certify_policy(
    policy, [row.uid for row in past],
    [Observation("d", (1, 0), (False, True, False))],
    [Observation("e", (0, 0), (True, False, False))],
)
assert gate["passed"]
diagnostics = (0, 1)
index, observations = policy.select(diagnostics.__getitem__)
assert index == 2
```

In use, replace the tuple lookup with an operator-owned, read-only probe
and route the returned index through the original menu. Keep a new combination
local until you have separately checked its scope and dependencies. Retrain
only on completed trials. Use disjoint IDs, inputs and generators for transfer
and controls. The helper rejects overlapping IDs. It cannot detect two
different IDs assigned to a duplicated real-world task.

The tree uses exact finite-horizon search with a stopping option, a minimum
leaf size and an optional cost per question. It can notice two diagnostics
that have no value individually. A missing branch uses its parent's best
configuration. At most twelve observations, 128 configurations and depth four
are supported. This is a small decision problem. The number of subproblems
grows rapidly with depth. The [software experiment](../experiments/software.py)
uses this API with public outcomes for entire agent configurations.

## The packaged selector

The [weekly selector](../skillfoundry/learn.py) is a different estimator.
It learns the probability that each component is needed, conditional on a
baseline symptom, and the reliability of that component's diagnostic. Use
`fit` on two disjoint sets of scored `Record` instances, or use `Library.train`
to run the public calibration protocol. A failed component blocks the whole dependent selector. The process never
removes a component to improve its own gate score. The main comparison permits two
probes and two edits. New pairs are temporary compositions of tested atoms.

```python
from skillfoundry import Library
from skillfoundry.demo import unfamiliar

with Library("work/project-state") as library:
    library.train()
    packages = library.active()
    assert library.verify(packages)["verified"]
    print(library.run(unfamiliar().job)["change"])
    library.rollback("merge")
    assert "selector" not in library.active()
```

The library is bound to its source, protocol, model and seed. Do not share a
state directory across versions. To verify an exported bundle on another
machine, train with the matching version and run `skillfoundry verify --export
packages.json`. This recomputes the trials, rejected edits and checks. The
JSON is inspected as data. There is no installation hook or arbitrary check
command. The rollback record survives resume. Verification compares exports against
the active packages only. A missing identity or revocation record stops the
run. Pre-release stores from the first development commit are incompatible
and remain untouched. To reproduce an earlier active
set, use the earlier source revision and a separate state directory.

## When a model changes

`skillfoundry upgrade` evaluates compact v1 and compact v2 over the same
workflow/fixture grid. Version two has a larger fixed vocabulary. The
procedure tests deletion of every nonempty subset across all successful
replacement workflows. A candidate component must have a witnessed
dependency on the original system. Even if a removal looks safe on the new
model, a prior workflow broken by the model change blocks retirement.
The report makes recommendations and does not remove any files.
