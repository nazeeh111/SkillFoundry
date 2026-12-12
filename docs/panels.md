# Learn from another agent's trials

A **panel** records what the same agent did on the same input under all
the permitted changes. The host runs the work, owns its grader and decides
which implementations an identifier refers to. SkillFoundry learns a small
decision tree and returns requests for diagnostics or identifiers to try.
It never runs a command from the panel.

## Example with version tags

In the repository root, generate the labeled history and test the policy.

```sh
mkdir -p work
python3 -m examples.releases > work/tags.json
python3 -m skillfoundry --state work/tags panel fit work/tags.json
python3 -m skillfoundry --state work/tags panel activate work/tags.json
python3 -m skillfoundry --state work/tags panel verify work/tags.json
```

Try a new input, `["v5.8.4", "v5.12.1"]`. The digest below is SHA-256 of
its canonical JSON. The first call requests `tagged`. The second requests
`ordering`. Only supply answers actually observed by the host.

```sh
case_id=98aa187a42f78eda8be869f771cb8a0bdd988ea71ebd09c9eea722a19d2f31c4
python3 -m skillfoundry --state work/tags panel next work/tags.json "$case_id"
python3 -m skillfoundry --state work/tags panel next work/tags.json "$case_id" --answer tagged=1
python3 -m skillfoundry --state work/tags panel next work/tags.json "$case_id" --answer tagged=1 --answer ordering=1
```

The last response proposes `strip-prefix` and `numeric-order`. This example
uses three nonnegative integer components, with no prerelease or build
suffixes. The [host implementation](../examples/releases.py) shows the
diagnostics. The second test compares numeric and lexical choices after
normalization. It performs work itself. Neither test calls the grader.

| Configuration | Output |
| --- | --- |
| Original parser | No accepted tag |
| Remove the prefix | 5.8.4 |
| Numeric ordering | No accepted tag |
| Both edits | **5.12.1** |

To revoke this policy use `python3 -m skillfoundry --state work/tags panel
rollback work/tags.json`. Another `activate` cannot overwrite a revoked policy.
Use a new project state directory for a new experiment.

## Input contract

Generate the input with the same reviewed host that produced the observations.
The example generator is executable documentation of the exact schema.

| Field | Meaning |
| --- | --- |
| `scope` | A lowercase identifier for the task and applicability contract |
| `model`, `checker` | SHA-256 identifiers for the fixed agent and independent grading procedure |
| `actions` | Ordered array of 1–12 changes, each with `id`, `kind`, `sha256`, and `requires` |
| `probes` | Ordered, distinct names for up to 12 signed diagnostics |
| `cases` | Ordered rows containing `input`, `phase`, `signs`, and `scores` |

Use lowercase slug identifiers, at most 48 characters. A change has kind
`skill`, `tool`, `memory`, `context`, `orchestration` or `strategy`.
Dependencies must precede the action in the array. Include every
dependency in the two-change limit. Use a fixed digest for each reviewed
host artifact and never infer a file path from a returned name.

Each row's `input` is a unique SHA-256. Use disjoint input blocks in time
order, first `train`, then `transfer`, then `regression`. The `signs` map must
have exactly one integer in {-1, 0, 1} per probe. The `scores` map contains
a Boolean for `native`, every permitted singleton and every dependency-closed
pair in declaration order. Join pair names with `+`. An absent observation
cannot be treated as a failed trial. The host must ensure the same model,
feedback controls and budget across variants. A digest does not prove
that the host actually performed a run.

## Selection and activation

The tree optimizes the number of solved training cases first and minimizes
the number of edits on those solutions second. It can choose the second
diagnostic after seeing the first result. When a branch has never been
observed, it falls back to the parent decision. The complete tree is frozen
before checking transfer. Even its non-native fallback choices require
minimum-size transfer witnesses. Any loss of a previously correct output in
either check block, or an empty set of passing controls, blocks activation.

`fit` returns a proposal and all check results. `activate` stores a passing
package locally. `verify` recomputes the decision tree and gate from the
original evidence. `next` validates that same package and replays a prefix
of zero, one or two responses. Keep a separate record for each task.
Check that the model, checker, scope and implementation bytes still match
before applying a proposal. The library is local trusted state. It cannot
defend against a host that replaces both a package and all its evidence.

## Collect a history with the Python API

Use three operator-owned callbacks. Each callback receives an opaque input
digest. The executor resolves it to the real job and returns a SHA-256
digest of the finished artifact. Keep the artifact in an owner-controlled
store. The diagnostic returns a sign. The grader receives only the input
and artifact digests. It must return an actual Boolean. Any digest included
in a panel can reveal the identity of a guessable document. Keep sensitive
experiments private.

```python
from examples.collection import inputs
from skillfoundry import Panel, PanelStore, collect

catalog, cases, callbacks = inputs()
state = "work/calibration"
collect(state, catalog, cases, **callbacks, limit=5)
history = collect(state, catalog, cases, **callbacks)
policy = Panel(history)
store = PanelStore("work/deployment", policy)
assert store.activate()["checks"]["passed"]
```

Replace the [example host](../examples/collection.py) with your own
implementations of `execute(uid, changes)`, `observe(uid, question)`
and `grade(uid, artifact)`. Each row of `cases` is a phase and a unique
input digest in time order. A journal stores the digest of the catalog and
cohort, output digests, signs, a commitment and scores. All tasks and all
allowed changes finish before the first grader call. Duplicate artifacts
on the same task share one grade. A paused call returns `None` until all
required records exist. Keep callbacks idempotent. A crash during execution
before a commit can repeat that call. Use a single owner per directory.

## Test an upgrade

This example uses two deterministic executors. The second handles the
prefix itself. Both use the same jobs, action definitions, checker and
diagnostics. Only the native implementation changes.

```sh
mkdir -p work
python3 -m examples.collection work/before --limit 5
python3 -m examples.collection work/before > work/before.json
python3 -m examples.collection work/after --upgraded > work/after.json
python3 -m skillfoundry panel upgrade work/before.json work/after.json
```

The [saved comparison](../evidence/tags/upgrade.json) checks nine tasks under
four workflows each. Prefix stripping became redundant. Removing numeric
sorting loses eight successful workflows. A prerequisite removal also
disables every dependent action. The checker evaluates every distinct set
of disabled actions, requires evidence of earlier need and vetoes all
recommendations if the model update itself regresses. Alternatives in
`retire_now` are maximal sets. Combining separate options can break work.
This command never modifies a deployment. Recheck with your actual agent
before retiring anything outside the tested panel.

The deployment policy can make only two changes per task. An additional
dependency that cannot fit this limit causes the catalog check to fail.
Pin changes, model and grader truthfully. The program cannot determine
whether separately named services use different weights.

## Inspect a previous failure

The history contains a release whose tag prefix hid a version ordering
mistake. Both individual edits failed. Inspect the complete grid with

```sh
python3 -m skillfoundry panel explain evidence/tags/old.json \
  e5964fd8982c8389a98006212e5b8e749923328dae39ef6ae8a99a1dd88abbc2
```

`Panel.explain` accepts only IDs of completed trials. A null minimum size
means no available configuration worked. Zero means the original worked.
A pair appears in `joint_only` when each component was tested alone and
failed. If the host requires the components together, the result appears
in `dependency_constrained` instead. Only `PanelStore.next` issues proposals
for fresh work. Revoked stores cannot issue proposals or reactivate.

The check and rollback arguments in a manifest accept the history on
standard input. Supply `--state` before `panel` when using a nondefault
directory. Treat command arrays as documentation and invoke the trusted
CLI yourself. Never run strings read from an imported manifest.

When testing an upgrade, also check `selected_policy`. The comparison
runs each independently fitted selector on its own model's signs. If a
selector failed its gate, the comparison uses the unchanged model. Any
previously correct case lost through rerouting vetoes retirement, even
when every forced workflow remains correct. After changing the catalog,
use a new journal and repeat independent checks before activation.
