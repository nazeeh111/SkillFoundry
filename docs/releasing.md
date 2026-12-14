# Verifying a distribution

Start from a clean checkout of the exact revision. No command in this
guide creates tags, uploads files, invokes a hosted model or changes
permissions. Build outputs, local checkouts and trial state stay under
the project.

## Check a downloaded wheel

The [distribution branch](https://github.com/nazeeh111/SkillFoundry/tree/release-files/v0.1.0)
contains the ten files. The release notes link to their exact commit.
The source tag identifies the tested checkout. To retrieve the whole
distribution in one step, run

```sh
git clone --depth 1 --single-branch --branch release-files/v0.1.0 https://github.com/nazeeh111/SkillFoundry.git skillfoundry-downloads
cd skillfoundry-downloads
shasum -a 256 -c SHA256SUMS
```

Alternatively, download `SHA256SUMS` and the wheel from the
[release](https://github.com/nazeeh111/SkillFoundry/releases/tag/v0.1.0).
From that directory, check the file before installing it. The following
example is for macOS. On Linux substitute `sha256sum -c` for
`shasum -a 256 -c`.

```sh
grep '  skillfoundry-0[.]1[.]0-py3-none-any[.]whl$' SHA256SUMS | shasum -a 256 -c -
```

This checks agreement with the published checksum. For independent
verification, compare a local build from the recorded commit with the
downloaded archive.

## Runtime checks

Use one command to check a source checkout or extracted source distribution.
The quick pass checks the demonstration and recomputes grades and
statistics from four sealed report studies. The complete check also
replays the decisions and outcome grids, tests the library and CLI,
refits controls, checks upgrades, recreates 32 calendar variants and
validates the viewer data and manuscript tables.

```sh
python3 -B tools/verify.py --quick
python3 -B tools/verify.py
```

Repeat the command to reuse completed journal entries in
`work/verification`. Use `--run fresh` to write a separate run under
`work/fresh`. External archives, native optimizer reruns and new
model inference have separate [commands](reproduction.md).
For individual checks, run the following commands.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest experiments.test_replay experiments.test_mechanisms experiments.test_workload experiments.test_commands experiments.test_retry experiments.test_credit -v
python3 -B -m unittest experiments.test_archived experiments.test_ties experiments.test_history experiments.test_recheck experiments.test_retire_tags experiments.upstream.skillopt.test_position -v
python3 -B tools/verify_cli.py
```

The CLI check pauses calibration, resumes, verifies the failed report and
all 16 configurations, and tests transfer on an unfamiliar report. It
also checks Codex handoff, policy exports, model changes and revocation
across process restarts. The [reproduction guide](reproduction.md) describes
the complete experimental replay.

## Build the files

The release host uses CPython 3.13, uv 0.11.20 and pdfTeX 1.40.28
from TeX Live 2025.
The Python runtime has no third-party dependencies. The build needs uv
with its bundled backend and a TeX installation. Prepare a local TeX
bundle or use a complete pdfLaTeX installation for offline builds.

```sh
python3 -B tools/release.py --engine pdflatex
cd dist/release
shasum -a 256 -c SHA256SUMS
```

The builder checks the tracked inputs for local files and common key
patterns, compares the source distribution to the checkout and checks
every Python module and wheel RECORD entry. It constructs separate policy,
Codex and evidence ZIP files, embeds the viewer, and builds the PDF from
the extracted source tarball. `release.json` binds the eight artifacts
to the original commit and records sizes and SHA-256 digests.
`SHA256SUMS` also covers that JSON file. These checks detect differences.
Review source and data eligibility separately.

Use an empty output folder for a new build. Compare the PDF against the
proofed version before publication. Typesetting engines can change exact
bytes or pagination. The [paper instructions](../paper/README.md)
also explain the independent LaTeX build.

## Install outside the source tree

Run these commands in the original checkout. The verification script
starts the installed CLI from a fresh directory without the checkout on
its Python search path.

```sh
python3 -m venv work/consumer
work/consumer/bin/python -m pip install --no-index --no-deps dist/release/*.whl
python3 -B tools/verify_cli.py --installed work/consumer/bin/skillfoundry
```

Finally compare the public commit, release tag, file names, byte counts
and checksums with the local package inventory.
