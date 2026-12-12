"""Use immutable Git objects and an empty working directory for upstream runs."""

import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / "work" / "harness2"
UPSTREAM = ROOT / "work" / "upstream" / "harness2"
SOURCE = "6868817518876de8fd170c6a8354daca273b6191"
NIKLAUS = "c98a168014412c2333fca635cdcc0c6c901c0ade"
LAB = "b58a28ae9fde5ee4b810e53b4fd0a1915325a35d"
ORIGINAL = "38936c4f07aa20c84b79abff7b4ad82d1f5902a9"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git(repo, *args):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", repo, *args])


def metadata(name):
    allowed = {"lab_split.json", "task_profile.json"}
    require(name in allowed, "unexpected profile path")
    return json.loads(git(WORK / "niklaus", "show", f"{NIKLAUS}:legal_agent_bench/splits/{name}"))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def activate(directory):
    """Extract Python sources only. Never import from a mutable checkout or load user config."""
    archive = git(UPSTREAM, "archive", "--format=zip", SOURCE, "--", "harness2/*.py")
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        for name in files.namelist():
            if not name.endswith(".py"):
                continue
            dest = directory / name
            require(directory in dest.resolve().parents, "archive path outside run root")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(files.read(name))
    os.chdir(directory)
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", HOME=str(directory), PYTHONNOUSERSITE="1")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(directory))


def publish(result):
    print(json.dumps(result, sort_keys=True, indent=2))
