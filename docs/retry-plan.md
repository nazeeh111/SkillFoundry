# When should an agent discard a first attempt?

The [software analysis](software-plan.md) has independent estimates of
implementation difficulty. This additional retrospective experiment uses
expert timings on different work. It asks if the resource use of a first
attempt identifies cases in which switching to another answer from the
same agent improves completion.

## Fixed design

Use only the HCAST metadata and grades in
[METR's Time Horizon 1.1 snapshot](https://github.com/METR/eval-analysis-public/blob/52cb829c7a2efb2d659285c4b1768d191d97f8d2/reports/time-horizon-1-1/data/raw/runs.jsonl).
We inspected the schema, coverage, time fields, model identifiers and human
baseline records before fixing this design. We have not compared agent
outcomes for this study. The earlier Time Horizon 1.0 archive has different
tasks and model records. Exclude it.

- Include **every** model with exactly four attempts on each of the 157
  HCAST tasks. This selects Claude Opus 4.5, Gemini 3 Pro, GPT-4o and o1.
  Keep each model separate. Require four distinct run IDs, no clones
  and one recorded scaffold and task version within each task and model.
  The model identifiers are supplied by the archive.
- Sort the 69 distinct task families by the raw SHA-256 of the UTF-8
  family name. Use the first 34 for fitting and the last 35 for scoring.
  This gives 66 and 91 tasks. All attempts and models for a task have
  the same role. This split tests family transfer. Run timestamps describe
  execution, and do not date the underlying problems.
- Each first attempt is equally likely. A retry discards it irrevocably
  and substitutes one uniformly chosen different attempt. Evaluate all
  twelve ordered pairs on each task. The first attempt's token count,
  elapsed seconds and tokens per second are the only available features.
  Tertiles use inclusive quantiles of the 264 training attempts. Values
  at either cut belong to the middle bin. Use at most two features,
  chosen by the existing decision tree with minimum leaf size 36 ordered
  pairs, equivalent to twelve distinct first attempts. Maximize the
  number correct and keep the first answer on a tie.
- Fit once per model. Commit every test decision for every model before
  looking up any test grade or using time weights. Never show the second
  attempt, task identity, subject, human effort or first grade to the
  selector. Use the archive's binary outcome. Keep all failed trials.
  Report the test counts for keeping, always replacing, replacing on
  the longest elapsed-time tercile and using the tree. Include an
  unattainable bound in which a grader picks any correct answer from
  the pair. No policy from this analysis can be installed.

## Exact comparison and costs

Every deployable rule has one original attempt and at most one replacement
with the same recorded model. The expected score of always replacing
or of replacing at random at the tree's overall frequency equals the
unchanged score by symmetry. The randomized control matches the expected
number of calls. Token use and time can differ. Report expected charges
for each rule and the total number of original runs, without converting
a missing or zero amount to a price. No model is run by this analysis.

If a task has `k` successful and `r` discarded first attempts, and `a` of
the discarded attempts succeeded, the improvement over keeping is
`(r*k - 4*a)/12`. Under the hypothesis that the four outcomes are
exchangeable given the task and the first-attempt measurements, `a` is
hypergeometric. Convolve these integer distributions independently
across tasks. Give the two-sided probability of an absolute contrast
at least as large as observed. This is a conditional diagnostic.
Server conditions or run order can violate exchangeability. Do not
claim significance across four independent studies.

## Human effort

Use the published `human_minutes` only where `human_source` is
`baseline`. There are 94 such tasks, 59 in the held-out families.
Exclude the 63 estimate-only tasks from timing summaries while keeping
them in the completion analysis. For a policy that hands off every
unresolved job for a fresh implementation, sum each task's human
baseline multiplied by the fraction of ordered pairs it leaves
unresolved. Keep the changes in task count and baseline workload separate.

As a check, recompute a second weight from the geometric mean of positive
elapsed times for successful human runs. Exclude missing or nonpositive
durations from this sensitivity measure only. Record the effective
denominator and agreement with the published times. The source may apply
filters that timestamps alone cannot reconstruct. Nobody in these data
timed review or correction of the selected agent outputs.

For learned minus unchanged completion, and unchanged minus learned
baseline workload as a share of all measured time, resample entire
test families 5,000 times with replacement and seed 1701. Keep only
families represented in the relevant denominator. Report percentile
intervals conditional on the fitted trees and the available attempts.
The twelve pairs reuse four attempts and are never twelve independent
observations.

See the [timing methodology](https://arxiv.org/abs/2503.14499v4),
[HCAST study](https://arxiv.org/abs/2503.17354v1) and
[1.1 changes](https://metr.org/blog/2026-01-29-time-horizon-1-1/).
Only aggregate results, instructions and source digests will be published.
No underlying task, trajectory, participant or per-run data is included.

## Decision commitment

From a fresh checkout, prepare the pinned source and commit the choices.

```sh
python3 -B -m unittest experiments.test_retry -v
python3 -B -m experiments.retry --fetch --seal-only
```

Before scoring, the SHA-256 of canonical JSON without a final newline
was `488cead5a06d75d3f899ae91845c3b09da0a9d01c8fa7582904d96ecceaa5531`.
This covers all four models, fitted thresholds, trees, first-attempt
identifiers and choices on all 91 held-out tasks. The private commitment
file stays in `work/human/`. The source snapshot has SHA-256
`609f904f4b6ae32129388da89d036e00bac511ad94223d2be1e58fc2b45b55cd`.

Run `python3 -B -m experiments.retry` against that same local directory
to reconstruct each selection, reject any disagreement and grade the
completed decisions. Repeating the command with a separate `--work`
directory and `--fetch` gives an independent copy.
