# Harness² reproduction

We ran the [released scheduler](https://github.com/google-research/harness2/tree/6868817518876de8fd170c6a8354daca273b6191) and inspected the [paper](https://arxiv.org/abs/2610.14224v1). The components below answer different questions. The professional model runs in Tables 1 and 2 require additional resources and remain unreplicated.

## What ran

- **Demo.** The original two-ledger example ran at `k=2` in both modes. An independent integer-cent check rejected all four shared base outputs. Both parallel and sequential recursion produced two correct selections out of two. There were 28 distinct executions and 32 scripted editor, selector and reflection calls. The demo's selector computes the target from the source ledger. This is a functional test only. No model or paid service was used.
- **Resume.** Both tasks restored from the upstream summaries with zero new executions or editor calls. Each mode saw zero prior library entries before task one and one before task two. We use a fresh library root on resume. In an earlier trial, the sandbox prevented directory removal and reusing the old library root left both entry directories visible before task one. Both tasks were skipped and no new predictions were made in that trial.
- **Split recovery.** We reconstructed the [cited LAB split](https://github.com/JoelNiklaus/harness-optimization/tree/c98a168014412c2333fca635cdcc0c6c901c0ade/legal_agent_bench/splits) from 1,251 metadata records and matched every selected `task.json` blob ID to [the dataset revision used in the code release](https://github.com/harveyai/harvey-labs/tree/b58a28ae9fde5ee4b810e53b4fd0a1915325a35d). We checked metadata identity only. The released [discovery glob](https://github.com/google-research/harness2/blob/6868817518876de8fd170c6a8354daca273b6191/harness2/benchmarks/tasks.py) sees 1,143 of 1,760 task paths. On the cited split it sees 92 of 100 test IDs and 23 of 24 development IDs. Eight nested test scenarios account for 789 of 6,310 criteria. The stock selector rejects that incomplete catalog. Recursive discovery restores all 124 selected IDs. This finding concerns the released software. It cannot establish which records were scored in the paper.
- **Published numbers.** [The calculation](reproduce.py) recovers the three headline one-step differences of 11.5, 4.5 and 11.8 points and the component losses in Table 6 from the published cells. It rounds the WorkBuddy averages to table precision before subtraction. The Figure 14 transfer-pricing case reports 57 failed checks. The cited profile gives 77 criteria, so the upstream reporter returns 25.97%, consistent with 26%. These are checks of published arithmetic. No fresh judge verdicts or uncertainty estimates can be recovered from those counts.
- **Representation failure.** [The Figure 18 check](markup.py) reads Pandoc's DOCX regression fixtures and reference outputs. In a paired file test with macOS `textutil` and separately with [Pandoc 3.14](https://github.com/jgm/pandoc/releases/tag/3.14), accepting tracked revisions hid the replaced word. Strikethrough for the former word and bold for its replacement preserved both terms. The [direct Pandoc result](../../../evidence/upstream/harness2/pandoc.json) used the LAB reader's [accepted revisions setting](https://pandoc.org/MANUAL.html#option--track-changes). The initial binary download failed. We obtained the official arm64 macOS ZIP from the GitHub release API, verified its published SHA-256 and ran the extracted program locally. The result tests loss of text during extraction, without reproducing the arbitration assignment's legal quality score.
- **Comparison adapter.** [The one-step calibration](adapter.py) uses two distinct one-bit proposals. It combines positive behavioral changes and uses a predetermined fallback if neither probe improves behavior. The caller owns final execution and scoring. The in-memory implementation passed 2,880 checks over ordered proposals, signed observations and fallback masks. All nine observation pairs matched a separate implementation run through the released `run_task`, using 18 probe observations in total. These checks cover the scripted editor only. They do not establish equivalence to a language-model editor.

The published [aggregates](../../../evidence/upstream/harness2/) exclude original tasks, raw model outputs, documents and judge materials. The pinned release ships no per-task verdicts for its headline runs. Repeating them also requires the specified hosted models and judges, the original splits and isolated benchmark execution. The code here makes no such calls. The production Codex wrapper shipped upstream runs without its sandbox, so these experiments never launch it.

## Reproduce

Use Python 3.12 or 3.13 and Git from the project root. This retrieves immutable source objects under ignored local working directories. The large LAB repository needs only Git trees. No dataset checkout, account or API key is needed.

```sh
mkdir -p work/upstream work/harness2
git init -q work/upstream/harness2
git -C work/upstream/harness2 fetch --depth=1 --no-tags https://github.com/google-research/harness2.git 6868817518876de8fd170c6a8354daca273b6191
git init -q work/harness2/niklaus
git -C work/harness2/niklaus fetch --depth=1 --no-tags https://github.com/JoelNiklaus/harness-optimization.git c98a168014412c2333fca635cdcc0c6c901c0ade
git init -q work/harness2/lab
git -C work/harness2/lab fetch --filter=blob:none --depth=1 --no-tags https://github.com/harveyai/harvey-labs.git b58a28ae9fde5ee4b810e53b4fd0a1915325a35d 38936c4f07aa20c84b79abff7b4ad82d1f5902a9
python3 -BS experiments/upstream/harness2/reproduce.py > work/harness2/reproduction.json
cmp work/harness2/reproduction.json evidence/upstream/harness2/reproduction.json
python3 -BS experiments/upstream/harness2/adapter.py > work/harness2/equivalence.json
cmp work/harness2/equivalence.json evidence/upstream/harness2/equivalence.json
```

The optional document test needs [Pandoc's public reader fixtures](https://github.com/jgm/pandoc/tree/3dde36a9ddd68b8677397d9c59c891d9b8763b89/test/docx). Use `--reader textutil` on macOS to repeat the recorded check, or `--reader pandoc` to run a local Pandoc installation with the LAB conversion options.

```sh
git clone --depth 1 --branch 3.14 --filter=blob:none --no-checkout https://github.com/jgm/pandoc.git work/harness2/pandoc
python3 -BS experiments/upstream/harness2/markup.py --reader textutil > work/harness2/markup.json
cmp work/harness2/markup.json evidence/upstream/harness2/markup.json
pandoc --version
python3 -BS experiments/upstream/harness2/markup.py --reader pandoc > work/harness2/pandoc.json
cmp work/harness2/pandoc.json evidence/upstream/harness2/pandoc.json
```

## Local routing experiment

[Routing](routing.py) tests a much narrower task than legal drafting. A fixed Qwen3 0.6B predicts one of four work types from a practice area and human-readable task slug. Many titles start with the target verb. The report measures this shortcut. Scenario suffixes are excluded, so some titles repeat. There are no timestamps in the split. We use manifest order with no cross-task library.

The released parallel scheduler runs one base, one generic and one domain-specific proposal, then one composition for each of the 100 identifiers. Editors are scripted. If both proposals agree on a valid label, the composer keeps the short generic instruction. If only the domain proposal is valid it keeps that instruction. Otherwise it joins the two amendments. Scoring opens the profile labels only after all 100 selections. Only exact labels after stripping whitespace and folding case count as valid. A voting control uses the first three outputs, ignores invalid responses and breaks ties by original order. Each paired interval resamples 24 practice areas with replacement 10,000 times, seed 14224. Intervals describe variation across areas for this subtask.

Use the local model worker with a matching GGUF weight digest. Each successful call is checkpointed privately. Repeating the command with the same inputs reuses those calls, rebuilding the upstream task contexts in a fresh directory.

```sh
python3 -BS experiments/upstream/harness2/routing.py work/bin/sf-gguf "$WEIGHTS" > work/harness2/routing.json
```

## Recorded routing results

The [saved run](../../../evidence/upstream/harness2/routing.json) used 400
model calls for 100 identifiers. Two base responses did not conform. All
other stages produced valid labels. One pair of identifiers shared a
prompt. The 300 editor stages were scripted, and the model used 29,518
input and 807 output tokens in 15,871.828 seconds summed over requests.

| Stage | Correct out of 100 | Composition minus stage, points | 95% interval by practice area |
| --- | ---: | ---: | ---: |
| Base | 43 | +10 | [3.70, 15.74] |
| Generic proposal | 51 | +2 | [0.00, 5.61] |
| Domain proposal | 38 | +15 | [8.26, 22.64] |
| Vote | 41 | +12 | [7.41, 16.98] |
| Composition | 53 | 0 | — |

The vote uses the first three model calls. The composition needs all
four. These are comparisons within one run. A separate reconstruction
of the 400 saved labels and accounting receipts matched the selection
digest, vote, disagreements, all four resampling intervals and costs.

### A title shortcut

A [post hoc check](../../../evidence/upstream/harness2/shortcut.json)
splits the identifiers by the first word in the title. Here a valid label
means one of analyze, draft, research or review.

| Title group | Base | Generic | Domain | Vote | Composition | First word or base |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Starts with a label, 57 | 15 | 25 | 10 | 13 | 25 | 49 |
| Other titles, 43 | 28 | 26 | 28 | 28 | 28 | 28 |
| Total | 43 | 51 | 38 | 41 | 53 | 77 |

The entire gain over the base comes from the first group. In the
second group no paired correctness outcome changed between the base
and composition. Returning the opening word where available and
falling back to the base otherwise could use only 43 calls. The
77 successes are a retrospective calculation using the existing calls,
with no new inference. There is no basis for extrapolating this
shortcut or any of these gains to professional task completion.

After producing a local routing run, replay its selections and this
contrast without loading a model.

```sh
python3 -BS experiments/upstream/harness2/shortcut.py \
  work/harness2/routing.json > work/harness2/shortcut.json
cmp work/harness2/shortcut.json evidence/upstream/harness2/shortcut.json
```

The check reads only completed local answer files whose ordered digest
matches the supplied run. New inference on different hardware may give
different predictions. The comparison with our aggregate then detects
that change. Raw upstream identifiers, work products and calls stay
out of the archive.
