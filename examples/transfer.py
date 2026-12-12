"""Run the checked version-tag policy on unfamiliar public release catalogs."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from skillfoundry import Panel, PanelStore, evaluate
from skillfoundry.core import digest

from . import collection, releases

SNAPSHOT = "48ecd3ae80b55ee8311da04a779956dc74337fbad818bb56a072bdf57da0c2e0"


def inputs():
    raw = Path(__file__).with_name("tag-snapshots.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != SNAPSHOT:
        raise ValueError("release tag snapshot has changed")
    catalogs = json.loads(raw)["repositories"]
    return {name: entry["tags"] for name, entry in catalogs.items()}


def reference(tags):
    """Independent ranking by zero-padded fields. None of the snapshots has leading zeros."""
    names = [name.removeprefix("v") for name in tags]
    width = max(len(name) for name in names)
    return max(names, key=lambda v: "".join(part.zfill(width) for part in v.split(".")))


def run(directory, *, audit=False, limit=None):
    directory = Path(directory)
    spec, _, _ = collection.inputs()
    package = Panel(releases.panel())
    store = PanelStore(directory / "policy", package)
    store.activate()
    jobs = inputs()
    items = {digest(tags): tags for tags in jobs.values()}

    def execute(uid, changes):
        return digest(releases.run(items[uid], changes))

    def observe(uid, question):
        return releases.probe(items[uid], question)

    def grade(uid, artifact):
        return artifact == digest(reference(items[uid]))

    result = evaluate(
        directory,
        store,
        spec,
        [digest(tags) for tags in jobs.values()],
        execute=execute,
        observe=observe,
        grade=grade,
        audit=execute if audit else None,
        limit=limit,
    )
    if result is None:
        return None
    # The operator resolves result digests only after grading. No task
    # contents, reference answers or repository names enter the journal.
    for row, (repo, tags) in zip(result["cases"], jobs.items(), strict=True):
        values = {label.removeprefix("v") for label in tags} | {None}
        lookup = {digest(label): label for label in values}
        row["project"] = repo
        row["tags"] = len(tags)
        row["original_value"] = lookup[row["before"]]
        row["selected_value"] = lookup[row["after"]]
        row["reference"] = reference(tags)
        if row["native_passed"] != (row["original_value"] == row["reference"]) or row[
            "selected_passed"
        ] != (row["selected_value"] == row["reference"]):
            raise ValueError("saved grades disagree with the reference")
    return {**result, "snapshot_sha256": SNAPSHOT}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--limit", type=int, help="pause after this many new callbacks")
    parser.add_argument(
        "--audit", action="store_true", help="test the remaining configurations after selection"
    )
    args = parser.parse_args()
    result = run(args.directory, audit=args.audit, limit=args.limit)
    if result is None:
        print("Paused. Keep the same directory and audit setting to resume.", file=sys.stderr)
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
