# Coverage of the software results

The common roster is the 500 entries in mini-SWE-agent's public
per-instance file. The other submissions supply lists of resolved IDs
and two types of gap. They do not enumerate an attempted patch for every
ID. In the main analysis, an ID outside a submission's resolved list is
an unresolved outcome. That includes the four explicit gaps.

| Alternative | Listed as resolved | No generation | Missing log | Other IDs outside the resolved list |
| --- | ---: | ---: | ---: | ---: |
| SWE-agent | 333 | 0 | 0 | 167 |
| OpenHands | 352 | 0 | 1 | 147 |
| Moatless | 354 | 3 | 0 | 143 |

After an independent audit, we removed the flagged IDs from fitting and
evaluation, rebuilt the thresholds and trees, and reselected the best fixed
agent within each fold. We kept the reported primary result. This additional
analysis checks the effect of handling the gaps differently.

| Exclusions | Held-out projects | Learned | Fixed | Later tasks | Learned | Fixed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| None | 500 | 341 | 343 | 200 | 131 | 136 |
| One missing log | 499 | 340 | 342 | 200 | 130 | 136 |
| All four flags | 496 | 340 | 347 | 200 | 130 | 136 |

All four flagged issues fell before the date cutoff. Removing them changes
the fitted policy even though the later evaluation roster is unchanged.
This sensitivity does not treat every other unlisted ID as proof of a
completed run. It preserves the original interpretation of those entries.

Recompute the [published aggregate](../evidence/software/coverage.json)
with `python3 -B -m experiments.coverage --fetch`. Reuse the pinned
metadata cache with `python3 -B -m experiments.coverage`. No patches,
trajectories or benchmark test sources are required.
