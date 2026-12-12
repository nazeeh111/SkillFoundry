# Interpreting the sealed trials

Read the [original protocol](protocol.md) and [reproduction commands](reproduction.md)
first. The comparisons below use the same reports again. They are
exploratory analyses of mechanisms and sensitivity.

## What does learning select?

A diagnostic returns a sign. A decision rule uses the transcript to select
one final action set. Changing both at once obscures their contributions.
For each planner, compare four cells from the sealed decisions.

| Question rule | Compose positive signs | Use the learned decision rule |
| --- | --- | --- |
| Default by symptom | `fresh` | `fixed-probes` |
| Learned schedule | `targeted+h2` | `targeted` |

Check that the ordered questions and all observed signs are identical
within each row. Compare columns holding questions fixed, then rows
holding the decision rule fixed. The interaction is the difference in
the column effects, learned schedule minus default. The choice of
diagnostics can depend on the posterior even in the positive-sign column.
Thus this exercise changes the final mapping given a transcript.

The decomposition also cross-tabulates failed, successful nonminimum and
minimum repairs on the originally failed reports. It regenerates the export
changes for each of the 48 hard inputs. A change to the input can leave
the original output correct. A task generated with two simultaneous changes
need not require a two-component repair.

## Uncertainty about randomized questions

There are ten unordered pairs of distinct diagnostics. The posterior
updates for a fixed pair commute. For each job, count how many of the ten
result in success. Repeat for minimum repairs on baseline failures.
Summing these counts divided by ten gives the exact expected number under
a uniformly random pair per job. Convolve the corresponding independent
binary distributions to compute the central 95% of totals and the
probability that a new assignment would match or exceed the learned
policy. These quantities are conditional on the observed jobs and fitted
policy. They do not measure uncertainty about a new population.

For the latter question, the dated comparison resamples whole dates with
both stations together. Repeated requests, shared formats and serial
dependence may leave these intervals too narrow. The two planner families
also share inputs. They are separate comparisons.

## Sensitivity to the generator seed

The primary compact run used seed 17. Before running additional seeds,
fix a 32-seed check with the consecutive integers 0 through 31, including
17 as a replay control. Regenerate the statistic, quantity, wording,
exports and assignment order on the existing calendar for each seed.
Keep the compact model weights fixed. Fit the 24 strategy settings on
48 training and 16 validation records. Commit decisions on both 16-job
gates and all 110 dated test jobs before scoring those blocks. Every seed
uses the same limits and receives the same amount of feedback. Keep every
run, including failed gates.

Compare the learned selector with the uniform expectation for accuracy,
minimum repairs and the 48 harder reports. Also retain the sampled pair,
fixed-question rule, fresh search and nearest-history counts. For each
contrast report the mean, median, range and direction counts over 32
seeds. Reconstruct the primary decisions for seed 17 directly from the
published ledger. Calendar observations repeat across runs, so the
3,520 dated evaluations cannot be treated as independent measurements.
This check addresses sensitivity to generation choices within one
constructed environment. It adds no new language-model calls.

## A single action and a single diagnostic pair

The fixed-strategy arm keeps the hyperparameters constant while still
learning component frequencies and using diagnostics. The default-question
arm changes its pair according to the observed symptom. To isolate the
stronger restriction of a single policy-independent action or identical
questions on every job, run these additional post hoc controls.

```sh
python3 -B -m experiments.constant --check
```

The [control records](../evidence/constant/) keep the original policy
comparison sealed. All three controls use the earlier 16 validation
records, choose the first maximum at the original edit penalty, commit
all decisions and only then open the original grade vectors.

| Control | Search | Compact exact | Minimum repairs |
| --- | --- | ---: | ---: |
| Same action everywhere | All 16 configurations | 33 | 4 |
| Same two questions, default decoder | All 10 pairs | 70 | 37 |
| Same two questions, shared tuned decoder | 24 original strategies plus 10 pairs | 70 | 37 |

The first two controls fit within the original proposal cap. The third
has ten extra validation trials after reusing the selected decoder. This
conditional test uses the same experience but exceeds the primary search
allowance. On the word-based Qwen condition it selected the delimiter and
window questions and solved 99 reports. It must remain separate from
the equal-cap results.
