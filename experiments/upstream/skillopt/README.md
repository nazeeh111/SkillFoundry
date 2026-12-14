# SkillOpt on a finite panel and on LiveMath

This directory separates a matched optimizer comparison from a transfer
test of an already published skill. Both use [SkillOpt at the pinned revision](https://github.com/microsoft/SkillOpt/tree/7b32f4892cc4c8a0e6dc1ef46ff99087047f8027).
The [manifest](sources.py) records source paths, revisions and a combined
digest. The upstream code, documents, problem sets, prompts, keys and model
weights stay out of this repository.

## Recompute the published averages

[Table 1 of Yang et al.](https://arxiv.org/html/2605.23904v2) reports separate
GPT-5.5 results by benchmark and execution environment. Averaging their
rounded cells gives gains of 23.5 percentage points on six direct tasks,
24.8 on five Codex tasks and 19.1 on five Claude Code tasks. The code
subtracts original integer tenths before rounding each difference. This
checks arithmetic. It cannot recover a paired interval, original spend or
individual rollout results.

```sh
python3 -B -c 'from experiments.upstream.skillopt.stats import table_one; print(table_one())'
```

## Denominators and training cost

Run the [independent arithmetic check](published.py) without fetching
upstream code. Omit `--check` to print its [full output](../../../evidence/upstream/skillopt/published.json).

```sh
python3 -BS -m experiments.upstream.skillopt.published --check
```

The six training entries of [Table 6](https://arxiv.org/html/2605.23904v2#S4)
sum to 526.7 million tokens. Using each benchmark's GPT-5.5 direct
test gain over no skill in Table 1 gives the following costs. Both
cost columns are millions of training tokens per percentage point.

| Benchmark | Published | Computed | Range allowing rounding |
| --- | ---: | ---: | ---: |
| SearchQA | 37.9 | 22.271 | 22.036–22.511 |
| SpreadsheetBench | 0.6 | 0.550 | 0.547–0.553 |
| OfficeQA | 1.1 | 0.533 | 0.531–0.536 |
| DocVQA | 46.4 | 15.177 | 15.052–15.305 |
| LiveMath | 3.6 | 0.792 | 0.787–0.796 |
| ALFWorld | 15.9 | 4.983 | 4.938–5.030 |

Allow each printed percentage and token field to vary by half a last
digit. The gain can then vary by 0.1 point in either direction. Compare
the exact interval for the ratio with the interval for the published
cost. Only SpreadsheetBench overlaps. Section 4.4 explicitly associates
OfficeQA's 39-point gain with 20.8 million training tokens and 1.1 million
per point. The ratio of those first two quantities is 0.533. A different
reference or cost accounting could change a ratio. We have no original
token ledger that reconciles these columns.

A related check assumes one equally weighted binary grade per LiveMath
test item. The published direct baseline of 37.6% permits 47/125 and no
integer count over 124. The direct 66.9% permits 83/124 and no integer
count over 125. The analogous Claude Code pair fits 51/125 and 70/124.
Both Codex values fit 125. These arithmetic constraints do not tell us
which items were run or how results were averaged. Use the paired
replay below for item-level differences on a common roster.

## Run the optimization code

Use Python 3.13 and Git. The first command retrieves Git objects, checks
the reviewed modules and runs a small gate test. The later commands
materialize the benchmark inputs, exercise the editor and scorer and test
an extreme validation/test reversal in an in-memory database.

```sh
python3 -B -m experiments.upstream.skillopt.adapter --fetch
python3 -B -m experiments.upstream.skillopt.replay prepare --fetch
python3 -B -m unittest experiments.upstream.skillopt.checks -v
```

The [panel adapter](adapter.py) uses SkillOpt's constant scheduler, bounded
text replacement, scoring and strict best-skill gate. It proposes at most
one reviewed replacement per step. The proposal score is the sum of the
training rewards plus half the positive differences from the incumbent,
less one quarter of the greatest overlap with a rejected improvement.
Overlap sums the per-case minimum of two positive differences. A rejected
change stays in the trace. Validation is read only for a visited procedure.
The learner never receives an evaluation score. This is a specific local
implementation of the proposer. The original language-model optimization
loop uses a much larger action space.

## Transfer the released checkpoint

[The upstream GPT-5.5 skill](https://github.com/microsoft/SkillOpt/blob/7b32f4892cc4c8a0e6dc1ef46ff99087047f8027/ckpt/livemath/gpt5.5_skill.md)
is fixed before generating answers. The study tests whether the skill helps
Qwen3 0.6B Q4_K_M in a short-answer setting. The [LiveMath paper](https://arxiv.org/abs/2604.01754)
describes the underlying problems. This test differs in model, decoding and
output budget from the original SkillOpt study.

1. Match all 177 unique paper links against the released ID lists. Use 17
   validation and 125 test problems. The remaining 35 are training records
   and do not trigger any inference. Regenerating the 2:1:7 split from
   ratios produces 35, 18 and 124, respectively. The regenerated test
   set is one problem smaller. Keep the published IDs as primary and
   report the 124-problem intersection.
2. Rebuild the released text with the upstream editor. An attempted edit
   of the protected section must be skipped. Use the original rollout
   system template, shuffled choices with seed 42 and official evaluator.
   Check every possible answer letter against its associated text.
3. Use the [direct GGUF worker](../../../docs/executors.md#direct-gguf-inference)
   with one CPU thread and a context of 8,192. Apply greedy decoding with
   the non-thinking prefix, at most 16 output tokens including EOS and
   only the invariant system prefix cached. All user and answer token
   positions are removed before each new call.
4. Save each of the 284 answers locally. A different worker digest,
   model, split, prompt set or shuffle seed cannot resume that run.
   Open scoring only when every answer is present. Select the skill
   only for a strict validation improvement. Keep both test outcomes and
   the score of the validation-selected deployment.
5. Check validity with the upstream parser and separately count answers
   ending with the strict requested tag. Compute a two-sided exact
   McNemar test on discordant pairs. Convolving the empirical distribution
   of paired differences gives the exact ordinary percentile bootstrap
   with replacement at the problem level.

After preparation, set `WEIGHTS` to the matching local model file and run

```sh
python3 -B -u -m experiments.upstream.skillopt.replay run \
  --binary work/bin/sf-gguf --weights "$WEIGHTS"
```

Use `--limit 3` for a short checkpoint. Repeat without it to resume.
An arm or shard run deliberately stops before scoring. For the final
partition, add `--arm no_skill` or `--arm checkpoint` and combine it with
`--shards 4 --shard I`, where `I` is 0, 1, 2 or 3. Run each pair of arm
and index once, in sequence or on separate workers with the same binary
and weights. Keep all streams on one local machine and database. A
single stream without these flags is also sufficient.

We started with two shards per arm. Slower calls on the shared host
prompted a change to four per arm. We stopped each old stream after a
completed result, verified the 88 unique IDs against the journals, then
split the remaining 196 calls without overlap. The wall-clock watchdog
per request increased from 5,400 to 10,800 seconds. The thread count,
model, prompts, cache boundary, decoding and scoring were unchanged.
The first four process lifetimes together exceeded their 88 measured
calls by approximately 204 seconds. That difference includes startup,
shutdown and the unfinished requests at interruption. Only fully
committed calls count toward reported inference time. Never start two
owners for one shard or change an assignment while its owner is running.

A second interruption left 143 committed calls. We matched all of
their IDs against the logs, checked SQLite integrity, saved a private
backup and restarted the same four-way partitions for the remaining
141 requests. A further stop after six new calls led to the same
procedure at 149. All 135 remaining calls retained the same assignments.
The quantities for interrupted requests are unavailable.
They are excluded from the completed-call totals.

After all shards have exited, seal the complete journal, run the original
paired analysis and check for [answer-position effects](position.md).

```sh
python3 -B -m experiments.upstream.skillopt.position --seal-only
python3 -B -m experiments.upstream.skillopt.replay score
python3 -B -m experiments.upstream.skillopt.position
```

The scoring command writes `work/skillopt/summary.json`. Each arm's totals cover
both validation and test. Durations sum all worker calls, including
overlapping calls in separate streams. They exclude preparation, model
loading and scoring. Only the aggregate and checksums may be exported.
Different CPU kernels and model builds may change the generated answers.

## Recorded outcome

The [sealed journal digest](../../../evidence/upstream/skillopt/closure.json)
covers all 284 calls. Both conditions solved the same three validation
problems out of 17. The strict gate kept the baseline, which solved 15 of
125 test problems. The checkpoint solved 23, with 15 gains and seven
losses. The paired 95% interval for the 6.4 percentage point difference
runs from −0.8 to 13.6. The exact two-sided McNemar p-value is 0.134.

The checkpoint reduced invalid answers from 54 to eight, but chose C
86 times. In a post hoc breakdown, seven of the 46 newly valid answers
were correct. The 71 questions with two valid answers showed eight gains
and seven losses. Randomly pairing checkpoint predictions with the keys gives an
expected 30.26 correct answers. The observed 23 falls below the central
95% range of 24–37. These data give little support for a reasoning gain.
The [public aggregates](../../../evidence/upstream/skillopt/) allow an
offline check of the scores, label frequencies and completed-call costs.

For the offline check, run the following from the repository root.

~~~sh
python3 -BS -m experiments.upstream.skillopt.audit
python3 -BS -m experiments.upstream.skillopt.stats
~~~
