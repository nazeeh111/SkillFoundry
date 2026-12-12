import unittest

from . import credit, retry


class CreditTests(unittest.TestCase):
    def test_threshold_success_can_be_partial(self):
        records = [
            {"run_id": str(i), "score_binarized": b, "score_cont": s}
            for i, (b, s) in enumerate([(1, 0.75), (0, 0.25), (1, 1), (0, 0)])
        ]
        full, values, counts = credit.numbers(records)
        self.assertEqual(full, {"0": False, "1": False, "2": True, "3": False})
        self.assertEqual(counts["binary_1_full_0"], 1)
        runs = {"task": [retry.Run(str(i), 10, 1) for i in range(4)]}
        actions = {"task": [{"first": str(i), "tree": int(i == 0)} for i in range(4)]}
        result = credit.fractional(runs, actions, values)
        self.assertEqual(result["keep_mean"], 0.5)
        self.assertAlmostEqual(result["tree_mean"], (1.25 + 1.25 / 3) / 4)
        self.assertEqual(
            credit.cutoff(runs, actions, values, {"task": 120}, 1.0)["weighted_minutes"], 10
        )
        self.assertEqual(
            credit.cutoff(runs, actions, values, {"task": 120}, 0.75)["weighted_minutes"], -20
        )
        actions["task"].reverse()
        with self.assertRaises(ValueError):
            credit.fractional(runs, actions, values)
        with self.assertRaises(ValueError):
            credit.numbers(records * 2)
        for v in [None, True, 2, -1, float("nan")]:
            with self.assertRaises(ValueError):
                credit.numbers([{**records[0], "score_cont": v}])
