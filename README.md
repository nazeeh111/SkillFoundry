# SkillFoundry

**Which change would have fixed this agent's last mistake?** SkillFoundry learns
which diagnostic to try next, selects a small repair and checks it on other work
before making it reusable. The model stays frozen.

The first executable task is a weekly data report. A field alias and a missing
page can leave the same empty answer. Adding a dictionary alone still misses
rows. Merging the pages alone still misses the column. The replay tries all
16 allowed configurations, identifies the smallest repair, and hands the
frozen selector a different report.

## Replay in a clean checkout

Python 3.11 or newer is enough for this path. No service or model download is
required. The offline agent uses a small fixed text classifier.

```sh
git clone https://github.com/nazeeh111/SkillFoundry.git
cd SkillFoundry
python3 -m skillfoundry replay
```

Look for `"pass": true`, the repair `glossary+merge` and the new maximum
`20.50`. This is an illustrative witness. The full comparison includes failures.

[Bring your own trials](docs/panels.md) · [Python API](docs/api.md) · [Codex and local model adapters](docs/executors.md) · [Experiment protocol](docs/protocol.md)

## Try a different task

The [version-tag example](docs/panels.md) uses the generic panel interface.
It learns when to strip a prefix and when to sort version numbers numerically.
The input is a history of scored interventions and diagnostic signs from the
host. The output is a decision tree with independent minimum-repair witnesses.
The host keeps the implementations and their permissions.

## Inspect the decisions

```sh
python3 -m skillfoundry run examples/report.json
python3 -m skillfoundry library
python3 -m skillfoundry trials
python3 -m skillfoundry verify
python3 -m skillfoundry upgrade
```

To interrupt calibration deliberately, run `python3 -m skillfoundry --state work/demo train --limit 5`
and repeat without the limit. The SQLite store commits each case. A different
model or protocol needs a separate state directory. `rollback glossary` disables
the component and its dependent selector. Resuming does not re-enable them.

```python
import json
from pathlib import Path
from skillfoundry import Job, Library

job = Job.load(json.loads(Path("examples/report.json").read_text()))
with Library() as library:
    library.train()
    print(library.run(job)["after"]["value"])
```

Run `python3 -m unittest discover -s tests -v` from the checkout. The
[protocol](docs/protocol.md) defines the chronological splits and the limits of
the comparison. [Data provenance](skillfoundry/data/README.md) covers the public
observations. The [license](LICENSE) covers the original code.

The system searches a finite set of reviewed behaviors. It cannot write new
permissions, graders, commands or arbitrary code. Keep the operator process and
its state trusted. Content digests detect drift and do not authenticate a
malicious local administrator.
