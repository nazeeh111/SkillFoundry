# Reproduce the experiments

Run from the repository root. Python 3.13 was used for the study. The
library itself supports Python 3.11 and newer. Only the optional upstream
adapters and new model calls need additional software. All relative state
paths below are in ignored directories.

## Check a public replay receipt

```sh
python3 -m skillfoundry verify --replay evidence/compact/replay.json
```

You can also pass the JSON object to `skillfoundry.verify_replay(receipt)`.
This comparison covers the default compact planner and seed 17. The verifier
creates a disposable library, rebuilds 96 calibration cases and runs the two
public jobs. The input is only a record to compare. No task from it is
executed. The verifier ignores `--state`, leaves a paused or rolled-back
library alone and rejects `--word-table`. To recheck a deployed package,
use [`verify --export`](api.md#the-packaged-selector) instead.

A successful result exits 0. Each case reports all successful configurations,
the minimum set, and the outcomes from keeping only subsets of the chosen
repair. `missing_dates` compares the output with the dated answer key.
Passing requires an exact operation, ordered entries and displayed value.
The unfamiliar job reaches the frozen selector before its outcome is graded.
The subset tables are fresh diagnostics, including details absent from the
historical receipt.

`canonical_receipt_sha256` identifies the JSON contents after canonical
serialization. Spacing and object order can vary. Types and array order
must match. The `reconstruction` fields describe the local run. They cannot
authenticate the submitted file or identify its original execution environment.
Malformed or inconsistent records exit 2 and report an error on stderr.
Check that you supplied a complete compact demo receipt from a matching
checkout before retrying. For claims across jobs, use the study checks below.

## No network or model required

For one command that checks a demonstration and regrades all four archived
report studies, run `python3 -B tools/verify.py --quick`. The complete
[offline verification](releasing.md#runtime-checks) also reconstructs all
the report studies and checks controls, packages and upgrades.

The individual commands let you choose which study to replay.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest experiments.test_replay -v
python3 -B -m experiments.reproduce compact
python3 -B -m experiments.reproduce qwen
```

The default runs use the recorded choices of the upstream optimizers. They
recompute the program score matrices, refit the diagnosis model, run every
held-out case, recompute the grades, and compare the complete ledger and
tables. The Qwen path looks up the frozen replies for exact public prompts.
A missing or modified response fails the check. For a faster regrade use
`--analyze-only`. That command checks commitments against the ledger and
recomputes the key summaries. It does not rerun an optimizer.

Each replay creates a separate SQLite journal in `work/`. Repeat a command
to resume a matching journal. Set `--out work/fresh-1` for a clean run. The
checkpoint includes the code fingerprint, seed, input digests and model.
A warm run reuses closed trials. Never overwrite a journal from a different
protocol.

## Execute the optimization code

Use Python 3.13 and Git. Fetching dependencies is separate from the experiment.
Read the linked upstream licenses. These commands retrieve pinned revisions,
check source digests, then run the actual bounded SkillOpt updates and GEPA
search over the same input grids.

```sh
python3 -B -m experiments.upstream.skillopt.adapter --fetch
python3 -I -B experiments/upstream/gepa/reproduce.py prepare --fetch
python3 -B -m experiments.reproduce compact --native
python3 -B -m experiments.reproduce qwen --native
```

The procedures here are deterministic adaptations. The model never generates
executable programs. A program selects a pair of probes for each symptom,
then either applies a lookup learned on prior cases or composes positive
probe responses. The latter was checked for every sign pattern against the
Harness² scheduler. There are twelve schedules and two fallback rules.
Leave-one-out fitting prevents a program from training on a row when
computing its own training score. A two-stage run spends twelve proposals
per optimizer, including its seed. The experiment logs rejected proposals,
parent indices, panel reads, admitted procedures and choices. The selected
indices are relative to each stage's listed subset.

- [SkillOpt](../experiments/upstream/skillopt/README.md) uses the upstream
  scheduler, text edit, scoring and strict validation gate. A training-only
  proposer chooses from the finite menu.
- [Harness²](../experiments/upstream/harness2/README.md) uses a data-only
  proposer and composition rule with two observations. Real scheduler checks,
  the demo and the separate routing subtask are reported individually.
- [DSPy and GEPA](../experiments/upstream/gepa/README.md) use the native
  search implementations. The matched proposer reviews training misses
  deterministically. Follow that guide to replay the original recorded calls
  and to install the optional DSPy dependencies.

These adaptations put selection policies on the same feedback and experience
budget. The upstream systems are more general. The table does not rank their
out-of-the-box performance.

## Generate new model replies

Build the [GGUF worker](executors.md#direct-gguf-inference) and set
`WEIGHTS` to the matching local model file. The recorded execution used a
single CPU thread. The worker rejects a different weight digest. See the
[worker sources and build records](../experiments/runtime/README.md)
for the cold and cached inference protocols and the [independent build](../experiments/runtime/README.md#independent-build-and-inference)
that reproduced all 232 replies.

```sh
mkdir -p work/new
python3 -B -m experiments.infer work/bin/sf-gguf "$WEIGHTS" --threads 1 \
  --state work/new/requests.sqlite3 --out work/new/responses.json
```

Use `--limit 3` to interrupt after three additional replies, then repeat
without the limit. Keep all runs in the same directory until the last
response is committed. The first appearance of each distinct public
question determines physical inference order. The planner receives only the
statistic request. Repeated prompts reuse the same reply. Every arm is
charged for all logical requests, including cache hits. Score only after
all required outputs are frozen. Different kernels and CPU architectures
can change greedy decoding. Wall time is also machine-dependent.

For a fresh study with new replies, use the pinned GEPA source directory in
`PYTHONPATH` as shown below. To run the small local model instead, omit
`--responses`. This command does not overwrite published evidence.

```sh
PYTHONPATH="$PWD/work/gepa/pinned/gepa/src" python3 -B -m experiments.study \
  --state work/new/study.sqlite3 --out work/new/study \
  --responses work/new/responses.json
python3 -B -m experiments.analyze work/new/study --out work/new/study/summary.json
python3 -B -m experiments.effort work/new/study --out work/new/study/effort.json
python3 -B -m experiments.sensitivity work/new/study --out work/new/study/secondary.json
python3 -B -m experiments.twins work/new/study --responses work/new/responses.json \
  --out work/new/study/twins.json
```

## Reading a run directory

| File | What to check |
| --- | --- |
| `manifest.json` | Source and model fingerprints, decision seals, sample sizes and lifetime limits |
| `experience.jsonl.gz` | Complete binary success vectors and probe signs for 48 training and 16 validation cases |
| `search.json` | Every strategy trial and optimizer stage, including unsuccessful procedures |
| `checks.json` | Independent wins, preserved controls, losses and quarantined policies |
| `audit.jsonl.gz` | One row per gate or evaluation job, with the predictions, reports, answer key and all counterfactual grades |
| `summary.json` | Counts by phase, primary paired intervals and hindsight bounds |
| `contrasts.json` | Paired differences for minimum repairs and correction work |
| `effort.json` | Independent grading and the alternative reading of two ambiguous requests |
| `twins.json` | Post hoc test using identical native outputs across different export faults |
| `secondary.json` | Uniform schedule average, extra strategy controls and a rejected or accepted refit |
| `upgrade.json` | Dependency counts, regressions and all 31 possible joint removals |

A `Record.passed` list contains integer masks. Bit positions in ascending
order mean guide, dialect, glossary, window and merge. Zero denotes the
unchanged agent. Compare `predictions[arm].artifact` to the corresponding
entry in `artifacts`. An empty success list means nothing in the two-edit
menu worked. When multiple changes succeed, take the smallest number of
set bits across the **whole** list. An additional edit may preserve success
without being necessary.

The independent assessor saw the 130 job inputs without the predictions
or answer keys. [Its reference implementation](../experiments/assess.py)
reads CSV pages directly. The edit proxy counts one replacement per wrong
operation or value, plus minimum insertions, deletions and replacements of
dated entries. It captures visible corrections, including rebuilding missing
rows. It cannot estimate time per edit or the time to audit an answer.
There were no human participants. We reran the two ambiguous “roll up”
requests with a mean in place of a sum and retained both readings.

## Version-tag transfer

Run the [frozen host example](panels.md#test-an-active-policy-on-unfamiliar-inputs)
on the public tag snapshots. The first command pauses just after the
first independent grade. The second resumes and checks the full receipt.

```sh
mkdir -p work/transfer-example
python3 -B -m examples.transfer work/transfer-example --audit --limit 73
python3 -B -m examples.transfer work/transfer-example --audit > work/transfer-example/result.json
cmp work/transfer-example/result.json evidence/tags/transfer.json
```

To test the independent parser with a smaller menu, run
`python3 -B -m experiments.retire_tags --check`. The
[retirement guide](retirement.md) explains the separate checks of each
workflow and of the actions chosen after fitting a new policy.

## External software outcomes

```sh
python3 -B -m experiments.software --fetch --out work/software.json
```

The first run downloads only metadata and result ledgers from the pinned
[SWE-bench archive](https://github.com/SWE-bench/experiments/tree/40f164d5b8f1d249bf95a6df8b74b577fd8e519d/evaluation/verified).
The script uses GitHub CLI when available or the public contents API. Omit
`--fetch` to rerun from the cache. Compare the result with the
[published aggregate](../evidence/software/aggregate.json). It excludes
patches, test content and trajectories.

Each fold holds out an entire project. The tree sees only the initial
mini-SWE-agent run's call count, reported cost and cost per call,
discretized by training-fold tertiles. No resolution label is available
at decision time. Reported totals include every input, including runs
without a logged success. The fixed comparison selects the best one
candidate on the other projects. The four checked submissions share a
reported model tag and one attempt. A sensitivity run includes a fifth
unchecked submission. Their original configurations and expenditures
differ. This is a retrospective routing check, separate from the
budget-matched experiment.

## Optional DSPy parity check

With the pinned [DSPy environment](../experiments/upstream/gepa/README.md)
prepared, run the following for each model. The adapter has no live model
fallback. It verifies every GEPA stage, including rejected mutations and
score lookup counts.

```sh
PYTHONPATH="$PWD/work/gepa/pinned/dspy:$PWD/work/gepa/pinned/gepa/src" \
  LITELLM_LOCAL_MODEL_COST_MAP=True DSPY_CACHEDIR="$PWD/work/dspy-cache" \
  python3 -B -m experiments.parity evidence/compact
```

## How much unresolved work remains?

```sh
python3 -B -m experiments.workload --fetch --out work/workload.json
python3 -B -m unittest experiments.test_workload -v
```

The [follow-up plan](software-plan.md) was committed before the analysis.
The script checks all 500 IDs and the four effort bands against three
fixed extracts of one public benchmark. It verifies the earlier project
decisions before using the ratings and freezes a second policy on the
earliest 300 records for a chronological evaluation of the next 200.
Its only inputs at prediction time are measurements of the first attempt.
The [aggregate](../evidence/software/workload.json) records all disagreements
between the learned and fixed policies, plus workload by duration band.

If every failed issue is handed off for a new implementation, the project
folds leave 159 issues for learned routing and 157 for fixed routing. Among
issues rated at least an hour, the counts are 30 and 34. The preferred
method therefore depends on how jobs in different bands are valued.
Chronologically, the learned router leaves 69 issues and the fixed router
64. Both leave 11 rated at least an hour. These are original estimates
of implementation difficulty. No one timed the review of the patches.

## A fresh attempt and independent human timings

Follow the [restart study](retry-results.md#reproduce) to repeat the
held-family analysis of 157 HCAST tasks from a pinned public metadata
file. It verifies the pre-scoring commitment, exact randomization test,
additional attempts, residual baseline durations and the post hoc
sensitivity to elapsed time. No task execution or new human study is required.

## Additional analyses

[The analysis plan](analysis.md) separates the learned choice of questions
from the learned choice of changes. Two additional files accompany each
study. `diagnosis.json` checks matched transcripts, the distribution of
paired outcomes and the six harder input combinations. `accounting.json`
rebuilds resource charges and component gates. It also gives the exact
distribution of correct or minimum repairs under new uniform diagnostic
assignments. `checks.json` grades each comparison policy in isolation.
The package library also checks every required component independently.
For example, the original letter-based Qwen selector passes its own check
but cannot be activated because the window component lacks a passing gate.

```sh
python3 -B -m unittest experiments.test_mechanisms -v
python3 -B -m experiments.reproduce qwen-first
```

The [interface checks](format-plan.md) use the same weights. The first
reuses the original 116 replies without any new inference. It accepts
the first answer letter even when later text disagrees. It is excluded
from the default CLI. The second uses a fixed system prompt with ordinary
names of statistics. To collect those responses with a local worker, run

```sh
python3 -B -u -m experiments.formats generate \
  --binary work/bin/sf-gguf --weights "$WEIGHTS" \
  --state work/new/words.sqlite3 --out work/new/words.json
```

Pass `--limit 3` to checkpoint the first three, then repeat without the
limit. The word experiment reuses only the system instructions between
requests. Each row includes logical input length even on a cache hit.

Replay the word condition and the 32-seed compact sensitivity check with

```sh
python3 -B -m experiments.reproduce qwen-words
python3 -B -m experiments.seeds --limit 1
python3 -B -m experiments.seeds
cmp work/seeds/summary.json evidence/seeds/summary.json
```

The seed runner first reconstructs seed 17 and checks 142 gate and
evaluation assignments for each of five policies against the main
record. Its journal then checkpoints each new seed before and after
grading. The [released series](../evidence/seeds/summary.json) contains
every seed, eligibility, pre-score digest and count. The calendar is
shared across all runs. Derivations and limitations are in the
[analysis notes](analysis.md).

The [additional Qwen export](../evidence/qwen-words/packages.json) has a
separate CLI verification and a [live inference example](executors.md#use-a-learned-policy-with-live-qwen-requests).
Only the one-word and compact selectors passed their full dependency
checks. A successful trial by a quarantined policy does not activate it.

## Explore the evidence offline

```sh
python3 -B -m experiments.inspector --out work/viewer/skillfoundry.html
```

Open the resulting local HTML file in a recent browser with gzip stream
support. It embeds its observations, reports and [font notices](../experiments/viewer/fonts/README.md).
It makes no network requests. Select a planner, a task block and a control.
The outcome groups filter the reports. The first disagreement opens
automatically. In the trial matrix, the diagonal holds single changes
and each cell below it tests a pair. Choose a cell to compare the exact
output with its independent reference. The disclosure below shows the
public CSV pages and every sign from the post-score audit.

To test the controls, add `--self-test --out work/viewer/check.html`
and open the new file. A successful check reports the count in the header
and console after exercising the four planners, 18 comparisons, all
16 interventions, task filters, empty search, paging and reading guide.
The self-test uses trusted local test code and the same public data.

## Ties and complete procedure search

Run `python3 -B -m experiments.ties --check` to replay all validation
maxima, the two combined 24-procedure panels and the sensitivity to
removing one validation job. The [selection rules](validation.md)
explain how ties can change test performance even when the reported
validation score is the same.

For the [stronger history comparison](history.md), run
`python3 -B -m experiments.history --check`. It checks when a pair first
became minimal, allows a neighborhood to select a previously redundant
pair and tests a second readout using the learned diagnostic transcript.

## Independent review checks

```sh
python3 -B -m experiments.constant --check
python3 -B -m experiments.coverage --fetch
cmp work/swe/coverage.json evidence/software/coverage.json
```

The first command checks constant interventions and probe pairs. See the
[comparison definitions](analysis.md#a-single-action-and-a-single-diagnostic-pair).
The second checks the [effect of four flagged archive gaps](software-sensitivity.md).
Missing success IDs count as unresolved in the original 500-issue roster.
The sensitivity analysis refits after omission. Use the same software
metadata cache without `--fetch` to run it offline.

## Choosing when to apply a coding skill

The [cross-project analysis](../experiments/upstream/gepa/transfer.md)
matches archived Claude Code runs, recovers AIME selection and checks
two conflicting ARC-AGI records from the separate optimize_anything
release. The commands need Git and Python, with network access only for
the initial fetch. No third-party code runs in this check.

## Replaying an earlier development snapshot

The original experiments used Python 3.13. Replaying the strict Qwen
selector on Python 3.11 exposed a last-bit difference in the three
probabilities of one window diagnostic. The counts were 0.05, 8.05
and 0.05. Python [changed floating-point summation in 3.12](https://docs.python.org/3/library/functions.html#sum).
The implementation uses [`math.fsum`](https://docs.python.org/3/library/math.html#math.fsum)
for normalization and other real-valued selector totals. Verification
continues to require exact equality.

This correction changes the code digest. Preserve any pre-release
journal and use its original checkout if an older result needs inspection.
For version 0.1.0 use a fresh library directory and a fresh replay path.
Never edit an old binding or copy its revocation record onto another
implementation. [The earlier snapshot](https://github.com/nazeeh111/SkillFoundry/tree/698fc8b45fc17b96b78041b2369ffae012c3016b/evidence)
retains the prior execution records.

We reran all four conditions with the pinned optimizers and refit all 32
calendar variants in separate journals. The decision records, optimizer
searches, trial outcomes, gates, logical costs, estimates and intervals
matched the earlier snapshot exactly. Differences were confined to
implementation fingerprints, provenance fields in the packages and hashes
that include those fields. We checked both Python 3.11 and 3.14 against
the original fitted selectors and regraded the original reports.
