# Selecting Minimal Repairs for Frozen Agents

This source uses the standard article class, with typeset mathematics, a
vector interval figure and an inline bibliography. All TeX inputs sit at
the root of the [release source archive](https://github.com/nazeeh111/SkillFoundry/raw/refs/heads/release-files/v0.1.0/agent-repair-source.tar.gz).
The [compiled article](https://github.com/nazeeh111/SkillFoundry/blob/release-files/v0.1.0/agent-repair.pdf)
contains no project branding. Authorship and submission metadata are left
to the submitting researchers.

From the root of this repository, use Python 3.11 or newer with pdfLaTeX
or Tectonic. No bibliography manager or shell escape is needed.

```sh
python3 -B paper/tables.py --check
python3 -B paper/build.py --out work/paper
```

The first command compares the tables and interval figure with the saved
ledgers. The second creates a deterministic archive, verifies every byte,
unpacks it into a fresh directory and compiles that copy. It rejects
unresolved citations and layout overflows. `--source-only` omits compilation.
The release uses `--engine pdflatex` with pdfTeX 1.40.28 (TeX Live 2025).
A [portable TeX distribution](https://github.com/rstudio/tinytex-releases/releases/tag/v2026.02)
was used in its own project directory. With `--engine tectonic`, set
`TECTONIC_BUNDLE` to a local TeX bundle to avoid network access.

To compile separately, unpack the archive into an empty directory. From
that directory run `tectonic main.tex` or run
`pdflatex -no-shell-escape -halt-on-error main.tex` three times. The
Python scripts and original datasets are unnecessary for compilation.
Inspect all rendered pages after editing. The same source can paginate
slightly differently with another engine.

See the [experiment guide](../docs/reproduction.md) for the methods
behind the tables and the [analysis notes](../docs/analysis.md) for the
additional checks. The release is a preprint and has not been submitted
to arXiv.
