# Reusable policies for SkillFoundry 0.1.0

Use the Python wheel of the same version or check out the commit in
`SOURCE.txt` when using the policy archive. Verify the release checksums
before opening the bundle. The policy files are data. There are no
installation hooks. In the extracted folder, use an empty state directory
for each model.

## Compact planner

```sh
skillfoundry --state work/compact train
skillfoundry --state work/compact verify --export evidence/compact/packages.json
skillfoundry --state work/compact library
skillfoundry --state work/compact trials
```

The library reconstructs each package from the bundled public observations
and reruns the independent checks. To run your own report,
use `skillfoundry --state work/compact run YOUR_JOB.json`.
To revoke a component together with every consumer, run
`skillfoundry --state work/compact rollback glossary`. A subsequent
`train` on that directory keeps the revocation in place. The original
export is expected to fail verification after revocation.

## Qwen word planner

```sh
record=evidence/qwen-words/responses.json
skillfoundry --state work/words --word-table "$record" train
skillfoundry --state work/words --word-table "$record" verify \
  --export evidence/qwen-words/packages.json
```

Only this content-pinned table is accepted. A new question requires a
trusted local worker and matching model file. See the
[executor guide](https://github.com/nazeeh111/SkillFoundry/blob/v0.1.0/docs/executors.md).
The separate strict-letter condition failed a required component check
and has no deployable selector in this bundle.

## Version-tag policy

```sh
skillfoundry --state work/tags panel activate evidence/tags/old.json
skillfoundry --state work/tags panel verify evidence/tags/old.json
skillfoundry panel upgrade evidence/tags/old.json evidence/tags/new.json
skillfoundry --state work/tags panel rollback evidence/tags/old.json
```

The old and new histories come from the same deterministic version-tag
task. The policy is scoped to that example. To check its behavior in use,
follow the [host guide](https://github.com/nazeeh111/SkillFoundry/blob/v0.1.0/docs/panels.md).
The [transfer example](https://github.com/nazeeh111/SkillFoundry/blob/v0.1.0/docs/panels.md#test-an-active-policy-on-unfamiliar-inputs)
requires the corresponding checkout for its host callbacks and public
inputs. The upgrade command reports safe removal sets and leaves every
installation untouched. Keep each shortlisted set intact when testing
dependent workflows.
