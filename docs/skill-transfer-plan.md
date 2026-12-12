# When should a coding agent use a learned skill?

This is a secondary reanalysis of the
[optimize_anything release](https://github.com/gepa-ai/optimize-anything-artifact/tree/58cdf89d856f2fbc174991b89076eccdcf68e4ca/acm_cais_artifact_evaluation).
We know the published margins, including a difference between the
[paper](https://arxiv.org/abs/2605.19633) and archive, and have inspected
file layouts and roster sizes. We fix these analyses before computing
the paired changes, durations or held-project policies. No new agent calls
are planned for this archive.

## Reconcile the runs

* Check both training runs' test vectors against their own totals.
  Do not assume vector order identifies tasks.
* Match the native and skills-enabled Claude Code runs by instance ID
  separately in each of the two projects and each model directory.
  Check coverage against the ID lists, duplicate IDs, saved summaries
  and agreement of source configurations. Use the saved test grade,
  including failures to produce patches. Report gains and losses, exact
  paired empirical bootstrap intervals and descriptive exact sign tests.
  Keep models separate since the same issues recur.
* For each pair of runs, compare sums of recorded seconds over the full
  roster and over the subset both solved. Report the denominator and the
  reduction relative to native. Check which contrasts, if any, agree
  with the paper. Duration has no direct interpretation as human effort.

## Hold out one project in each direction

Within each model, fit a binary choice on the other project's paired
grades. A policy can keep an initial patch or replace it with the result
of a second run using that project's own learned instructions. It cannot
inspect grades or the second attempt to decide. This asks whether the
**choice rule** transfers across repositories. The instructions themselves
are already specialized to the destination project.

Apply the existing decision tree (depth at most two, minimum eight cases
per child) to the native attempt's elapsed seconds, UTF-8 patch size and
number of changed lines. Count lines beginning with plus or minus,
excluding diff file headers. Split each input at training order statistics
with zero-based ranks floor(n/3) and floor(2n/3), sending ties to the lower
bucket. Maximize passes, breaking ties toward fewer changes to successful
cases. Store a hash of held decisions before grading. Compare against
keeping all, replacing all, the training-best constant and a random subset
with the exact same replacement count. Report the latter's expectation
and the best possible hindsight score. Include failures and regressions
without a deployment gate.

Every comparison inherits the original model calls. The archive has no
unchanged second draw, so the effects of a retry and of the skill cannot
be separated. This exploratory replay cannot establish causality,
equalize unreported token use or support generalization across a
population of projects from just two examples. Keep it separate from
the matched experiments and do not import any patches or skills.

As additional checks of this separate release, recover AIME validation
and test counts from the log and compare seed and selected ARC-AGI grades
on matched IDs wherever available. Inspect data only. Do not execute
generated agents, patches or serialized optimizer state.
