# External routing and human effort

The original [project holdout](../experiments/software.py) is complete. Its
aggregate results are known. This follow-up fixes the evaluation before
joining decisions to effort annotations. All choices are retrospective.

## Questions

1. When a new project's issues are held out, which workloads remain for a
   human under the native, best fixed and learned routing policies?
2. Does the same rule transfer forward in the archive when the older 300
   issues provide the only feedback?

Use the four checked submissions in the original study with one attempt
and the same reported model version. Match every identifier against at
least two snapshots of the [Verified metadata](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/viewer/default/test).
Require full coverage and agreement on all 500 difficulty labels. Reject
a mismatch before computing results. Project folds must reproduce the
previously recorded hashes, actions and grades.

For the chronological check, split by the dataset's creation timestamp at
2021-07-01 UTC, without dividing a day. Use the first 300 items for fitting
and the following 200 for one sealed evaluation. Keep the previously used
tertile encoding, minimum leaf size 12, depth two and three possible
diagnostics from an initial run. Do not use difficulty, issue text, project
identity, date or correctness as predictors. Order ties by identifier.
Freeze all assignments before scoring. This is a second split of the same
archive with known aggregate outcomes. It cannot rule out exposure to the
problems in model training.

## Work left for people

[Three independent annotations per issue](https://openai.com/index/introducing-swe-bench-verified/)
estimate the time for an experienced engineer to implement a solution.
Use the published majority or median category. For every method, count
unresolved issues in each band and cumulative counts above each boundary.
Test dominance across the four thresholds, including all unresolved
issues. A policy reduces this burden for every strictly increasing positive
band weighting if no tail increases and at least one decreases. Report
both favorable and unfavorable differences. For the learned minus fixed
comparison, resample projects jointly across methods, 5,000 draws with
seed 893. Retain the serially ordered holdout intact during fitting.

This scenario hands every unresolved issue to a person from scratch and
assumes a resolved issue needs no additional implementation. Reported task
difficulty does not measure minutes spent reviewing an agent's output,
repairing a partial patch or checking an accepted solution. Do not impute
times to open-ended categories. The underlying archive has
[known limitations](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/),
including possible contamination and disagreements between tests and
task requirements. There are no participant measurements for the agent
interactions in this release.
