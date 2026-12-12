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
