"""Assemble and verify public release files locally, without creating a tag or uploading."""

from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

EPOCH = 1797033600
PIN = re.compile(
    rb"(?:gh[pousr]_[a-zA-Z0-9]{36,}|sk-proj-[a-zA-Z0-9_-]{30,}|-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----)"
)
SNAPSHOT = (2026, 12, 12, 0, 0, 0)
EXCLUDE = {".gitattributes", ".gitignore"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8").strip()


def public(path, blob):
    parts = PurePosixPath(path).parts
    require(
        parts
        and not path.startswith("/")
        and "\\" not in path
        and not any(
            x in {"..", ".git", "work", ".stackplus-review", "__pycache__", ".skillfoundry"}
            or x.startswith(".env")
            for x in parts
        )
        and not path.endswith(
            (".pyc", ".key", ".pem", ".gguf", ".sqlite", ".sqlite3", ".db", ".safetensors")
        ),
        f"unexpected release path {path}",
    )
    if path.endswith(".jsonl.gz"):
        blob = gzip.decompress(blob)
    home = str(Path.home()).encode()
    require(
        not PIN.search(blob) and not (len(home) > 1 and home + b"/" in blob),
        f"inspect {path} for local content",
    )


def tracked():
    files = set(git("ls-files", "-z").split("\0")) - {""}
    for name in files:
        public(name, b"")
        p = Path(name)
        require(p.is_file() and not p.is_symlink(), f"missing or linked input {name}")
        public(name, p.read_bytes())
    return files


def validate_python(out, version, files):
    base = "skillfoundry-" + version
    with tarfile.open(out / (base + ".tar.gz"), "r:gz") as archive:
        seen = set()
        for member in archive:
            require(member.isfile() or member.isdir(), "unexpected source archive member")
            if member.isdir():
                continue
            parent, _, name = member.name.partition("/")
            require(parent == base and name not in seen, "invalid source root or duplicate member")
            seen.add(name)
            blob = archive.extractfile(member).read()
            public(name, blob)
            if name != "PKG-INFO":
                require(
                    name in files and Path(name).read_bytes() == blob,
                    f"unexpected source member {name}",
                )
        expected = (files - EXCLUDE) | {"PKG-INFO"}
        require(expected == seen, f"source archive differs at {expected ^ seen}")
    with zipfile.ZipFile(out / (base + "-py3-none-any.whl")) as archive:
        require(archive.testzip() is None, "wheel CRC mismatch")
        names = [info.filename for info in archive.infolist() if not info.is_dir()]
        metadata = base + ".dist-info/"
        require(len(names) == len(set(names)), "duplicate wheel entries")
        expected = {p for p in files if p.startswith("skillfoundry/")}
        expected.update(
            metadata + k
            for k in ("RECORD", "METADATA", "licenses/LICENSE", "WHEEL", "entry_points.txt")
        )
        require(expected == set(names), "wheel payload differs from the release tree")
        record = metadata + "RECORD"
        ledger = list(csv.reader(io.StringIO(archive.read(record).decode())))
        require(
            len(ledger) == len(names) and {r[0] for r in ledger} == set(names),
            "incomplete wheel inventory",
        )
        for name, signature, count in ledger:
            blob = archive.read(name)
            public(name, blob)
            if name != record:
                encoded = (
                    base64.urlsafe_b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
                )
                require(
                    signature == "sha256=" + encoded and int(count) == len(blob),
                    f"invalid wheel RECORD for {name}",
                )
            if name.startswith("skillfoundry/"):
                require(Path(name).read_bytes() == blob, "wheel module differs from source")
        require(
            archive.read(metadata + "licenses/LICENSE") == Path("LICENSE").read_bytes(),
            "missing license",
        )


def zipped(file, content):
    with zipfile.ZipFile(file, "x") as archive:
        for name, blob in sorted(content.items()):
            public(name, blob)
            info = zipfile.ZipInfo(name, date_time=SNAPSHOT)
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            archive.writestr(info, blob, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(file) as archive:
        require(set(archive.namelist()) == content.keys(), "ZIP contents changed")
        for key, blob in content.items():
            require(archive.read(key) == blob, f"archive verification failed for {key}")


def csv_summary():
    buffer = io.StringIO(newline="")
    writer = None
    for model in ("compact", "qwen", "qwen-first", "qwen-words"):
        folder = Path("evidence") / model
        scores = json.loads((folder / "summary.json").read_text("utf-8"))["scores"]
        for block, arms in sorted(scores.items()):
            for key, metrics in sorted(arms.items()):
                row = {"planner": model, "block": block, "procedure": key, **metrics}
                if writer is None:
                    writer = csv.DictWriter(buffer, fieldnames=row.keys(), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
    return buffer.getvalue().encode()


def extras(out, files, version, revision):
    prefix = f"skillfoundry-{version}"
    evidence = {name: Path(name).read_bytes() for name in files if name.startswith("evidence/")}
    evidence.update(
        {
            "scores.csv": csv_summary(),
            "README.md": Path("docs/evidence.md").read_bytes(),
            "LICENSE": Path("LICENSE").read_bytes(),
            "SOURCE.txt": f"https://github.com/nazeeh111/SkillFoundry/tree/{revision}\n".encode(),
        }
    )
    zipped(out / (prefix + "-evidence.zip"), evidence)
    bundles = {
        name: evidence[name]
        for name in (
            "evidence/compact/packages.json",
            "evidence/qwen-words/packages.json",
            "evidence/qwen-words/responses.json",
            "evidence/tags/policy.json",
            "evidence/tags/old.json",
            "evidence/tags/new.json",
            "evidence/tags/upgrade.json",
            "SOURCE.txt",
            "LICENSE",
        )
    }
    bundles["README.md"] = Path("docs/packages.md").read_bytes()
    zipped(out / (prefix + "-policies.zip"), bundles)
    skill = {
        name.removeprefix("integrations/codex/"): Path(name).read_bytes()
        for name in files
        if name.startswith("integrations/codex/skillfoundry/")
    }
    require("skillfoundry/SKILL.md" in skill, "missing Codex skill")
    skill["LICENSE"] = Path("LICENSE").read_bytes()
    zipped(out / (prefix + "-codex.zip"), skill)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("dist/release"))
    parser.add_argument("--engine", choices=("auto", "tectonic", "pdflatex"), default="auto")
    args = parser.parse_args()
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    require(not git("status", "--porcelain"), "assemble releases from a clean checkout")
    revision = git("rev-parse", "HEAD")
    files = tracked()
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    require(not any(out.iterdir()), "choose an empty output folder")
    env = {**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH)}
    subprocess.run(
        ["uv", "build", "--offline", "--no-python-downloads", "--out-dir", str(out)],
        check=True,
        env=env,
    )
    validate_python(out, version, files)
    extras(out, files, version, revision)
    python = [sys.executable, "-B"]
    subprocess.run(
        [*python, "-m", "experiments.inspector", "--out", str(out / "skillfoundry-viewer.html")],
        check=True,
        env=env,
    )
    subprocess.run(
        [*python, "paper/build.py", "--engine", args.engine, "--out", str(out)], check=True, env=env
    )
    names = sorted(p.name for p in out.iterdir() if p.is_file() and not p.name.startswith("."))
    require(len(names) == 8, "missing release payload")
    metadata = {
        "revision": revision,
        "version": version,
        "files": {
            name: {"size": (out / name).stat().st_size, "sha256": sha((out / name).read_bytes())}
            for name in names
        },
    }
    (out / "release.json").write_bytes(
        (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()
    )
    lines = []
    for name in sorted([*names, "release.json"]):
        data = (out / name).read_bytes()
        public(name, data)
        lines.append(sha(data) + "  " + name + "\n")
    (out / "SHA256SUMS").write_bytes("".join(lines).encode())
    require(
        git("rev-parse", "HEAD") == revision and not git("status", "--porcelain"),
        "checkout drifted during release",
    )
    print("Verified", version, revision)
    print("".join(lines))


if __name__ == "__main__":
    main()
