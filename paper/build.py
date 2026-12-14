"""Bundle the TeX tree, compile the extracted archive, and reject common TeX problems."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parent
EPOCH = 1797033600


def files():
    pending = ["main"]
    content = {}
    while pending:
        unit = pending.pop()
        if not re.fullmatch("[a-z]+", unit):
            raise ValueError("only local TeX inputs are admitted")
        name = unit + ".tex"
        if name in content:
            continue
        path = SOURCE / name
        if path.is_symlink():
            raise ValueError("linked paper source")
        text = path.read_text(encoding="utf-8")
        if not text.strip() or "/Users/" in text or "TODO" in text or "??" in text:
            raise ValueError(f"unfinished input {name}")
        content[name] = text.encode()
        pending.extend(re.findall(r"\\input\{([^}]+)\}", text))
    whole = "\n".join(blob.decode() for blob in content.values())
    cited = {k for group in re.findall(r"\\cite\{([^}]+)\}", whole) for k in group.split(",")}
    references = re.findall(r"\\bibitem\{([^}]+)\}", whole)
    if not cited or set(references) != cited or len(set(references)) != len(references):
        raise ValueError("missing, duplicate or unused reference")
    return content


def bundle(path, content):
    with (
        path.open("wb") as handle,
        gzip.GzipFile(filename="", mode="wb", fileobj=handle, mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, blob in sorted(content.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(blob), EPOCH, 0o644
            tar.addfile(info, io.BytesIO(blob))


def unpack(archive, staging, expected):
    with tarfile.open(archive, "r:gz") as tar:
        if sorted(tar.getnames()) != sorted(expected):
            raise ValueError("archive manifest mismatch")
        for member in tar:
            if not member.isfile() or member.name not in expected:
                raise ValueError("unexpected archive entry")
            blob = tar.extractfile(member).read()
            if blob != expected[member.name]:
                raise ValueError("archived source differs")
            with (staging / member.name).open("xb") as file:
                file.write(blob)


def compile_archive(staging, engine):
    env = {**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH), "FORCE_SOURCE_DATE": "1"}
    if engine == "auto":
        engine = "pdflatex" if shutil.which("pdflatex") else "tectonic"
    if engine == "tectonic":
        args = ["tectonic", "--untrusted", "--keep-logs", "--keep-intermediates"]
        if env.get("TECTONIC_BUNDLE"):
            args.extend(["-b", str(Path(env["TECTONIC_BUNDLE"]).resolve())])
        passes = 1
    else:
        args = ["pdflatex", "-interaction=nonstopmode", "-no-shell-escape", "-halt-on-error"]
        passes = 3
    with (staging / "build.txt").open("wb") as out:
        for _ in range(passes):
            subprocess.run(
                [*args, "main.tex"],
                cwd=staging,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
            )
    log = (staging / "main.log").read_text(errors="replace")
    problems = [
        s
        for s in log.splitlines()
        if re.search(
            r"Overfull|Missing character|undefined references|multiply defined|Warning: (Citation|Reference|Label\(s\))",
            s,
        )
    ]
    if problems:
        raise RuntimeError("\n".join(problems))
    pdf = (staging / "main.pdf").read_bytes()
    if not pdf.startswith(b"%PDF-") or b"/Users/" in pdf:
        raise ValueError("missing or nonportable PDF")
    return pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "work/paper")
    parser.add_argument("--engine", choices=("auto", "tectonic", "pdflatex"), default="auto")
    parser.add_argument("--source-only", action="store_true")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-B", str(SOURCE / "tables.py"), "--check"], check=True)
    content = files()
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="latex-", dir=work))
    print("Build directory", staging, flush=True)
    archive = staging / "agent-repair-source.tar.gz"
    bundle(archive, content)
    extracted = staging / "unpacked"
    extracted.mkdir()
    unpack(archive, extracted, content)
    outputs = {archive.name: archive.read_bytes()}
    if not args.source_only:
        outputs["agent-repair.pdf"] = compile_archive(extracted, args.engine)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in outputs.items():
        (args.out / name).write_bytes(data)
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
