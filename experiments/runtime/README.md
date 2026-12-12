# Inference records

The studies used CPython 3.13.2 on macOS 27.2.1, arm64. The worker
was built with Apple clang 21, CMake 3.25 and
[llama.cpp at 1579b02](https://github.com/ggml-org/llama.cpp/tree/1579b02545274244eb159d204218d8dfab37baf0).
The native build uses CPU kernels and Accelerate. Metal was compiled
but explicitly excluded from the model's device list. OpenMP was off.
No hosted provider, GPU service, network listener or model download is
part of the default replay.

The model in every local generative comparison is Qwen3 0.6B Q4_K_M.
Its SHA-256 is
`7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa`.
Supply your own authorized weight file. Prompts use the Qwen3 chat
format, a non-thinking assistant prefix, greedy selection and one
worker thread. End tokens count in output usage. The direct transport
refuses truncation when a prompt exceeds its context.

## Two worker builds

| Condition | Cache | SHA-256 of recorded executable |
| --- | --- | --- |
| Primary letter planner and LAB title routing | Empty cache for each request | `1ba8a0ed0a2f6e4db8bfcf0a25946d332dd87b3c48e4132e65cbf58c9b5f4897` |
| One-word planner and LiveMath | Identical system-prefix tokens only | `db80aab4297fc643e8e326e78971f1d3a1a29cbb31f5237a24618ca4a1d41b7e` |

The [current worker](../../integrations/gguf.cpp) defaults to clearing
all positions per request. An explicit option enables system-only
reuse, removing every user and answer position. A resumed request
splits prefill at exactly the same system boundary. The
[earlier worker source](gguf-cold.cpp) predates that option. Its
SHA-256 is `4afa3b84143e10792693c91a9e176e6d090d63b90a1214910d91ab24c7fffa94`.
For an exact source comparison, build the current worker first, then
build the archived executable against the same native libraries.
The original linker output name was `sf-gguf-cpu`. On the study host
the reconstruction below matched the original cold binary byte for byte.

```sh
sh integrations/build-gguf.sh
mkdir -p work/build/check-cold
src="$PWD/work/upstream/llama"
lib="$PWD/work/build/cpp/bin"
c++ -O2 -std=c++17 -Wall -Wextra -I"$src/include" -I"$src/ggml/include" \
  experiments/runtime/gguf-cold.cpp -L"$lib" -Wl,-rpath,"$lib" -lllama \
  -o work/build/check-cold/sf-gguf-cpu
```

Use `work/build/check-cold/sf-gguf-cpu` only for the two cold protocols. Use `sf-gguf` for
the current generic CLI or either cached protocol. Binary hashes can
change with the compiler, embedded library path or host. Keep one build
per generation journal. Never splice two sets of calls together to
replace an unfavorable outcome.

## Costs and comparisons

Durations are elapsed times measured around each model request on a
shared machine. Summed worker time can exceed wall-clock run time with
concurrent shards. The LiveMath scorer records both arms' validation and
test costs. The per-policy weekly totals are logical charges, including
caching, computed from the actual prompts in the corresponding response
table. The tolerant first-letter check reuses the original table.

Neither timing nor a SHA-256 hash establishes identical numerical
behavior on other processors. The [replay guide](../../docs/reproduction.md)
distinguishes exact logged replay, upstream optimizer checks and new
inference. No model outputs from external benchmark questions are
included in the public weekly response tables.
