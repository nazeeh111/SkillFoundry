"""Read a small allowlist from immutable Git objects, without checking out data."""

import hashlib
import io
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / "work/gepa"
PINS = {
    "gepa": (
        "gepa-ai/gepa",
        "a1c0d0339aaac1b547448c3b7f0aa7eab63ecc47",
        "src/gepa/*.py",
        "tests/test_aime_prompt_optimization/llm_cache.json",
        "tests/test_aime_prompt_optimization/optimized_prompt.txt",
    ),
    "dspy": (
        "stanfordnlp/dspy",
        "3e030d7e2f8d385a94226b0b34db4ffbf2e1cef6",
        "dspy/*.py",
        "dspy/clients/model_metadata/snapshot.json.gz",
        "tests/teleprompt/test_gepa.py",
        "tests/teleprompt/gepa_dummy_lm.json",
    ),
    "artifact": (
        "gepa-ai/gepa-artifact",
        "cbefbc1aa0f43dd39874ec4bf42211365dbda42e",
        "scripts/generate_figures.ipynb",
        "example_runner.ipynb",
        "figures/dag_dots/AIMEBench_CoT_gpt-41-mini_GEPA.dot",
    ),
}
DIGESTS = {
    "gepa": "ba608f07d04836009d301993170eb9d56c8b437a2edf9565e35fceb90dc679ee",
    "dspy": "9378ab8dcc12e5aa1806aef9235210aea8d99dd65451cfdc1ee876a0890bd06b",
    "artifact": "e82cd31a8bbb176b46daa5432c80b49f4aa6cfa22b977aa614add4747536bac0",
}


def digest(directory):
    h = hashlib.sha256()
    if directory.is_symlink():
        raise ValueError("source root is a symlink")
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("unexpected symlink in sources")
        if path.is_file():
            h.update(path.relative_to(directory).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def source(name, fetch=False):
    project, sha, *paths = PINS[name]
    parent = WORK / "pinned"
    target = parent / name
    if any(p.is_symlink() for p in [ROOT / "work", WORK, parent, target]):
        raise ValueError("unexpected source path")
    parent.mkdir(exist_ok=True, parents=True)
    if target.exists():
        if digest(target) != DIGESTS[name]:
            raise ValueError(f"{name} cache changed. Move it aside and prepare again.")
        return target
    clone = WORK / name if name == "artifact" else ROOT / "work/upstream" / name
    if (
        not (clone / ".git").is_dir()
        or subprocess.run(
            ["git", "--no-replace-objects", "-C", clone, "cat-file", "-e", sha], check=False
        ).returncode
    ):
        clone = WORK / f"{name}.git"
        if clone.is_symlink():
            raise ValueError("refusing a symlink for the bare repository")
        if fetch:
            if not clone.exists():
                subprocess.run(["git", "init", "--bare", "--quiet", clone], check=True)
            url = f"https://github.com/{project}.git"
            subprocess.run(
                ["git", "-C", clone, "fetch", "--no-tags", "--depth=1", url, sha], check=True
            )
        if not clone.exists():
            raise FileNotFoundError(f"missing {name}. Supply --fetch once.")
    data = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", clone, "archive", "--format=zip", sha, "--", *paths]
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        target.mkdir()
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = target / item.filename
            if target not in path.resolve().parents:
                raise ValueError("source path escaped materialization directory")
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as out:
                out.write(archive.read(item))
        actual = digest(target)
        if actual != DIGESTS[name]:
            raise ValueError(f"unexpected {name} digest {actual}")
    return target
