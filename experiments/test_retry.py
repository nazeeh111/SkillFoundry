"""Small exhaustive checks for the archived restart experiment. No network access."""

import json
import math
import tempfile
import unittest
from itertools import combinations, product
from pathlib import Path

from . import elapsed, retry


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.runs = [retry.Run(str(i), (i + 1) * 100, i + 1.0) for i in range(4)]

    def decisions(self, discard):
        return [
            {
                "first": r.identity,
                "tree": int(toggle),
                "longest": int(i == 3),
                "transcript": [(0, 1)],
            }
            for i, (r, toggle) in enumerate(zip(self.runs, discard, strict=True))
        ]

    def test_pair_identity_and_exact_bound(self):
        for labels in product([0, 1], repeat=4):
            outcomes = {r.identity: bool(bit) for r, bit in zip(self.runs, labels, strict=True)}
            for discard in product([0, 1], repeat=4):
                metrics, (k, r, a) = retry.evaluate_run_pair(
                    self.runs, outcomes, self.decisions(discard), sum(discard) / 4
                )
                self.assertEqual(k, sum(labels))
                self.assertEqual(r, sum(discard))
                self.assertEqual(a, sum(x * y for x, y in zip(labels, discard)))
                self.assertEqual(metrics["keep"]["correct"], 3 * k)
                self.assertEqual(metrics["tree"]["correct"], 3 * k + k * r - 4 * a)
                self.assertEqual(metrics["oracle"]["correct"], 12 - (4 - k) * (3 - k))
                self.assertEqual(metrics["oracle"]["tokens"], 2 * metrics["keep"]["tokens"])
                self.assertEqual(metrics["oracle"]["retries"], 12)
                self.assertEqual(metrics["tree"]["retries"], metrics["matched_random"]["retries"])
                self.assertEqual(metrics["tree"]["observations"], 12)
                self.assertLessEqual(metrics["tree"]["correct"], metrics["oracle"]["correct"])

    def test_token_only_tree_ignores_elapsed_time(self):
        training = list(range(14))

        def inputs(scale):
            return {
                t: [
                    retry.Run(f"{t}/{i}", r.tokens, (i + 1) ** scale)
                    for i, r in enumerate(self.runs)
                ]
                for t in range(15)
            }

        original = inputs(1)
        prior = {r.identity: r.tokens < 250 for t in training for r in original[t]}
        fit = elapsed.token_only(original, training, [14], prior)
        self.assertEqual(fit, elapsed.token_only(inputs(5), training, [14], prior))
        # Both cut values are in the middle bin. The actions tie in that bin.
        self.assertEqual(fit["cuts"], [200.0, 300.0])
        self.assertEqual(fit["test"][14], [0, 0, 0, 1])

    def test_permutation_distribution_against_direct_assignment(self):
        terms = [(2, 2, 0), (3, 1, 0), (1, 1, 1), (0, 3, 0)]
        result = retry.conditional(terms)
        assignments = [list(combinations(range(4), n)) for n, _, _ in terms]
        diffs = []
        for labels in product(*assignments):
            delta = 0
            for (_, n, _), good in zip(terms, labels):
                for i in range(4):
                    for j in range(4):
                        if i != j and i < n:
                            delta += int(j in good) - int(i in good)
            diffs.append(delta)
        self.assertEqual(int(result["allocations"]), len(diffs))
        self.assertEqual(result["numerator"], 4)
        self.assertEqual(
            result["two_sided_probability"], sum(abs(x) >= 4 for x in diffs) / len(diffs)
        )
        with self.assertRaises(ValueError):
            retry.conditional([(4, 1, 0)])

    def test_blinded_fit_rejects_any_test_grade(self):
        data = {
            t: [retry.Run(f"{t}/{r.identity}", r.tokens, r.elapsed) for r in self.runs]
            for t in range(15)
        }
        prior = {r.identity: r.tokens < 250 for t in range(14) for r in data[t]}
        tree = retry.fit_and_commit(data, list(range(14)), [14], prior)
        picks = tree["test"][14]
        self.assertLess(picks[0]["tree"], picks[-1]["tree"])
        self.assertTrue(all(len(p["transcript"]) <= 2 for p in picks))
        prior["14/0"] = True
        with self.assertRaisesRegex(ValueError, "outside fit"):
            retry.fit_and_commit(data, list(range(14)), [14], prior)

    def test_only_timed_successes_contribute_to_alternate_measure(self):
        entries = []
        for key, source, success, duration in [
            ("a", "baseline", 1, 1),
            ("a", "baseline", 1, 4),
            ("a", "baseline", 1, -1),
            ("a", "baseline", 0, 3),
            ("b", "estimate", 1, 12),
            ("c", "baseline", 1, 0),
        ]:
            entries.append(
                {
                    "task_source": "HCAST",
                    "task_id": key,
                    "alias": "human",
                    "model": "human",
                    "human_minutes": 2.0,
                    "human_source": source,
                    "started_at": 100,
                    "completed_at": 100 + duration * 60000,
                    "score_binarized": success,
                }
            )
        values, computed, info = retry.baseline(
            "\n".join(map(json.dumps, entries)).encode(), {"a", "b", "c"}
        )
        self.assertEqual(values, {"a": 2.0, "c": 2.0})
        self.assertEqual(set(computed), {"a"})
        self.assertTrue(math.isclose(computed["a"], 2.0))
        self.assertEqual(info["nonpositive_duration"], 2)
        self.assertEqual(info["positive_successes"], 2)
        self.assertEqual(info["estimate_tasks_excluded"], 1)

    def test_checkpoint_and_observation_binding(self):
        from unittest.mock import patch

        work = Path("work")
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as tmp:
            target = Path(tmp) / "seal.json"
            payload = {"a": [2, 1]}
            self.assertEqual(retry.seal(target, payload), retry.seal(target, payload))
            with self.assertRaisesRegex(ValueError, "decision file changed"):
                retry.seal(target, {"a": [1, 2]})
        with patch.object(retry, "grades") as load:
            with self.assertRaisesRegex(ValueError, "commitment"):
                retry.score(b"", ("wrong", {}, [], [], {}, {}))
            load.assert_not_called()
        with self.assertRaisesRegex(ValueError, "first attempt drift"):
            retry.evaluate_run_pair(self.runs[::-1], {}, self.decisions([0] * 4), 0)


if __name__ == "__main__":
    unittest.main()
