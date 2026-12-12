"""Small, independent checks for the logged-outcome adapters."""

import argparse
import json

from adapter import optimize, optimize_dspy


class Unavailable(list):
    def __getitem__(self, index):
        raise AssertionError("an unadmitted validation outcome was read")

    def __iter__(self):
        raise AssertionError("validation scan outside evaluation")


def check(engine):
    programs = ["seed", "first", "second", "both"]
    train = [[0, 0, 0, 0, 1], [1, 0, 1, 1, 1], [0, 1, 1, 1, 0], [1] * 5]
    valid = [[0, 0], [1, 0], [1, 1], [1, 1]]
    results = []
    for budget in (1, 2, 4, 9):
        run = engine(programs, train, valid, budget=budget)
        k = min(budget, 4)
        assert run["best"] == (3 if k > 1 else 0)
        assert run["admitted"] == [0, 3][:k]
        assert len(set(run["visited"])) == len(run["visited"]) == k
        assert run["reflections"] == k - 1
        assert run["engine_metrics"] == 6 * (k - 1) + 2 * min(k, 2)
        assert run["proposal_reads"] == sum(5 * (4 - step) for step in range(1, k))
        assert run["metrics"] == run["engine_metrics"] + run["proposal_reads"]
        results.append(run)
    # A change that scores better on training can still lose on validation.
    reverse = engine(programs, train, valid[::-1], budget=2)
    assert reverse["visited"] == results[1]["visited"]
    assert reverse["best"] == 0
    # Two equally scoring alternatives. Moving the parent's only failure
    # changes the first mutation even with validation held fixed.
    for misses, expected in (([0, 1, 1], 1), ([1, 0, 1], 2)):
        panel = [misses, [1, 0, 1], [0, 1, 1]]
        probe = engine(programs[:3], panel, valid[:3], budget=2)
        assert probe["visited"] == [0, expected]
        assert probe["admitted"] == [0]  # targeting alone cannot pass a tie
    # An unhelpful proposal must not reach validation even if budget remains.
    blocked = engine(programs[:2], [[1], [0]], [[1], Unavailable([0])])
    assert blocked["admitted"] == [0] and blocked["valid_reads"] == 1
    for budget in (0, -1, 1.5):
        try:
            engine(programs, train, valid, budget=budget)
        except ValueError:
            continue
        raise AssertionError("invalid budget accepted")
    return [{k: v for k, v in r.items() if k != "engine"} for r in results]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run these checks without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dspy", action="store_true")
    args = parser.parse_args()
    checks = check(optimize)
    if args.dspy:
        assert check(optimize_dspy) == checks
    print(json.dumps({"native": "passed", "dspy_parity": "passed" if args.dspy else "skipped"}))
