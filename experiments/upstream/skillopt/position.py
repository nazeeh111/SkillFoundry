"""Check the effect of answer-position preferences after a full LiveMath run."""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing

from . import replay, sources, stats

LETTERS = "ABCDE"
INVALID = "-"


def distribution(answers: list[str], truth: list[str]) -> list[int]:
    """Count all bijections by number of matches using binomial inversion."""
    n = len(truth)
    if (
        not n
        or len(answers) != n
        or set(answers) - set(LETTERS + INVALID)
        or set(truth) - set(LETTERS)
    ):
        raise ValueError("expected equally many predictions and valid labels")
    a, b = Counter(answers), Counter(truth)
    coeffs = [1]
    for letter in LETTERS:
        x, y = a[letter], b[letter]
        ways = [math.comb(x, k) * math.comb(y, k) * math.factorial(k) for k in range(min(x, y) + 1)]
        updated = [0] * (len(coeffs) + len(ways) - 1)
        for i, count in enumerate(coeffs):
            for k, selections in enumerate(ways):
                updated[i + k] += count * selections
        coeffs = updated
    law = [0] * (n + 1)
    for k, count in enumerate(coeffs):
        total = count * math.factorial(n - k)
        for j in range(k + 1):
            law[j] += (-1) ** (k - j) * math.comb(k, j) * total
    expected = sum(a[s] * b[s] for s in LETTERS)
    if (
        min(law) < 0
        or sum(law) != math.factorial(n)
        or sum(i * m for i, m in enumerate(law)) != expected * math.factorial(n - 1)
    ):
        raise ValueError("inconsistent permutation distribution")
    return law


def describe(answers, truth):
    observed = sum(x == y for x, y in zip(answers, truth, strict=True))
    return reference(answers, truth, observed)


def reference(answers, truth, observed):
    """Recompute the null law from unordered counts and the reported number correct."""
    law = distribution(answers, truth)
    if type(observed) is not int or not 0 <= observed < len(law) or not law[observed]:
        raise ValueError("impossible hit count for these margins")
    size = sum(law)

    def quantile(j):
        running = 0
        for score, count in enumerate(law):
            running += count
            if running * 40 >= j * size:
                return score
        raise ValueError("empty distribution")

    return {
        "predictions": dict(sorted(Counter(answers).items())),
        "observed": observed,
        "expected_under_permutation": sum(i * m for i, m in enumerate(law)) / size,
        "central_95": [quantile(1), quantile(39)],
        "at_least_observed": sum(law[observed:]) / size,
    }


def seal(work):
    # No evaluation code or answer key is loaded for this step.
    requested = {
        f"{phase}/{i:03d}/{arm}"
        for phase, n in (("val", 17), ("test", 125))
        for i in range(n)
        for arm in replay.ARMS
    }
    path = work / "generation.sqlite"
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("journal failed integrity check")
        [(config, worker)] = db.execute("SELECT config,binary FROM protocol WHERE id=1").fetchall()
        keys = [k for (k,) in db.execute("SELECT id FROM calls")]
        if set(keys) != requested or len(keys) != len(requested):
            raise ValueError("complete every paired call before sealing")
        calls = {k: json.loads(blob) for k, blob in db.execute("SELECT id,response FROM calls")}
    if calls.keys() != requested:
        raise ValueError("journal changed during read")
    for reply in calls.values():
        if (
            set(reply) != {"text", "input_tokens", "output_tokens", "seconds"}
            or not isinstance(reply["text"], str)
            or not 1 <= reply["output_tokens"] <= replay.LIMIT
            or not 1 <= reply["input_tokens"] <= replay.CONTEXT - replay.LIMIT
            or not math.isfinite(reply["seconds"])
            or reply["seconds"] < 0
        ):
            raise ValueError("malformed inference receipt")
    receipt = {
        "calls": len(calls),
        "configuration": config,
        "worker": worker,
        "records_sha256": replay.digest(calls),
    }
    stage = work / "closure.json"
    encoded = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    if not stage.exists():
        with stage.open("xb") as file:
            file.write(encoded)
    if stage.read_bytes() != encoded:
        raise ValueError("changed the sealed journal")
    return receipt, calls


def analyze(closure, calls, report):
    stats.verify(report)
    sources.materialize(False)
    prompts, keys, meta, _ = replay.load_study()
    if (
        closure["configuration"] != replay.digest(meta)
        or closure["worker"] != report["binary_sha256"]
        or report["protocol"] != meta
        or prompts.keys() != calls.keys()
        or closure["records_sha256"] != replay.digest(calls)
    ):
        raise ValueError("model or prompt provenance differs")
    from skillopt.envs.livemathematicianbench.evaluator import parse_choice_label

    answers = {arm: [] for arm in replay.ARMS}
    outcomes = []
    truth = []
    strict = {arm: Counter() for arm in replay.ARMS}
    transitions = Counter()
    validity = Counter()
    for item, (choices, gold, _) in keys.items():
        if not item.startswith("test/"):
            continue
        truth.append(gold["label"])
        for arm in replay.ARMS:
            text = calls[f"{item}/{arm}"]["text"]
            letter = parse_choice_label(text, choices)
            answers[arm].append(letter if letter in set(LETTERS) else INVALID)
            match = re.search(r"<answer>([A-E])</answer>\s*\Z", text)
            strict[arm]["final_tag"] += int(bool(match))
            strict[arm]["final_tag_correct"] += int(bool(match) and match[1] == truth[-1])
        old, new = (answers[arm][-1] for arm in replay.ARMS)
        outcomes.append((int(old == truth[-1]), int(new == truth[-1])))
        if old == new:
            key = "both_invalid" if old == INVALID else "same_valid"
        elif old == INVALID:
            key = "became_valid"
        elif new == INVALID:
            key = "became_invalid"
        else:
            key = "changed_valid"
        transitions[key] += 1
        if key == "became_valid" and new == truth[-1]:
            validity["recovered"] += 1
        if key == "became_invalid" and old == truth[-1]:
            validity["regressed"] += 1
    if stats.paired(outcomes) != report["scores"]["test"]:
        raise ValueError("test comparison does not agree with native scorer")
    for arm, stats_map in strict.items():
        expected = report["test_answer_checks"][arm]
        if answers[arm].count(INVALID) != expected["invalid_native_labels"] or any(
            expected[k] != v for k, v in stats_map.items()
        ):
            raise ValueError("parser checks disagree")
    return {
        "closure": closure,
        "test_tasks": len(truth),
        "key_position_counts": dict(sorted(Counter(truth).items())),
        "by_condition": {k: describe(v, truth) for k, v in answers.items()},
        "transitions": dict(sorted(transitions.items())),
        "validity_changes": {k: validity[k] for k in ("recovered", "regressed")},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seal-only", action="store_true")
    args = cli.parse_args()
    work = sources.WORK
    if not args.seal_only and not (work / "closure.json").is_file():
        raise SystemExit("seal complete predictions before opening the summary")
    receipt, calls = seal(work)
    print("Verified", receipt["calls"], "calls", receipt["records_sha256"])
    if args.seal_only:
        return
    result = analyze(receipt, calls, json.loads((work / "summary.json").read_text()))
    (work / "position.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
