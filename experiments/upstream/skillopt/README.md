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
The recorded run uses four disjoint streams. Add `--arm no_skill` or
`--arm checkpoint`, combined with `--shards 2 --shard 0` or
`--shards 2 --shard 1`. Start each combination once using the same
worker build. An arm or shard run deliberately stops before scoring.

```sh
python3 -B -m experiments.upstream.skillopt.replay score
```

The command writes `work/skillopt/summary.json`. Each arm's totals cover
both validation and test. Durations sum all worker calls, including
overlapping calls in separate streams. They exclude preparation, model
loading and scoring. Only the aggregate and checksums may be exported.
Different CPU kernels and model builds may change the generated answers.
