# Can retrieval recover a new minimum pair?

## Why add a stronger history comparison?

In the original study, retrieval copies the first minimum repair of
the nearest previously solvable task. On 40 of the 48 hard compact
jobs, a pair was necessary. None of those pairs was minimal on any of
the earlier 158 jobs. Every one had nevertheless solved an earlier
failure as a redundant edit. Copying the nearest minimum cannot
output a pair outside its observed support.

The hard-case audit and primary scores are already known. The following
controls were specified before evaluating the stronger retrieval rules.
They use only the earlier experience for fitting. The original decisions
are unchanged.

## A broader use of the same trials

Consider all 16 admissible configurations, including ones that worked
but were larger than necessary on a training job. Ask the same two
questions as the original retrieval rule. Retain its exact similarity
measure and its restriction to solvable training tasks. It sums a symptom
match, two sign matches and the Jaccard similarity of request words.
Sort decreasingly by similarity with training order breaking ties.

For each configuration sum its known rewards on the first k neighbors.
Use 100 for a correct native output, 94 for a correct single edit, 88 for
a correct pair and zero for any failure. The winner maximizes this sum
and prefers fewer changes, then menu order. This lets a pair accumulate
support across neighbors whose minimum changes differ. For k of one
and uniform weighting, verify that the resulting action reproduces
original retrieval on every validation, gate and evaluation job.

Compare two controls against the original 19 procedures.

- **Tuned retrieval** uses the original default questions. Score the
  neighborhoods 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 24 and 48 with equal
  weights, then with reciprocal rank. Use all available solvable jobs
  if k is larger than their number. Select the first maximum on the
  16 validation tasks. The two sets together consume the original
  24-proposal allowance.
- **Retrieval on the learned transcript** keeps the original targeted
  selector's questions and answers. Use the integer square root of the
  number of solvable training cases for k and uniform weights. Fit no
  additional settings after the original 24 strategy trials. Check that
  every ordered question and answer matches the learned policy.

Each arm gets up to two observations, the original history, a single
final decision per job and the same transfer and regression checks.
Commit all choices before joining the original grades. Report the dated
jobs, harder combinations, gate results, recovery, minimum repairs,
preserved successes and paired date intervals. Mark any change from
the reference transcript or resource limit as a failed check.

## Identifying novelty

For each hard job whose smallest solution requires two changes, count
three things separately. Did any one of its minimum pairs occur as an
earlier minimum? Did one of those pairs solve an earlier native failure
at any size? Were both components of some minimum pair separately
observed as single-change minima? Use the 48 training jobs, the 64 jobs
including validation, the 96 jobs including gates, and all 158 earlier
dated jobs as separate reference sets. The latter two are audit sets.
No outcomes from either are used in fitting.
