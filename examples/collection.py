"""Resumable calibration for the local version-tag example, before or after an upgrade."""

import argparse
import json
import sys
from pathlib import Path

from skillfoundry import collect
from skillfoundry.core import digest

from . import releases


def inputs(upgraded=False):
    source = Path(releases.__file__).read_text(encoding="utf-8")
    implementation = (
        ["parser-v2", source, Path(__file__).read_text(encoding="utf-8")]
        if upgraded
        else ["native", source]
    )
    catalog = {
        "scope": "three-part-tags",
        "model": digest(implementation),
        "checker": digest(["exact-string", releases.DATA]),
        "actions": [
            {"id": key, "kind": kind, "sha256": digest([key, source]), "requires": []}
            for key, kind in zip(releases.ACTIONS, ("skill", "tool"), strict=True)
        ],
        "probes": list(releases.PROBES),
    }
    cohort = [(phase, digest(tags)) for phase, tags, _ in releases.DATA]
    tasks = {digest(tags): tags for _, tags, _ in releases.DATA}
    keys = {digest(tags): digest(truth) for _, tags, truth in releases.DATA}

    def execute(uid, changes):
        tags = tasks[uid]
        if upgraded:  # This executor now handles the optional prefix itself.
            tags = [v.removeprefix("v") for v in tags]
        return digest(releases.run(tags, changes))

    def observe(uid, question):
        return releases.probe(tasks[uid], question)

    def grade(uid, artifact):
        return artifact == keys[uid]

    return catalog, cohort, {"execute": execute, "observe": observe, "grade": grade}


def run(directory, *, upgraded=False, limit=None):
    spec, cohort, callbacks = inputs(upgraded)
    return collect(directory, spec, cohort, **callbacks, limit=limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--upgraded", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = run(args.directory, upgraded=args.upgraded, limit=args.limit)
    if result is None:
        print(
            "Paused after the requested callbacks. Repeat without --limit to resume.",
            file=sys.stderr,
        )
    else:
        print(json.dumps(result, indent=2))
