# Removing repository instructions after switching executors

The [earlier coding replay](../experiments/upstream/gepa/transfer.md)
matched native and assisted grades within each model family. We know
those margins. This follow-up fixes the checks before joining outcomes
across families. It uses the two Claude Code configurations as a model
replacement, without assuming the more capable configuration must improve
every issue or that it was run later. There is one archived run in each
cell. Do not pool the repositories for a retirement decision. Each skill
belongs to a specific codebase.

## Which workflows must survive?

Match the issue IDs across all four cells within each repository. Require
the same source configuration, archived instructions and evaluator fields
as the earlier replay. For each case consider both an unassisted request
and a request with instructions. Count losses and gains on each transition.

1. Change Haiku to Sonnet with the workflow fixed. Reject a blanket
   recommendation if any earlier success is lost.
2. On Sonnet, map assisted requests to native execution. Count how often
   that removal breaks a successful workflow. Check also how many
   original Haiku successes would be lost after both changes.
3. Require at least one original case on which instructions changed a
   failure to a pass. For a candidate to pass this finite screen, require
   no losses in either step. Keep an exception separate if the switch
   regresses a different request from the one broken by removal.

## Check actual choices too

The previous replay fit one policy on the other project per family. Apply
the original tree and its original thresholds to new native diagnostics,
then try the independently fitted Sonnet tree. For each option compare
selected successes with the previous Haiku tree and with running Sonnet
once without the skill. Also check the earlier post-hoc rule that retries
only empty patches. Report observed losses, not only net totals.

After retirement the workflow keeps the first native attempt. A second
unassisted draw is unavailable. A pass would justify a fresh withdrawal
trial with the old skill absent. One saved evaluation per cell cannot
certify future behavior, exclude grader errors or establish a causal
model effect. No user configuration is changed.

## Result

The [saved paired checks](../evidence/upstream/gepa/upgrade.json) use
[the same source archive](../experiments/upstream/gepa/transfer.md).
After the initial fetch in that guide, run

```sh
python3 -BS -m experiments.upstream.gepa.upgrade --check
python3 -BS -m unittest experiments.test_archived -v
```

| Check | Bleve | Jinja |
| --- | ---: | ---: |
| Distinct issues | 58 | 66 |
| Original assisted wins over native / losses | 12 / 0 | 4 / 1 |
| Native wins / losses after switching models | 10 / 1 | 4 / 0 |
| Assisted wins / losses after switching models | 0 / 0 | 1 / 0 |
| Successes lost on removal after switching | 3 | 0 |
| Passes with original tree on new model | 58 | 66 |
| Passes with refitted tree on new model | 55 | 66 |
| Passes after dropping all retries | 55 | 66 |
| Candidate for a fresh withdrawal trial | No | Yes |

**Bleve.** Native successes increased from 46 to 55, but the gain
conceals one earlier success that failed. That issue was also among the
three that would lose a successful assisted result on withdrawal.
The original tree now requests 24 retries and preserves all 58
successes. The refitted policy uses none, losing three. Switching and
removing the skill together would regress four original workflow requests
on three distinct issues. Averages would miss this veto.

**Sensitivity to execution timeouts.** The original comparison includes
all attempts. Inspecting failures after independent review identified
one Haiku and two Sonnet timeouts on three distinct native Bleve requests.
All were reported as 1,800-second timeouts. Dropping the two Sonnet
pairs removes the native switch loss. The assisted time reduction falls
from 47.3% to 35.4% on the remaining 56 issues. Omitting the Haiku
timeout from the Haiku comparison reduces its apparent saving from 24.4%
to 9.1% on 57 issues. Even on the 55 issues without any recorded timeout,
one workflow still fails on withdrawal. We held the trees and their
thresholds fixed for this check. Timeouts count in real use and are not
evidence that the model proposed an incorrect patch.

**Jinja.** All 66 native and all 66 assisted requests passed on the
replacement. The original tree requests 17 retries and the refitted tree
23. Neither improved on the first attempt. Keeping only that attempt
preserved both the forced workflows and selected answers in this archive.
The empty-patch policy also passed on both projects with three retries
on Bleve and none on Jinja. Before changing a real deployment, verify
the implementation with the dependency absent on a new set of issues.
