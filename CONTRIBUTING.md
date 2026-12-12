# Working on SkillFoundry

Start with Python 3.11 or newer and a local checkout. Core tests need no
credentials or downloaded models.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest experiments.test_replay experiments.test_mechanisms experiments.test_workload experiments.test_commands -v
python3 -B -m skillfoundry --state work/contributor replay
```

For a new task family, start with the [host example](examples/collection.py)
and the [panel contract](docs/panels.md). Demonstrate an original failure,
a minimum repair and an unrelated control that remains correct. If two
edits interact, show the results of each edit alone whenever both are
permitted. Keep task-specific content out of reusable manifests.

Preserve the order of experience, validation, transfer checks and evaluation.
Changes to a frozen protocol belong in a separately versioned run with its
own journal. Describe changed assumptions, failures, resource use and
whether an older result still replays. Avoid tuning against a published
holdout and presenting it as untouched work.

For reproducibility or documentation changes, run the relevant commands
in [the experiment guide](docs/reproduction.md). To report a problem,
provide a small synthetic job, the exact command, Python version, operating
system and observed output. Remove private data and read
[the security notes](SECURITY.md) before posting.
