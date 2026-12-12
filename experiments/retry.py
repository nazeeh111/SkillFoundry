"""Family-held-out restart decisions on archived run metadata.

No agent, human timing or second-attempt information is available to the
policy during selection except the first attempt's elapsed time and tokens.
See docs/retry-plan.md for the design fixed before outcome evaluation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
import statistics
import subprocess
import urllib.request
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from itertools import permutations
from pathlib import Path

from skillfoundry.active import Observation, induce
from skillfoundry.core import canonical, digest

REV = "52cb829c7a2efb2d659285c4b1768d191d97f8d2"
BLOB = "609f904f4b6ae32129388da89d036e00bac511ad94223d2be1e58fc2b45b55cd"
EXPECTED_DECISIONS = "488cead5a06d75d3f899ae91845c3b09da0a9d01c8fa7582904d96ecceaa5531"
SOURCE = "reports/time-horizon-1-1/data/raw/runs.jsonl"
MODELS = ("claude_opus_4_5_inspect", "gemini_3_pro", "gpt_4o_inspect", "o1_inspect")
PAIRS = tuple(permutations(range(4), 2))
NAMES = ("keep", "replace", "longest", "tree", "matched_random", "oracle")
DRAWS = 5000
SEED = 1701


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def materialize(root: Path, fetch: bool):
    root.mkdir(exist_ok=True, parents=True)
    path = root / "durations-1.jsonl"
    if not path.exists() and fetch:
        api = f"repos/METR/eval-analysis-public/contents/{SOURCE}?ref={REV}"
        accept = "application/vnd.github.raw+json"
        if shutil.which("gh"):
            data = subprocess.check_output(
                ["gh", "api", "--hostname", "github.com", api, "-H", f"Accept: {accept}"],
                timeout=120,
            )
        else:
            request = urllib.request.Request(
                f"https://api.github.com/{api}", headers={"Accept": accept}
            )
            with urllib.request.urlopen(request, timeout=120) as stream:
                data = stream.read(16_000_000)
        require(hashlib.sha256(data).hexdigest() == BLOB, "incorrect downloaded file")
        path.write_bytes(data)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == BLOB, "incorrect archive")
    return raw


def records(raw):
    for line in raw.splitlines():
        item = json.loads(line)
        if item["task_source"] == "HCAST":
            yield item


@dataclass(frozen=True)
class Run:
    identity: str
    tokens: int
    elapsed: float

    def features(self):
        return self.tokens, self.elapsed, self.tokens / self.elapsed


def seconds(row):
    return (row["completed_at"] - row["started_at"]) / 1000


def first_attempts(raw):
    """Project to operational metadata alone. No outcome or timing weight is read."""
    candidate = defaultdict(lambda: defaultdict(list))
    family = {}
    for row in records(raw):
        model, task = row["model"], row["task_id"]
        if row["alias"] == "human":
            continue
        require(family.setdefault(task, row["task_family"]) == row["task_family"], "family drift")
        candidate[model][task].append(
            (
                Run(row["run_id"], int(row["tokens_count"]), seconds(row)),
                row["task_version"],
                row["scaffold"],
                row["cloned"],
            )
        )
    selected = {
        model: data
        for model, data in candidate.items()
        if data.keys() == family.keys() and all(len(g) == 4 for g in data.values())
    }
    require(set(selected) == set(MODELS) and len(family) == 157, "unexpected model coverage")
    groups = sorted(set(family.values()), key=lambda s: hashlib.sha256(s.encode()).digest())
    require(len(groups) == 69, "unexpected task families")
    train = sorted(t for t, g in family.items() if g in groups[:34])
    test = sorted(set(family) - set(train))
    require((len(train), len(test)) == (66, 91), "changed assignment")
    sets = {}
    for model, tasks in selected.items():
        sets[model] = {}
        for t, rows in tasks.items():
            require(len({(v, s) for _, v, s, _ in rows}) == 1, "mixed source per task")
            require(all(clone == 0 for _, _, _, clone in rows), "clone in cohort")
            runs = tuple(sorted((r for r, *_ in rows), key=lambda r: r.identity))
            require(len({r.identity for r in runs}) == 4, "repeated run")
            require(all(r.tokens > 0 and r.elapsed > 0 for r in runs), "invalid telemetry")
            sets[model][t] = runs
    return family, train, test, sets


def grades(raw, task_ids):
    """Expose the allowed block only. Evaluation calls this again after commitment."""
    allowed = set(task_ids)
    result = defaultdict(dict)
    for row in records(raw):
        if row["model"] not in MODELS or row["task_id"] not in allowed:
            continue
        value = row["score_binarized"]
        require(type(value) is int and value in (0, 1), "missing binary outcome")
        group = result[row["model"]]
        require(row["run_id"] not in group, "duplicate run identity")
        group[row["run_id"]] = bool(value)
    require(set(result) == set(MODELS), "missing model")
    require(all(len(g) == 4 * len(allowed) for g in result.values()), "incomplete scores")
    return result


def fit_and_commit(data, train, test, past):
    """Choose using only the first run. A retry discards it before seeing the next run."""
    require(not set(train) & set(test), "reused task")
    require(set(past) == {r.identity for t in train for r in data[t]}, "feedback outside fit")
    vectors = [r.features() for t in train for r in data[t]]
    limits = [statistics.quantiles(col, n=3, method="inclusive") for col in zip(*vectors)]

    def classify(r):
        return tuple(
            -1 if x < lo else 1 if x > hi else 0
            for x, (lo, hi) in zip(r.features(), limits, strict=True)
        )

    training = []
    for t in train:
        runs = data[t]
        for i, j in PAIRS:
            a, b = runs[i], runs[j]
            training.append(
                Observation(
                    digest([t, a.identity, b.identity]),
                    classify(a),
                    (past[a.identity], past[b.identity]),
                )
            )
    tree = induce(training, depth=2, min_leaf=36)
    picks = {}
    for t in test:
        choices = []
        for run in data[t]:
            signs = classify(run)
            choose, transcript = tree.select(signs.__getitem__)
            choices.append(
                {
                    "first": run.identity,
                    "transcript": transcript,
                    "tree": choose,
                    "longest": int(signs[1] == 1),
                }
            )
        picks[t] = choices
    return {"limits": limits, "tree": asdict(tree), "test": picks}


def seal(path, payload):
    raw = (canonical(payload) + "\n").encode()
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    require(path.read_bytes() == raw, "decision file changed, use an independent directory")
    return digest(payload)


def baseline(raw, expected):
    """Only read human effort after all decisions are fixed."""
    minutes, origin = {}, {}
    times = defaultdict(list)
    assessments = Counter()
    for row in records(raw):
        key = row["task_id"]
        if key not in expected or (row["model"] not in MODELS and row["alias"] != "human"):
            continue
        source, value = row["human_source"], row["human_minutes"]
        require(source in ("baseline", "estimate"), "unknown time provenance")
        require(origin.setdefault(key, source) == source, "time provenance changed")
        if source == "estimate":
            continue
        require(value > 0 and minutes.setdefault(key, value) == value, "time disagreement")
        if row["alias"] == "human":
            assessments["archived_human_runs"] += 1
            if seconds(row) <= 0:
                assessments["nonpositive_duration"] += 1
            if row["score_binarized"] == 1:
                assessments["successful"] += 1
                if seconds(row) > 0:
                    times[key].append(seconds(row) / 60)
                    assessments["positive_successes"] += 1
    require(set(origin) == set(expected), "missing time record")
    reconstructed = {key: statistics.geometric_mean(t) for key, t in times.items()}
    errors = [abs(t / minutes[k] - 1) for k, t in reconstructed.items()]
    audit = {
        **assessments,
        "baseline_tasks": len(minutes),
        "estimate_tasks_excluded": len(expected) - len(minutes),
        "reconstructed_tasks": len(times),
        "within_five_percent": sum(e <= 0.05 for e in errors),
        "median_absolute_relative_difference": round(statistics.median(errors), 8),
    }
    return minutes, reconstructed, audit


def conditional(terms):
    """Distribution of the integer numerator under independent within-task permutations."""
    law = Counter({0: 1})
    observed = 0
    for k, r, a in terms:
        require(
            0 <= k <= 4 and 0 <= r <= 4 and max(k + r - 4, 0) <= a <= min(k, r),
            "infeasible number of replacements",
        )
        observed += r * k - 4 * a
        step = Counter()
        for x in range(max(k + r - 4, 0), min(k, r) + 1):
            step[r * k - 4 * x] = math.comb(r, x) * math.comb(4 - r, k - x)
        require(step.total() == math.comb(4, k), "incomplete permutation law")
        state = Counter()
        for d, n in law.items():
            for e, m in step.items():
                state[d + e] += n * m
        law = state
    require(sum(d * n for d, n in law.items()) == 0, "asymmetric mean")
    tail = sum(n for d, n in law.items() if abs(d) >= abs(observed))
    return {
        "numerator": observed,
        "pair_denominator": 12 * len(terms),
        "extreme_allocations": str(tail),
        "allocations": str(law.total()),
        "two_sided_probability": tail / law.total(),
    }


def cluster_interval(terms, family):
    """Paired family bootstrap. Aggregate over observations inside each sampled family."""
    buckets = defaultdict(list)
    for key in sorted(terms):
        buckets[family[key]].append(terms[key])
    totals = [tuple(math.fsum(x) for x in zip(*buckets[name])) for name in sorted(buckets)]
    require(totals and all(d > 0 for _, d in totals), "no valid denominator")
    rng = random.Random(SEED)
    samples = []
    for _ in range(DRAWS):
        a, b = zip(*(rng.choice(totals) for _ in totals))
        samples.append(math.fsum(a) / math.fsum(b))
    samples.sort()
    values, weights = zip(*totals)
    return {
        "tasks": len(terms),
        "families": len(totals),
        "rate": round(math.fsum(values) / math.fsum(weights), 8),
        "percentile_95": [round(samples[j], 8) for j in (DRAWS // 40, DRAWS - 1 - DRAWS // 40)],
    }


def evaluate_run_pair(runs, win, decisions, matched):
    """Average over first and alternate attempts, including the cost of a discarded attempt."""
    require([d["first"] for d in decisions] == [r.identity for r in runs], "first attempt drift")
    metrics = {key: Counter() for key in NAMES}
    answers = [int(win[r.identity]) for r in runs]
    for i, j in PAIRS:
        first, second = runs[i], runs[j]
        left, right = answers[i], answers[j]
        row = decisions[i]
        for name, rate in (
            ("keep", 0),
            ("replace", 1),
            ("longest", row["longest"]),
            ("tree", row["tree"]),
            ("matched_random", matched),
            ("oracle", int(right > left)),
        ):
            info = metrics[name]
            retry = 1 if name == "oracle" else rate
            info["correct"] += left + rate * (right - left)
            info["rescued"] += rate * (1 - left) * right
            info["lost"] += rate * left * (1 - right)
            info["retries"] += retry
            info["observations"] += (
                len(row["transcript"]) if name == "tree" else int(name == "longest")
            )
            info["seconds"] += first.elapsed + retry * second.elapsed
            info["tokens"] += first.tokens + retry * second.tokens
    discarded = [w for w, d in zip(answers, decisions, strict=True) if d["tree"]]
    term = sum(answers), len(discarded), sum(discarded)
    k, r, a = term
    native = metrics["keep"]["correct"]
    require(native == 3 * k == metrics["replace"]["correct"], "unbalanced ordering")
    require(abs(native - metrics["matched_random"]["correct"]) < 1e-8, "invalid random control")
    require(metrics["tree"]["correct"] - native == r * k - 4 * a, "pair identity failed")
    return metrics, term


def summarize(data, choices, win, families, times, alt):
    test = choices["test"]
    require(set(win) == {r.identity for t in test for r in data[t]}, "evaluation coverage")
    matched = sum(d["tree"] for group in test.values() for d in group) / (4 * len(test))
    table, terms = {}, []
    for t in test:
        table[t], term = evaluate_run_pair(data[t], win, test[t], matched)
        terms.append(term)
    rates = {}
    for name in NAMES:
        rows = [entry[name] for entry in table.values()]
        rates[name] = {m: round(math.fsum(r[m] for r in rows) / len(PAIRS), 8) for m in rows[0]}
        rates[name]["score"] = round(rates[name]["correct"] / len(test), 8)
    require(rates["tree"]["retries"] == rates["matched_random"]["retries"], "unequal charges")

    def workload(weights):
        task_minutes = {k: weights[k] for k in test if k in weights}
        unresolved, minutes = {}, {}
        for name in NAMES:
            errors = {k: 1 - table[k][name]["correct"] / 12 for k in task_minutes}
            unresolved[name] = round(math.fsum(errors.values()), 8)
            minutes[name] = round(math.fsum(task_minutes[k] * e for k, e in errors.items()), 8)
        return {
            "all_baseline_minutes": round(math.fsum(task_minutes.values()), 8),
            "unresolved": unresolved,
            "minutes_unresolved": minutes,
            "fraction_saved": cluster_interval(
                {k: (v * gains[k][0] / 12, v) for k, v in task_minutes.items()}, families
            ),
        }

    gains = {t: (table[t]["tree"]["correct"] - table[t]["keep"]["correct"], 12) for t in test}
    return {
        "decisions_sha256": digest(choices["test"]),
        "fit": {k: choices[k] for k in ("limits", "tree")},
        "held_out": rates,
        "chance": conditional(terms),
        "completion_gain": cluster_interval(gains, families),
        "published_baselines": workload(times),
        "timestamp_sensitivity": workload(alt),
        "unchanged_score_tasks": sum(a == 0 for a, _ in gains.values()),
        "improved_tasks": sum(a > 0 for a, _ in gains.values()),
        "worsened_tasks": sum(a < 0 for a, _ in gains.values()),
    }


def freeze(raw, path):
    families, training, held, data = first_attempts(raw)
    past = grades(raw, training)
    decisions = {
        model: fit_and_commit(data[model], training, held, past[model]) for model in MODELS
    }
    bound = seal(path, {"source": BLOB, "models": decisions})
    print("Sealed four models before evaluating any held-out run", bound, flush=True)
    return bound, families, training, held, data, decisions


def score(raw, frozen):
    bound, families, training, held, data, decisions = frozen
    require(digest({"source": BLOB, "models": decisions}) == bound, "invalid commitment")
    win = grades(raw, held)
    times, alt, audit = baseline(raw, families)
    require(len(times) == 94 and len(set(held) & times.keys()) == 59, "time roster drift")
    return {
        "source": {
            "repo": "METR/eval-analysis-public",
            "commit": REV,
            "sha256": BLOB,
            "path": SOURCE,
        },
        "seal": bound,
        "test_roster": digest(held),
        "fit_roster": digest(training),
        "training": {
            "tasks": len(training),
            "families": 34,
            "attempts_per_model": 4 * len(training),
        },
        "test": {"tasks": len(held), "families": 35, "attempts_per_model": 4 * len(held)},
        "attempts_total": 4 * len(MODELS) * len(families),
        "human_check": audit,
        "bootstrap": {"seed": SEED, "draws": DRAWS, "cluster": "family"},
        "models": {
            model: summarize(data[model], decisions[model], win[model], families, times, alt)
            for model in MODELS
        },
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, default=Path("work/human"))
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--seal-only", action="store_true")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    raw = materialize(args.work, args.fetch)
    frozen = freeze(raw, args.work / "retry-seal.json")
    require(frozen[0] == EXPECTED_DECISIONS, "decisions differ from the published commitment")
    if args.seal_only:
        return
    result = score(raw, frozen)
    out = args.out or args.work / "retry.json"
    out.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n", "utf-8")
    print("Scored 91 test jobs per model", digest(result), flush=True)


if __name__ == "__main__":
    main()
