# Working with the evidence archive

`scores.csv` is a flat table of counts by planner, task block and procedure.
It contains 532 rows from the four reporting conditions. The raw records
and decisions are under `evidence/`. Use `SOURCE.txt` in the archive for
the exact source revision. The complete
[reproduction guide](https://github.com/nazeeh111/SkillFoundry/blob/v0.1.0/docs/reproduction.md)
covers the offline replay and optional upstream runs.

Each condition has the same 130 held-out report tasks. Use `chronological`
for the first 110 and `independent` for the additional 20. `all` includes
both sets. The chronological total is the sum of `recovery`, `reuse`,
`retention` and `hard`. Never sum the component rows with their totals.

| Quantity | Meaning |
| --- | --- |
| `correct` / `n` | Exact complete reports divided by jobs in the block |
| `repaired` / `failed_natively` | Successful fixes among originally failed jobs |
| `minimal_repairs` | Fixes reaching the smallest observed number of changes |
| `joint_repaired` / `joint_only` | Repairs when the smallest solution needs a pair |
| `lost` | Originally correct reports broken by the policy |
| `unsolvable` | No solution in the finite intervention grid |
| `cell_edits` | Visible corrections needed, including operation and value |
| `changes` | Total components applied across selected actions |
| `probes`, `routes`, `tokens` | Logical diagnostic observations, planner requests and tokens |

A zero denominator means the rate is undefined. The compact classifier
does not consume language-model tokens. `accounting.json` describes
prior charges, measurement of actual calls and component checks.
`audit.jsonl.gz` contains both pre-evaluation gates and the held-out jobs.
The graded ledger is research evidence. Never use a published holdout as
new training data and describe its results as an independent test.

Under `tags/`, `transfer.json` records the original tag policy on
12 public catalogs. The follow-up `withdrawal.json` compares full and
reduced implementations across 48 original workflow requests.
The `validation/` folder contains the sensitivity to equally rewarded
procedures. No held-out performance was used to break validation ties.
The `human/` folder covers the independent archived baseline timings
and the post hoc refit without elapsed time.

The separate software and upstream folders contain public aggregates.
In `upstream/gepa/`, `transfer.json` reproduces the second archived GEPA
study and `upgrade.json` checks forced and selected workflows after the
model switch. The direct coding runs share issues across model families.
In `upstream/skillopt/`, `closure.json` identifies the complete ungraded
response table, `campaign.json` counts completed calls through three
restarts, `summary.json` contains the paired scores and `position.json`
contains shuffled label frequencies and exact permutation results.
The underlying math prompts and answers stay outside the release.
These studies use different units and budgets. See the
[estimation assumptions](https://github.com/nazeeh111/SkillFoundry/blob/v0.1.0/docs/software-plan.md)
for the limits of comparisons involving estimated human effort.
