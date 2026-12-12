# Can a fresh attempt reduce the work left for people?

[Design before scoring](retry-plan.md) · [Selection commitment](https://github.com/nazeeh111/SkillFoundry/commit/0f27d8415e5f61b1cdaf96b27b1483955c5132b7) · [Aggregates](../evidence/human/retry.json) · [Timing sensitivity](../evidence/human/elapsed.json)

## Completed tasks and replacement costs

The only possible intervention is throwing away the first attempt and
using a different attempt by the same agent. There is no grader at the
time of choice. The four model settings are separate experiments on the
same tasks. We used the recorded binary grade and all four attempts on each
of 157 tasks, totaling 2,512 runs from [METR's evaluation archive](https://github.com/METR/eval-analysis-public/tree/52cb829c7a2efb2d659285c4b1768d191d97f8d2).
No task content or archived code was executed.

The training families supplied 264 attempts per model. Each row below
averages over twelve possible orderings of two different attempts for each of
91 held-out tasks. Fractions are expectations. The third column replaces
the first attempt when it exceeds the top training cut for elapsed time.
The upper bound uses a grader to choose between answers. It is unavailable
in deployment.

| Recorded setting | Keep first | Longest third | Learned retries | Bound | Rescued | Broken successes | Extra attempts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 4.5 | 72.00 | 71.67 | 72.08 | 74.00 | 1.50 | 1.42 | 59.75 |
| Gemini 3 Pro | 69.75 | 69.75 | 69.67 | 74.17 | 1.50 | 1.58 | 46.00 |
| GPT-4o | 23.50 | 23.42 | 25.00 | 31.17 | 4.00 | 2.50 | 51.75 |
| o1 | 51.50 | 50.92 | 51.67 | 57.50 | 3.50 | 3.33 | 42.75 |

Every first attempt appears three times. Replacing all answers or a
random fraction therefore gives the same expected score as keeping the
first answer. To match the tree's expected number of calls, replace
each initial answer independently with the tree's overall retry frequency.

On GPT-4o, learned retries increased completion by 1.65 percentage points
with a family bootstrap interval of [0.37, 3.16]. The others changed by
at most 0.19 points. The exact within-task permutation probabilities are
0.0292 for GPT-4o and 1 for the other three. The four comparisons share tasks.
The GPT-4o result does not survive a four-test Bonferroni correction.
Even in that setting the tree used 64.55 million recorded tokens on
average, compared with 56.37 million for the matched random rule and
35.93 million for keeping the first answer. Each of the four archive
slices has zero in every generation-cost field. This does not establish
free inference. Expected tokens and elapsed seconds for all policies
are in the aggregate.

## Measured baseline workload

The 59 held-out tasks with measured human baselines span 24 families.
Their published durations total 4,400.46 minutes. We use the
[original methodology](https://arxiv.org/abs/2503.14499v4), in which a
task's baseline represents the duration of a successful independent
implementation. All remaining failures are handed off to a person in
this scenario. These durations cannot tell us how much time a reviewer
would need to check a correct answer or repair a partial one.

| Setting | Minutes left, keep | Minutes left, learned | Reduction as % of all 4,400 minutes | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Claude Opus 4.5 | 1,371.05 | 1,249.98 | 2.75 | [0.00, 8.67] |
| Gemini 3 Pro | 1,926.90 | 1,885.59 | 0.94 | [0.00, 2.22] |
| GPT-4o | 3,984.70 | 3,968.10 | 0.38 | [−0.30, 1.58] |
| o1 | 3,096.38 | 3,042.95 | 1.21 | [−2.04, 5.53] |

Even the largest apparent reduction is fragile. On the full 91-task
test, the Claude tree increased expected success on just one task,
decreased it on one and tied on 89. Each of the four workload intervals
includes zero.

Across all 94 tasks with measured baselines the archive contains 399 human
attempts. There are four nonpositive timestamp differences, three on
successes. Recomputing geometric means from 286 successful positive
durations covers 93 tasks, including all 59 timed test tasks. The median
absolute relative difference from the published times is 2.09%. Only
62 of 93 agree within 5%. Using those recomputed times changes the
four estimated reductions to 2.77%, 0.94%, 0.36% and 1.23%, respectively.
We preserve the disagreement. Raw timestamps cannot establish active
work duration or recover the original curation decisions.

## Sensitivity to elapsed time

One recorded model setting, o1, has wall-clock intervals exceeding one
day on 203 of the 364 held-out runs. No other selected setting does.
Elapsed time may reflect infrastructure delays. We therefore refit each
tree using just the first attempt's token count, dropping elapsed time
and tokens per second together. This check was added after viewing
the primary results. It uses the same split and changes no primary choice.

| Setting | Token-only completions | Change vs keeping, percentage points | 95% interval |
| --- | ---: | ---: | ---: |
| Claude Opus 4.5 | 71.75 | −0.27 | [−1.28, 0.50] |
| Gemini 3 Pro | 68.67 | −1.19 | [−2.81, 0.10] |
| GPT-4o | 22.92 | −0.64 | [−1.72, 0.41] |
| o1 | 53.00 | +1.65 | [0.47, 2.90] |

The apparent winner changes with the available measurements. No policy
from this experiment has a deployment gate or a release manifest.

## What an archived success means

The primary outcome is METR's `score_binarized`. Some HCAST tasks
have a [task-specific success threshold on a continuous score](https://arxiv.org/abs/2503.17354v1).
A passing run need not receive the maximum score. The following
[additional check](../evidence/human/credit.json) holds all policy
decisions fixed, including the training cutoffs and the answers replaced.
The test runs contain 128 binary successes below 1 out of 867 binary
successes. The last column reports the change in the mean continuous
score on a scale from 0 to 1.

| Model setting | Below 1 among binary successes | Binary gain, pp | Gain at 0.99, pp | Gain at 1, pp | Continuous change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Claude Opus 4.5 | 55 / 288 | +0.09 | +0.09 | −0.18 | +0.0010 |
| Gemini 3 Pro | 46 / 279 | −0.09 | +0.18 | 0.00 | −0.0021 |
| GPT-4o | 1 / 94 | +1.65 | +1.74 | +1.74 | +0.0165 |
| o1 | 26 / 206 | +0.18 | +0.27 | +0.27 | +0.0016 |

At exactly 1, the weighted changes for Claude and Gemini become zero.
At 0.99 they remain 121.06 and 41.31 minutes. The GPT-4o and o1 changes
remain 16.60 and 53.43 minutes at both alternative thresholds. These
checks reuse the published weights. The weights do not estimate time
to attain a score of 1. Among all human and agent runs in this extract,
11 of the 59 timed test tasks have no score of 1. Of 216 positive-duration
human successes on the timed test jobs, 19 also scored below 1.

Four held-out tasks have different task versions across model settings.
None is in the timed subgroup. Within a model and task, all four runs
have the same recorded version and scaffold. Human-run versions are
absent. Task IDs link work across these sources, without confirming
identical versions for the human and agent implementations.

## Reproduce

```sh
python3 -B -m unittest experiments.test_retry experiments.test_credit -v
python3 -B -m experiments.retry --fetch --seal-only
python3 -B -m experiments.retry
python3 -B -m experiments.elapsed
python3 -B -m experiments.credit
cmp work/human/credit.json evidence/human/credit.json
cmp work/human/retry.json evidence/human/retry.json
cmp work/human/elapsed.json evidence/human/elapsed.json
```

The [reader](../experiments/retry.py) checks the source and original
decision digests. The second run checks every choice before opening
any test grade. Only the first download needs network access.
