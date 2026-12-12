# Adapters and trust boundary

The agent takes a public statistic question, an inclusive ISO date interval,
one numeric field and ordered CSV pages. The router chooses only the statistic.
The executor parses the pages and produces the sorted values and the result,
rounded to two decimal places with ties to even. Later pages supersede earlier
values for the same date. It accepts `temp_min`, `temp_max`, `precipitation`
and `wind`. See [a job](../examples/report.json) and [its separate reference
answer](../examples/answer.json).

## Codex in the current session

Copy [the skill directory](../integrations/codex/skillfoundry) into a Codex
skill location you control, or give Codex the path to its instructions.
No account or configuration change is part of the installation. Keep the
report input in your project. The two commands also work independently.

```sh
python3 -m skillfoundry request examples/report.json
python3 -m skillfoundry trial examples/report.json --executor handoff --expected examples/answer.json
```

The second command reads a single JSON object from standard input, then EOF.
Return the first command's binding and one letter per distinct question, in order.
For example, the maximum in the bundled request maps to D.

```json
{"binding":"db32e22ee0ccf9154276e1c7aab57362a83c084b75f019018a0db642e9d84d20","choices":["D"]}
```

A different job changes the binding. A missing binding, stale reply, tool
directive or extra choice is rejected. The handoff contains only text
questions and a digest. The host keeps the CSV pages and grader. Use public
questions or an executor authorized to see their contents.

## Codex CLI with a local provider

```sh
python3 -m skillfoundry trial examples/report.json --executor codex \
  --model qwen3:0.6b --port 11434 --expected examples/answer.json
```

Install the Codex CLI and provision a compatible Responses endpoint on
127.0.0.1 first. The adapter uses a disposable home, ignores personal
configuration, disables shell and app tools, and requests read-only operation.
It parses a completed JSON event stream. Errors and timeouts stop the trial.
Only one A–F choice is accepted per prompt. The provider controls its own
generation limit. Do not compare its billing or context size with the GGUF run.
The local endpoint was inaccessible on the release host. The direct skill
path was exercised there, and the CLI transport was tested with fixtures.

## Direct GGUF inference

Build on macOS or Linux with a recent C++17 compiler, Git and CMake. The
helper checks the upstream revision before compiling. It leaves the native
libraries and worker under `work/`. Only use a trusted, clean source tree.

```sh
sh integrations/build-gguf.sh
python3 -m skillfoundry trial examples/report.json --executor gguf \
  --binary work/bin/sf-gguf --weights "$WEIGHTS" \
  --sha256 7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa \
  --expected examples/answer.json
```

Set `WEIGHTS` to your own [Qwen3 0.6B model blob](https://ollama.com/library/qwen3:0.6b/blobs/7f4030143c1c).
Observe the model's license. No weights are in this repository. The worker
uses greedy decoding, an empty key/value cache for each prompt, and the
non-thinking Qwen3 chat prefix. It does not open a socket or run generated code.

## Task-local interventions

The `trial` command asks at most two distinct planner questions, without
giving either question a solution. It opens the optional answer key only
after the replies are fixed. A reference checks all 16 candidate reports.
The proof covers the declared two-edit menu. A report without a key remains
ungraded. A trial never promotes anything, even on a perfect score.

| Edit | What changes | Reference-free diagnostic |
| --- | --- | --- |
| guide | Expand known statistical idioms | Did the planner's choice change? |
| dialect | Sniff separators and parse decimal commas | Did the date header become readable? |
| glossary | Resolve station field aliases | Is an alternate header available? |
| window | Crop to the requested interval | Does an additional date fall outside the range? |
| merge | Read and reconcile all pages | Does another page contain a new date? |

The diagnostics are deliberately imperfect. For example, a date in the
last column is invisible to the cheap row-key scan. The tests exhibit two
indistinguishable failures with incompatible minimum repairs.


## Check the two transport examples

A separate Codex session used the skill with a new range request. The checker
saw the key after the two choices were fixed. Replay its answer with

```sh
python3 -m skillfoundry trial evidence/codex/job.json --executor handoff \
  --expected evidence/codex/key.json < evidence/codex/reply.json
```

The [recorded reply and report](../evidence/codex/result.json) need both
dialect detection and date filtering. The range is 4.50. The
[direct GGUF example](../evidence/gguf/result.json) uses a different input.
One frozen request identifies a mean, and the dialect reader repairs the
missing rows. To repeat it with the worker, use the earlier GGUF command
with `evidence/gguf/request.json` and `evidence/gguf/key.json`. These are
functional examples. They were excluded from the comparative results.

## Use a learned policy with live Qwen requests

The primary letter experiment failed a component gate. A separate
[one-word protocol](format-plan.md) passed the selector check and all five
component checks. It includes one example per operation. The published
recording fixes calibration for this protocol. It contains public prompt
responses and timing only. Keep this library separate from the compact run.

```sh
record=evidence/qwen-words/responses.json
state=work/word-library
python3 -m skillfoundry --state "$state" --word-table "$record" train --limit 3
python3 -m skillfoundry --state "$state" --word-table "$record" train
python3 -m skillfoundry --state "$state" --word-table "$record" verify \
  --export evidence/qwen-words/packages.json
```

No worker is needed for those commands or for the recorded workflow
comparison below. The recording is content-pinned and cannot be swapped
for the primary experiment or a different model.

```sh
python3 -m skillfoundry --word-table "$record" upgrade
```

Build the worker as above to ask a new question with the checked policy.
Pass both the worker and the weight file explicitly. The planner sends
only the request text, even on a miss. It keeps the responses in memory
for the current job and uses no remote fallback. The live mode recomputes
the requested answer even for a known question. The offline mode rejects
unseen text.

```sh
python3 -m skillfoundry --state "$state" --word-table "$record" run \
  examples/word-report.json --binary work/bin/sf-gguf --weights "$WEIGHTS"
```

The [saved live trial](../evidence/qwen-words/live.json) started with an
empty report. The two questions ruled out a lookback row and a new page.
The learned policy proposed dialect detection plus the glossary. Both
were necessary for a maximum of 22.10. The [answer key](../examples/word-key.json)
was opened after inference. This example was outside the scored cohorts.

```python
import json
from pathlib import Path
import os
from skillfoundry import Job, Library, QwenWords

binary, weights = "work/bin/sf-gguf", os.environ["WEIGHTS"]
planner = QwenWords("evidence/qwen-words/responses.json")
job = Job.load(json.loads(Path("examples/word-report.json").read_text()))
with Library("work/word-library", planner=planner) as library:
    library.train()
    library.verify()
    with planner.live(binary, weights) as usage:
        result = library.run(job)
    print(result["after"], usage)
```

One live context is for one job. Use separate contexts for further jobs.
For an active deployment, roll back with the same state and table, for
example `python3 -m skillfoundry --state "$state" --word-table "$record" rollback dialect`.
Reopening that library keeps the selector disabled.
