# When retrying an empty patch is enough

We followed the [cross-project analysis plan](../../../docs/skill-transfer-plan.md)
on the separate [optimize_anything study](https://arxiv.org/abs/2605.19633v1),
sections 5.1, 5.3 and 5.4. Its [archived evaluations](https://github.com/gepa-ai/optimize-anything-artifact/tree/58cdf89d856f2fbc174991b89076eccdcf68e4ca/acm_cais_artifact_evaluation)
let us check whether the choice to use a skill transfers. These saved
agent runs have different costs from the matched reporting experiment.
We made no new paid calls, executed no submitted patches and did not
load any optimizer state.

## Reproduce

Run in a checkout with Python 3.11+ and Git. The fetch needs network
access and an empty destination. The subsequent check reads only allowlisted
blobs from the pinned Git objects. It needs neither a working tree of
the upstream project nor a running model. Use Git with support for
`GIT_NO_LAZY_FETCH` or disconnect after preparing the inputs.

```sh
repo=work/opt-any/upstream
git init -q "$repo"
git -C "$repo" remote add origin https://github.com/gepa-ai/optimize-anything-artifact.git
git -C "$repo" fetch --depth=1 --no-tags --filter=blob:limit=1048576 origin 58cdf89d856f2fbc174991b89076eccdcf68e4ca
python3 -BS -m experiments.upstream.gepa.archived --check
python3 -BS -m unittest experiments.test_archived -v
```

Omit `--check` to print the [aggregate results](../../../evidence/upstream/gepa/transfer.json).
They bind the selected contents, rosters and decisions by SHA-256.
The [reader](archived.py) checks the full saved summary against every
JSONL record, ordered coverage against sorted ID lists, skill text after
trimming outer whitespace, and source configuration equality. Each
project uses identical test IDs across the four saved evaluations. The
directory names identify the Claude Code model families. The copied source
configuration describes **training**. The saved summaries do not independently
identify the serving model revision.

## Results of adding instructions

The two upstream GPT-5-mini training experiments each specify a nominal
cap of 300 metric calls. Their separate 100-item test vectors sum to
19 and 85 passes for Bleve and 38 and 59 for Jinja, respectively. They
lack task IDs. If the cases agree within each pair, those margins allow
66–81 and 21–59 recoveries. We do not pair those vectors by position.

The smaller Claude Code rosters are distinct from the 100-item strata.
The released [loader](https://github.com/gepa-ai/optimize-anything-artifact/blob/58cdf89d856f2fbc174991b89076eccdcf68e4ca/acm_cais_artifact_evaluation/domains/gskill/gskill/evaluate/claude_code.py)
excludes empty problem statements. Timing ends before patch verification.
Here are the results using the stored test grade and all matched IDs.
Intervals are exact empirical paired bootstrap percentiles for percentage
point changes. They describe task resampling within one model and project.
The last columns give the reduction in recorded seconds over the whole
roster and then over only tasks both runs solved.

| Repository and model | Native | Skill | Gains / losses | Change in points [95%] | All | Both solved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Bleve Haiku | 46/58 | 58/58 | 12 / 0 | +20.7 [10.3, 31.0] | 24.4% | 4.4% |
| Jinja Haiku | 62/66 | 65/66 | 4 / 1 | +4.5 [−1.5, 12.1] | 33.4% | 34.4% |
| Bleve Sonnet | 55/58 | 58/58 | 3 / 0 | +5.2 [0.0, 12.1] | 47.3% | 33.7% |
| Jinja Sonnet | 66/66 | 66/66 | 0 / 0 | 0.0 [0.0, 0.0] | 22.3% | 22.3% |

The paper's 98.3% for Bleve Haiku would be 57/58. The saved run
and artifact guide give 58/58. We cannot identify the reason. The
47% time reduction agrees with Bleve Sonnet on all 58 tasks. Conditioning
on joint success changes the comparison population. Zero empirical
variation at ceiling cannot establish zero future risk.

## Could the other repository predict when to retry?

We first spend the native run on every issue. The tree sees only the
native duration, patch length and changed-line count. It can replace
the patch with a second run using the destination repository's own skill.
The training-best constant selects either every replacement or none.
A uniform random subset spends exactly as many retries as the tree.
Its expected pass count equals the native total plus the retry fraction
times the difference between the two saved pass totals.

| Held out | Tree passes | Retries | Extra seconds | Constant passes | Random expectation | Empty-only passes / retries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Bleve Haiku | 58 | 27 | 3,358 | 58 | 51.59 | 58 / 12 |
| Jinja Haiku | 66 | 17 | 2,021 | 65 | 62.77 | 66 / 4 |
| Bleve Sonnet | 55 | 0 | 0 | 55 | 55.00 | 58 / 3 |
| Jinja Sonnet | 66 | 23 | 5,077 | 66 | 66.00 | 66 / 0 |

**Post-hoc diagnostic.** Across 496 executions, all 476 nonempty
patches received a pass, and all 20 empty ones failed. A rule that
replaces only the empty patches reached the hindsight ceiling with
16 Haiku and three Sonnet retries. The learned rule used 44 and 23
respectively and missed three possible Sonnet recoveries after training
on a project with no native failures. This diagnostic was added after
inspecting the records. Every passing test transcript is 5,000 characters
long, the released truncation limit. We verified the archived grade
fields. We cannot independently reconstruct the entire test outcome from
these fragments. There is no unchanged second run to separate the value
of a retry from the value of the instructions. Model groups share issues
and cannot be pooled as independent observations.

## Two other results from this release

The [log reader](trajectories.py) reconstructs 45 seed AIME grades,
33 proposal decisions including 24 rejections, and nine new validation
vectors. Candidate six from iteration 18 wins at 26/45 versus 21/45
with eight improvements and three regressions. The two logged 30-item
test evaluations recover 14/30 and 18/30. These totals permit four to
sixteen recoveries. The asynchronous progress lines provide no reliable
pairing. This is a different experiment from the five-repeat AIME result
in the [earlier GEPA paper](README.md).

The ARC-AGI test log reports 130/400 to 358/400 at $26.65 and $57.82.
The first seed record ends partway through a Unicode marker. Separating
records by ID recovers the following intact record. The 399 directly
matched results go from 129 to 357 passes with 230 gains and two losses.
The missing seed result must be a pass if the total is right. It then
ties the selected agent on that problem. The 400 selected rows sum to
$57.8166 at printed precision. The readable seed rows sum to $26.6328.

The nearby JSON test file covers only 80 of the same IDs. It reports
34 to 73 passes and zero in its cost fields. It disagrees with the log
on 29 of 79 readable seed results and 11 of 80 selected results.
It cannot fill the missing log entry. We report the two sources
separately and leave their relationship unresolved.
