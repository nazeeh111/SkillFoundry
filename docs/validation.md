# How much does a validation win identify?

The primary comparison is already scored. The optimizer panels and
training results are public. This post hoc analysis asks whether a
stronger search within the procedure menu could change the comparison.
For example, ten of 24 conditional procedures attained the same best
validation utility on the compact planner. Use every such tie, including
ties between learning strategies.

## Selection rules

Keep the original 48 training cases and 16 validation cases. Use exactly
24 candidates per comparison, counting seeds, duplicates and rejected
procedures. In each arm choose one candidate once, using only past scores.
The following five searches are separate controls. Never choose between
them on the basis of evaluation scores.

1. All 24 exposed learning strategies of the diagnostic estimator.
2. All 24 conditional lookup procedures used by the bounded optimizers.
3. All 24 procedures with one-step positive-sign composition.
4. All twelve schedules with each of the two decision rules, keeping
   the unchanged agent as the fallback for each.
5. All twelve schedules with each rule and the empirical best action
   for the baseline symptom as the fallback.

Success has value 100, 94 or 88 for zero, one or two changes. Everything
else is zero. Work in integers to avoid breaking a tie through summation
order. Keep the first maximum in menu order. In the last two controls,
visit the conditional then the composed rule at each schedule. Check a
second tie rule for procedural controls, preferring larger leave-one-out
training utility before using menu order. It uses the search matrix
already computed by the optimizers. No additional agent feedback is
available.

## What to report

Replay the 16 validation jobs and check their scores against the sealed
search records. Remove each validation case in turn, holding training
fixed, and count changes of the selected index. A different index can
still make the same decisions. For each full-data tie, commit every
decision before opening the original audit grades. Check the deployed
choice, hard combinations, smallest repairs, gate, logical costs and
independent jobs. Count the distinct ordered sequences of selected
changes and show the full range and uniform average among ties. A
post-score range is a sensitivity diagnostic. Its top end is unavailable
to the learner.

All five arms use the original limits. They can make up to two diagnostic
observations and one final decision per task. Each draws on the same
96-job history, including the two withheld qualification panels. Exact
search is feasible only because the procedure menu is small. Counting
the same procedure several times across separate controls creates no
additional evidence about transfer.

## Findings

The [four rechecks](../evidence/validation/) include every tied maximum
and the validation shortfall of each original optimizer and cascade.
With the first maximum as the rule, the following numbers count correct
reports out of 110. Parentheses give the range across equally rewarded
candidates when these give different totals.

| Search of 24 candidates | Compact | Qwen strict | First letter | One word |
| --- | ---: | ---: | ---: | ---: |
| Diagnostic estimator | 65 | 21 | 46 (40–46) | 91 |
| Conditional lookup | 62 (62–70) | 17 | 39 (39–44) | 73 |
| Compose positive signs | 55 | 24 | 40 | 72 |
| Both rules, unchanged fallback | 62 (62–66) | 24 | 40 | 73 |
| Both rules, symptom prior | 55 | 24 | 40 | 73 |

Twenty-nine of the 32 original optimizer choices reached a best full-menu
validation reward. On compact reports, the SkillOpt → GEPA cascade with
composition trailed its full menu by 0.64 utility units. For one-word
Qwen, GEPA and SkillOpt → GEPA each trailed by 0.18 units on the
conditional panel. The cascades split the proposal allowance between
stages, so they could not inspect all 24 distinct candidates. These
comparisons are against the fixed procedure menu only.

All ten best compact lookup procedures passed their policy-level checks.
Their selected actions differed, with 62–70 correct reports, 29–37
minimum repairs and 8–16 hard completions. The chronological total
averaged 64.2. Choosing among ties by leave-one-out training reward still
gave 62. The two best compact estimator settings made exactly the same
choices and both found 54 minimum repairs. The leave-one-out rule changed
the first-letter lookup result from 39 to 42. Across all menus, removing
one validation record changed the winner index on zero to four of the
16 omissions. The deletion check holds fitting data fixed.

A passing policy-level check is only one admission requirement. The library
also requires all component dependencies to pass independently. The
second-stage analysis cannot promote a policy. The selected primary
decisions were verified against the existing ledger.

```sh
python3 -B -m unittest experiments.test_ties -v
python3 -B -m experiments.ties --check
```
