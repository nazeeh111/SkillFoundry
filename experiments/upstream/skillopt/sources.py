"""Materialize just the reviewed upstream modules and private research inputs."""

import hashlib
import io
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / "work/skillopt"
SKILLOPT = "7b32f4892cc4c8a0e6dc1ef46ff99087047f8027"
LIVEMATH = "524d8fdc5a987c9d43948ccdbd7d76ba03fbd970"
ENV = "skillopt/envs/livemathematicianbench"
SPLIT = "data/livemathematicianbench_id_split"
SKILL = "ckpt/livemath/gpt5.5_skill.md"
MONTHS = ("202511", "202512", "202601", "202602")
INPUTS = (
    (
        "microsoft/SkillOpt",
        SKILLOPT,
        ROOT / "work/upstream/SkillOpt",
        [
            SKILL,
            f"{SPLIT}/split_manifest.json",
            *(f"{SPLIT}/{part}/items.json" for part in ("train", "val", "test")),
            "skillopt/__init__.py",
            "skillopt/types.py",
            "skillopt/datasets/__init__.py",
            "skillopt/datasets/base.py",
            "skillopt/envs/__init__.py",
            f"{ENV}/__init__.py",
            f"{ENV}/dataloader.py",
            f"{ENV}/evaluator.py",
            f"{ENV}/prompts/rollout_system.md",
            f"{ENV}/rollout.py",
            "skillopt/evaluation/__init__.py",
            "skillopt/evaluation/gate.py",
            "skillopt/optimizer/skill.py",
            "skillopt/prompts/__init__.py",
            "skillopt/utils/scoring.py",
        ],
    ),
    (
        "LinyangHe/LiveMathematicianBench",
        LIVEMATH,
        WORK / "LiveMath",
        [f"data/{month}/qa_{month}_final.json" for month in MONTHS],
    ),
)
SOURCE_SHA256 = "84be71d32425b92d97969bb15481fb51c52e2ed6b4b8dadf5b61c35e0fa1dc97"
SOURCE = WORK / SOURCE_SHA256
PANEL_INPUTS = (
    (
        *INPUTS[0][:3],
        [
            "skillopt/optimizer/skill.py",
            "skillopt/optimizer/scheduler.py",
            "skillopt/evaluation/gate.py",
            "skillopt/utils/scoring.py",
        ],
    ),
)
PANEL_SHA256 = "17d09172e94b641de1131f9befa92961b88852092c39acfb7f26e99c70221c68"


def materialize(fetch: bool, *, panel: bool = False) -> Path:
    """Extract exact blobs. Never import from a clone's working tree."""
    inputs, expected = (PANEL_INPUTS, PANEL_SHA256) if panel else (INPUTS, SOURCE_SHA256)
    root = WORK / expected
    if root.is_symlink():
        raise ValueError("Unexpected cache symlink")
    if root.exists():
        verify(inputs, root, expected)
        return root
    WORK.mkdir(exist_ok=True, parents=True)
    blobs = {}
    for project, revision, local, files in inputs:
        if not (local / ".git").exists():
            local = WORK / (project.split("/")[1] + ".git")
            if not local.exists():
                if not fetch:
                    raise FileNotFoundError(f"Missing {project}. Run prepare --fetch once.")
                subprocess.run(["git", "init", "--quiet", "--bare", local], check=True)
            if fetch:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        local,
                        "fetch",
                        "--no-tags",
                        "--depth=1",
                        f"https://github.com/{project}.git",
                        revision,
                    ],
                    check=True,
                )
        requests = "".join(f"{revision}:{name}\n" for name in files)
        stream = io.BytesIO(
            subprocess.check_output(
                ["git", "--no-replace-objects", "-C", local, "cat-file", "--batch"],
                input=requests.encode(),
            )
        )
        for name in files:
            header = stream.readline().split()
            if len(header) != 3 or header[1] != b"blob":
                raise ValueError(f"Missing {name} at {revision}")
            blobs[name] = stream.read(int(header[2]))
            if stream.read(1) != b"\n":
                raise ValueError(f"Incomplete blob {name}")
    for name, data in blobs.items():
        out = root / name
        out.parent.mkdir(exist_ok=True, parents=True)
        out.write_bytes(data)
    verify(inputs, root, expected)
    return root


def verify(inputs, root, expected) -> None:
    """Check the file set and contents before imports, including on resume."""
    files = [name for *_, paths in inputs for name in paths]
    found = []
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("Symlink in local upstream cache")
        if path.is_file():
            found.append(path.relative_to(root).as_posix())
    if sorted(found) != sorted(files):
        raise ValueError(f"Unexpected files in {root}. Move this cache aside and prepare again.")
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode() + b"\0" + hashlib.sha256((root / name).read_bytes()).digest())
    if digest.hexdigest() != expected:
        raise ValueError(f"Unexpected upstream sources: {digest.hexdigest()}")
