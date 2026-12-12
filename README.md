# SkillFoundry

**Which change would have fixed an agent's last mistake?**

SkillFoundry learns which diagnostic questions to ask, picks a small intervention
and tests whether it transfers to new work. The base model stays fixed. You
can inspect the full experiment, including the changes that failed.

[Bring your own agent](docs/panels.md) · [Python API](docs/api.md) · [Codex and GGUF](docs/executors.md) · [Reproduce the studies](docs/reproduction.md)

## Replay a failure in one command

From a clean checkout, use Python 3.11 or newer. The offline path needs no
dependencies, account, model download or service.

```sh
git clone https://github.com/nazeeh111/SkillFoundry.git
cd SkillFoundry
python3 -m skillfoundry replay
```

A weekly report arrives empty. The column uses an unfamiliar station code
and the readings span two pages. Neither a glossary nor a page merge works
alone. Of 16 configurations, only `glossary+merge` recovers the weekly sum
of **25.50**. The frozen policy then encounters a four-day maximum request
with different readings. The same repair returns **20.50**.

Look for `"pass": true` and compare the [full receipt](evidence/compact/replay.json).
That example proves a particular repair. The complete study asks how often
the selector makes the right choice.

## What transferred?

On the compact planner, learned questions found **more minimum repairs but
completed fewer reports** than random questions. The decoder, available
experience and two-question allowance were the same.

| Compact planner | Learned questions | Random questions |
| --- | ---: | ---: |
| Correct reports across 110 dated jobs | 65 | 72 |
| Smallest repairs among 99 original failures | 54 | 40 |
| Successful repairs when two changes were necessary | 14 / 52 | 22 / 52 |
| Harder reports with new combinations of input changes | 16 / 48 | 24 / 48 |

Across [32 generations of the same calendar](evidence/seeds/summary.json),
learned questions found more minimum repairs than the average of all ten
question pairs in 31 runs. They solved fewer hard jobs in 30 runs. For
strict Qwen3 0.6B both schedules solved 21 of 110 reports. A separate
word-based prompt with examples raised those counts to 91 and 89.
The evidence does not establish a general advantage in completion.

[Paired intervals and costs](evidence/compact/accounting.json) · [Analysis notes](docs/analysis.md) · [Independent workload estimates](docs/software-plan.md)

## Inspect the evidence

```sh
python3 -m experiments.inspector --out work/trials.html
```

Open the file locally in a recent browser. Select a planner, task block
and comparison. Choose an outcome group to inspect a disagreement. Each
cell in the lower triangle opens an actual two-change report beside its
reference. The diagonal tests individual changes. All data and fonts
are embedded.

[![Offline trial viewer. Two policies disagree on a report that requires both a field glossary and a page merge.](docs/viewer.png)](docs/reproduction.md#explore-the-evidence-offline)

## Use the library

```python
import json
from pathlib import Path
from skillfoundry import Job, Library

job = Job.load(json.loads(Path("examples/report.json").read_text()))
with Library("work/weekly") as library:
    library.train()
    library.verify()
    print(library.run(job)["after"]["value"])
```

The reference agent can change a **skill** for reading statistical idioms,
a **tool** for parsing CSV dialects, **memory** of field aliases, the
**context** window and **orchestration** across pages. It also chooses
a **learning strategy** on an earlier validation block. The host fixes the
available actions, grading code, permissions and search budget.

```sh
python3 -m skillfoundry --state work/demo train --limit 5
python3 -m skillfoundry --state work/demo train
python3 -m skillfoundry --state work/demo run examples/report.json --explain
python3 -m skillfoundry --state work/demo library
python3 -m skillfoundry --state work/demo trials
python3 -m skillfoundry --state work/demo verify --export evidence/compact/packages.json
python3 -m skillfoundry --state work/demo rollback glossary
```

Each completed case is durable. A package needs a win on independent
transfer work and no lost successes on the transfer or regression panels.
A failed dependency blocks the selector. Rollback disables its consumers
and survives restart. A user job never enters the training store.

### For another agent

Use [the host interface](docs/panels.md) to collect scored trials or bring
an existing panel. Keep your runner, diagnostics and grader in your own
process. The system learns a small decision tree over reviewed actions and
verifies each reachable intervention. The [version-tag example](examples/collection.py)
demonstrates collection, delayed scoring and promotion.

[Test an active policy on unfamiliar inputs](docs/panels.md#test-an-active-policy-on-unfamiliar-inputs)
with the same callbacks. In a replay of 1,796 real version tags, the
tree fixed all seven failed catalogs. Applying both changes to every
catalog also worked. The [receipt](evidence/tags/transfer.json) shows
which three needed both and where the policy made a redundant edit.

Use `python3 -m skillfoundry upgrade` to test the compact replacement model.
For your own catalog, run `python3 -m skillfoundry panel upgrade BEFORE.json AFTER.json`.
The audit covers joint removals, dependent workflows and changes in routing.
A [separate removal test](docs/retirement.md) runs the remaining
parser and diagnostic alone. None of these commands deletes anything.

### With Codex or a local language model

The [Codex skill](integrations/codex/skillfoundry) exchanges bound,
typed requests. The [local worker](docs/executors.md#direct-gguf-inference)
runs pinned Qwen weights without a provider. A [live learned-policy example](docs/executors.md#use-a-learned-policy-with-live-qwen-requests)
starts from an empty report and recovers **22.10**. The repository contains
no weights or credentials.

## Research scope

The study records 19 procedures, including fixed rules, fresh search, history
retrieval and bounded optimizer combinations. All held-out choices are
sealed before grading. The matched experiments use a finite procedure menu.
[Exhaustive validation checks](docs/validation.md) expose tied procedures
that behave differently in use. Separate upstream checks document what could be recomputed, replayed or
run locally, together with discrepancies and unavailable original runs.

- [SkillOpt](experiments/upstream/skillopt/README.md) covers validation-gated edits and checkpoint transfer.
- [Harness²](experiments/upstream/harness2/README.md) covers scheduler behavior, task discovery and routing.
- [DSPy and GEPA](experiments/upstream/gepa/README.md) cover recorded optimizations and published result tables.
- [Software routing](evidence/software/workload.json) uses 500 archived issues and independent human estimates of implementation difficulty. Actual human review time was not measured. The [coverage analysis](docs/software-sensitivity.md) tests four missing records.
- [Retry decisions](docs/retry-results.md) use 2,512 archived attempts across four fixed model settings. The work left on 59 timed tasks uses independent human baselines. All four workload intervals include zero improvement.

Run `python3 -m unittest discover -s tests -v` for the library checks.
See [reproduction](docs/reproduction.md) for offline regrading and native
optimizer runs. Read the [trust boundary](SECURITY.md) before adapting
the system. [MIT](LICENSE) covers the original code. Separate notices
cover [public weather data](skillfoundry/data/README.md) and [fonts](experiments/viewer/fonts/README.md).
