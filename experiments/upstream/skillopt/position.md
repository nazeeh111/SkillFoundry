# Does matching the question matter?

The primary LiveMath checkpoint transfer compares paired correctness using
the released SkillOpt grader. This additional check was designed during
inference, before opening the generated answers or scoring either arm.
We had seen token lengths and the upstream format. The check does not
change a rollout, the chosen checkpoint or the gate.

## What to measure

After all 284 calls finish, bind the complete local receipt table with a
single digest before scoring. Check the protocol, model and order against
the pinned original. Do not publish individual answers or problem keys.

1. Count answer positions in the 125 test predictions. Treat an invalid
   prediction as a separate symbol that never matches a valid key.
   Count how often the two conditions produce the same answer, change
   one valid answer to another, or move into or out of validity.
2. Compare each fixed set of predictions with the distribution obtained
   by randomly pairing it with the test keys. This keeps both marginal
   frequencies and the count of invalid responses fixed. Use the mean,
   central 95% range of counts and probability of at least the observed
   number of correct answers under uniform permutation.
3. Recheck the outcome pairs and the number of answers ending in the
   exact requested tag against the original report. Leave that report
   intact. An all-identical guess can have nonzero accuracy and a
   degenerate random-pairing distribution.

## Exact enumeration

Let `N` be the number of questions. For position `s`, let `a[s]` and
`b[s]` be its counts in the predictions and keys. In the matrix of
possible prediction-to-key matches, each position contributes a
disjoint rectangular block. The number of ways to force `k` matches
without reusing a prediction or key inside that block is
`choose(a[s], k) × choose(b[s], k) × k!`. Multiply the corresponding
polynomials over positions. If coefficient `R[k]` counts all ways to
force `k` matches, the number of permutations with exactly `j` matches
is the sum over `k ≥ j` of

```text
(-1)^(k-j) × choose(k, j) × R[k] × (N-k)!
```

This is binomial inversion. Each permutation with `m` actual matches
has been counted `choose(m, k)` times when choosing the forced matches.
Check that the resulting nonnegative counts sum to `N!` and that the
mean equals `sum(a[s] × b[s]) / N`. Test the calculation against literal
permutation on small examples.

This is a descriptive reference distribution. Questions can differ in
difficulty or answer-position frequencies. An association does not
establish reasoning ability. The paired comparison of checkpoint and
baseline remains the primary test.

## Reproduce

Use the [prepared environment](README.md) and the original working
directory. After all inference commands have exited, run

```sh
python3 -B -m experiments.upstream.skillopt.position --seal-only
python3 -B -m experiments.upstream.skillopt.replay score
python3 -B -m experiments.upstream.skillopt.position
```

The first command refuses a missing receipt and reads no benchmark
answer key. The last compares the current journal with the saved
commitment and writes `work/skillopt/position.json`. A journal includes
measured times. Fresh calls have their own commitment even if the
predicted labels match. The analysis needs no new inference. For an offline check, the public
report includes frequencies of the shuffled answer positions across all
125 keys. Together with each prediction histogram and observed number
correct they determine the entire permutation calculation. There are no
per-task records, key sequences, prompts or model answers in these data.
From a checkout of the release, `python3 -BS -m experiments.upstream.skillopt.audit`
recomputes the paired summaries and permutation results and checks the
recorded costs against the shard totals. It uses no private inputs.
