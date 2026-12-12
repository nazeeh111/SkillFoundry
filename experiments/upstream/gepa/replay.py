"""Replay actual pinned optimizers. The model functions answer only recorded inputs."""

import ast
import hashlib
import json
import random
import re
import runpy
from collections import Counter
from fractions import Fraction
from itertools import combinations, pairwise, permutations, product
from math import comb, factorial, fsum, isqrt


def answers():
    """Independent calculations in the exact order of GEPA's ten validation rows."""
    # AI-MO ids 63, 25, 46, 87, 0, 56, 3, 16, 86, 28 after Random(0).shuffle.
    triangles = sum(
        all(b - a in {2, 3, 5, 7, 11, 13, 17, 19} for a, b in combinations(vertices, 2))
        for vertices in combinations(range(20), 3)
    )
    # Color columns by residue, then permute the four numbers of each color.
    patterns = 0
    for cols in product(permutations(range(3), 2), repeat=6):
        if any(x == a or y == b for (x, y), (a, b) in pairwise(cols)):
            continue
        if max(Counter(x for pair in cols for x in pair).values()) == 4:
            patterns += 1
    n = patterns * factorial(4) ** 3
    divisors = 2 * sum(n % k == 0 for k in range(1, isqrt(n) + 1)) - (isqrt(n) ** 2 == n)
    largest = next(
        x
        for x in map(str, range(9999, 999, -1))
        if all(int(x[:i] + "1" + x[i + 1 :]) % 7 == 0 for i in range(4))
    )
    ratio = Fraction(2022 * comb(4042, 2021), 2021 * comb(4040, 2020))
    # Uniqueness is global. Include neighbors above 600 before restricting the count.
    bins = [(i // 4, i // 5, i // 6) for i in range(1, 607)]
    frequencies = Counter(bins)
    labels = [
        16 * 24 + 1,  # full-height monotone pieces and the common endpoint
        triangles,
        divisors,
        sum(divmod(int(largest), 1000)),
        2 * 54 + 16 * (108 - 106) // 4,  # linear sum
        17 + 18,  # probability 1 - (2/9)(1/2)^2
        (ratio.numerator + ratio.denominator) % 1000,
        sum(comb(comb(i, 2), 2) for i in range(3, 41)) % 1000,
        sum(i + 1 for i in range(11) if 2024 & (1 << i)),
        sum(frequencies[b] == 1 for b in bins[:600]),
    ]
    # Match the original variable-width label format (row 56 is unpadded).
    return [str(n) if row == 5 else f"{n:03d}" for row, n in enumerate(labels)]


def aime(gepa_dir):
    import gepa
    from gepa.adapters.default_adapter.default_adapter import DefaultAdapter

    fixture = gepa_dir / "tests/test_aime_prompt_optimization"
    cache = json.loads((fixture / "llm_cache.json").read_text())
    keys = [ast.literal_eval(k) for k in cache]
    calls = []

    def messages(i):
        return json.loads(keys[i][1])

    def lookup(role, request):
        # Require a complete match, including feedback and full reflection prompts.
        if (role, request) != keys[len(calls)]:
            raise ValueError(f"unexpected request at position {len(calls)}")
        calls.append(role)
        return cache[str((role, request))]

    # Reconstruct only sampled training rows from the optimizer's own recording.
    # Other slots preserve the seeded shuffle and fail on any unexpected access.
    train = [None] * 10
    # GEPA uses one RNG for parent choice and the minibatch permutation.
    # Initially the seed is the sole best candidate on each validation row.
    rng = random.Random(0)
    rng.choice([0] * 10)
    order = list(range(len(train)))
    rng.shuffle(order)
    positions = iter(order)
    for index in (13, 20):
        chunks = re.split(r"# Example \d\n## Inputs\n", keys[index][1])[1:]
        for offset, chunk in enumerate(chunks):
            task = messages(index - 3 + offset)[1]["content"]
            if not chunk.startswith(task):
                raise ValueError("training key mismatch")
            answer = re.search(r"correct answer is '(### [0-9]+)'", chunk).group(1)
            context = chunk.split("\nsolution: ", 1)[1].split(
                "\n\n\n" + chr(96) * 3 + "\n\nYour task is", 1
            )[0]
            train[next(positions)] = {
                "input": task,
                "answer": answer,
                "additional_context": {"solution": context.strip()},
            }
    valid = [
        {"input": messages(i)[1]["content"], "answer": "### " + answer, "additional_context": {}}
        for i, answer in enumerate(answers())
    ]
    result = gepa.optimize(
        seed_candidate={"system_prompt": messages(0)[0]["content"]},
        trainset=train,
        valset=valid,
        adapter=DefaultAdapter(
            model=lambda batch: lookup("task_lm", json.dumps(batch, sort_keys=True))
        ),
        reflection_lm=lambda text: lookup("reflection_lm", text),
        max_metric_calls=30,
    )
    selected = result.best_candidate["system_prompt"].encode()
    if selected != (fixture / "optimized_prompt.txt").read_bytes() or len(calls) != len(cache):
        raise ValueError("incomplete replay or wrong selected instructions")
    if result.total_metric_calls != calls.count("task_lm"):
        raise ValueError("task accounting disagrees with the optimizer")

    # Score a second time without using GEPA's evaluator. Count the final
    # line's single integer even when surrounded by markup or leading zeroes.
    independent = []
    responses = list(cache.values())
    for start in (0, 24):
        hits = 0
        for i, row in enumerate(valid):
            integers = re.findall(r"\d+", responses[start + i].strip().splitlines()[-1])
            hits += len(integers) == 1 and int(integers[0]) == int(row["answer"][4:])
        independent.append(hits)
    return {
        "kind": "recorded GEPA optimization on AIME 2022-24",
        "new_inference_calls": 0,
        "nominal_metric_calls": 30,
        "observed_metric_calls": result.total_metric_calls,
        "recorded_reflections": calls.count("reflection_lm"),
        "rejected_on_subsample": calls.count("reflection_lm") - len(result.candidates) + 1,
        "sampled_training_tasks": sum(row is not None for row in train),
        "validation_tasks": len(valid),
        "upstream_validation_hits": [int(sum(row.values())) for row in result.val_subscores],
        "final_line_integer_hits": independent,
        "golden_prompt_sha256": hashlib.sha256(selected).hexdigest(),
    }


def dspy_example(dspy_dir):
    import dspy

    dspy.configure_cache(enable_disk_cache=False, enable_memory_cache=False)
    fixture = dspy_dir / "tests/teleprompt"
    path = fixture / "test_gepa.py"
    upstream = runpy.run_path(str(path))
    # Read the official two examples and exact expected instruction from the
    # pinned test. Reuse its recording engine, module and metric directly.
    func = next(
        node
        for node in ast.parse(path.read_text()).body
        if getattr(node, "name", None) == "test_basic_workflow"
    )
    gold = next(
        node.test.comparators[0].value for node in func.body if isinstance(node, ast.Assert)
    )
    tasks = [
        dspy.Example(**{kw.arg: ast.literal_eval(kw.value) for kw in n.keywords}).with_inputs(
            "input"
        )
        for n in ast.walk(func)
        if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "Example"
    ]
    history = json.loads((fixture / "gepa_dummy_lm.json").read_text())
    lm = upstream["DictDummyLM"](history["lm"])
    reflection = upstream["DictDummyLM"](history["reflection_lm"])
    with dspy.context(lm=lm, adapter=dspy.ChatAdapter(), max_errors=1):
        optimizer = dspy.GEPA(
            metric=upstream["simple_metric"],
            reflection_lm=reflection,
            max_metric_calls=5,
            track_stats=True,
            num_threads=1,
        )
        result = optimizer.compile(
            upstream["SimpleModule"]("input -> output"), trainset=tasks, valset=tasks
        )
    stats = result.detailed_results
    selected = result.predictor.signature.instructions
    if selected != gold or len(lm.history) != stats.total_metric_calls:
        raise ValueError("DSPy recording or golden prompt mismatch")
    return {
        "kind": "recorded DSPy GEPA compiler fixture with train equal to validation",
        "new_inference_calls": 0,
        "shared_tasks": len(tasks),
        "nominal_metric_calls": 5,
        "observed_metric_calls": stats.total_metric_calls,
        "recorded_reflections_used": len(reflection.history),
        "all_fixture_rows": sum(map(len, history.values())),
        "all_fixture_cost_field_sum": round(
            fsum(r["cost"] for rows in history.values() for r in rows), 8
        ),
        "shared_set_hits": [sum(row.values()) for row in stats.val_subscores],
        "golden_prompt_sha256": hashlib.sha256(selected.encode()).hexdigest(),
    }
