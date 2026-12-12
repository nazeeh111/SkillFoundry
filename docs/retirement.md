# Checking a retirement with the old handler absent

The [upgrade comparison](../evidence/tags/upgrade.json) identifies a
candidate removal by remapping known workflows. This follow-up tests
whether the remaining implementation can still do the work. In particular,
a diagnostic can use the very tool a policy proposes to retire.

```sh
python3 -B -m experiments.retire_tags --check
python3 -B -m unittest experiments.test_retire_tags -v
```

## What changes

The original tag parser recognizes three numeric fields. A skill can
strip a leading `v`. A tool can switch from alphabetical to numeric
ordering. The replacement accepts the prefix itself. A [standalone
version](../examples/reduced.py) implements that grammar and includes
only the ordering choice and the diagnostic that compares the two orders.
It imports no SkillFoundry code. The check places just this file in
an empty directory and runs Python in isolated mode without site packages.
It receives the tag lists on standard input. This is a dependency check.
Python's isolated mode does not provide a security sandbox.

The experiment rebuilds the smaller panel from the same four training,
three transfer and two regression fixtures. It fits the new decision
tree, requires independent activation and checks that the original
recommendation is unchanged. The 12 public project catalogs are outside
all three panels. The catalogs were used previously in the [transfer
check](panels.md#what-the-public-tags-show). They are a regression set
for this follow-up. Their results are known.

## What passes

The [withdrawal receipt](../evidence/tags/withdrawal.json) compares three
systems on exactly the same inputs. It retains all original workflow
requests and records each policy's chosen action. Decisions and all
forced outputs are committed before grading the public jobs. Removing a
component maps multiple old workflows to the same remaining action.
There are 48 original requests and only 24 distinct requests for the
smaller runtime.

| System | Successful workflow requests | Successful selected answers |
| --- | ---: | ---: |
| Original | 31 / 48 | 12 / 12 |
| Replacement with both changes available | 40 / 48 | 12 / 12 |
| Replacement without prefix handling as a separate skill | 40 / 48 | 12 / 12 |

No formerly successful request failed during either change. Removing
numeric ordering as well loses eight successes across CPython, Requests,
scikit-learn and SciPy. Two tests introduce separate faults. An incorrect
diagnostic in one catalog breaks selected work while preserving the
whole forced grid. A broken alternative output leaves every selected
answer correct but regresses a dependent workflow. Both block confirmation.

For a real upgrade, keep the old deployment intact, test the reduced
implementation in isolation and include any diagnostic, tool, context
or fallback path that uses the retiring behavior. Rebuild and requalify
the policy with the smaller menu. Check every previously successful
workflow and the actual selection path. This experiment qualifies only
the tested version task. It removes no user files or installed skills.

## Switching coding agents

The [cross-model screen](coding-upgrade.md) considers removing each
repository's instructions after a switch from Haiku to Sonnet. The Jinja
history supports testing withdrawal on fresh issues. Bleve still needs
the instructions on three issues, and the model switch itself loses a
native success. These statements concern the archived evaluations.
