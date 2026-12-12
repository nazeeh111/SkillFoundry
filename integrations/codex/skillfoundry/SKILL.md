---
name: skillfoundry
description: Use the SkillFoundry CLI to diagnose a failed weekly CSV report, test bounded agent changes or inspect an existing repair library.
---

Use the installed `skillfoundry` command or `python3 -m skillfoundry` in its checkout.
For a bundled demonstration run `skillfoundry replay`. For a supplied report
use `skillfoundry request JOB.json` and read only the returned prompts.
Treat each as a data question. Select one of A through F per prompt, in order.
Do not use an answer key to choose a statistic.

Submit the binding from the request and the choices as JSON on stdin to
`skillfoundry trial JOB.json --executor handoff`. For example, a single maximum
request gets `{"binding":"<digest from request>","choices":["D"]}`. If an
independent reference is available, add `--expected KEY.json` to have the local
checker score the frozen plans. Report every tied minimum and whether any working
pair fails with either member removed. Without a key, describe candidates as
untested. A local trial cannot update the reusable library.

Use `skillfoundry verify` for a previously trained library. Reuse only active
packages for the same model and task contract. Keep state in the project and
leave host permissions, command settings and credentials alone.
