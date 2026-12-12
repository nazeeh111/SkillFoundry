# Trust boundaries

Treat the person running a study, the local project directory, Python
implementation, selected executable, model bytes, endpoint and owner-supplied
grader as trusted. Keep job text, candidate outputs, external observations and
imported packages on the data side of that boundary.

- The report planner chooses a statistic. It never receives CSV pages,
  scoring keys, credentials, permission settings or the code of the controller.
  The direct handoff rejects stale responses and fields outside its schema.
- Interventions are finite, typed selections. They cannot add shell commands,
  import Python, set permissions, raise the probe budget or alter the outer
  loop. The host maps reviewed identifiers to implementations.
- A panel never installs a tool or executes a string from a manifest. An
  operator-supplied binary, Python callback or provider is executable code.
  Review it first. Running tools outside this application needs its own
  isolation, grants and data-handling policy.
- Keep sensitive input, raw model calls, local databases, checkpoints and
  review packets out of version control. Job text may itself be sensitive.
  Inspect what a model will see before sending it anywhere. No credentials
  are needed by the offline example.
- Checksums and replay detect accidental changes. They do not authenticate
  local administrators, validate an operator's claims about a model, or
  protect against full replacement of the evidence and state together.
  Use trusted source revisions and verify release checksums independently.

Treat a regression or integrity failure as a reason to stop applying the
affected package. Roll back from the original library. Preserve suspect state
separately and reproduce in a fresh directory. When reporting a defect, use
a minimal synthetic reproduction with model inputs, secrets and private data
removed. Avoid publishing sensitive incident details in a public issue.
