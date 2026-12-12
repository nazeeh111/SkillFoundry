"""No dataset download required for checks of the human-workload calculation."""

import json
import unittest
from pathlib import Path

from .workload import METHODS, compare_tails, fit_and_predict, tails


class WorkloadTest(unittest.TestCase):
    def test_unordered_effort_cannot_be_collapsed_to_minutes(self):
        self.assertEqual(tails([1, 2, 3, 4]), [10, 9, 7, 4])
        self.assertEqual(compare_tails([3, 0], [0, 1])["burden"], "crossing")
        self.assertEqual(compare_tails([3, 0], [2, 1])["burden"], "lower")
        self.assertEqual(compare_tails([1, 1], [1, 1])["burden"], "equal")
        self.assertEqual(compare_tails([2, 2], [1, 1])["burden"], "higher")

    def test_future_labels_rejected(self):
        fx = {str(k): (k, k + 1, 1) for k in range(61)}
        known = {str(k): (k < 40, k >= 40) for k in range(60)}
        args = (list(known), ["60"], fx)
        got, _ = fit_and_predict(*args, known)
        self.assertEqual(got["60"][0], 1)
        with self.assertRaises(ValueError):
            fit_and_predict(*args, {**known, "60": (True, False)})
        with self.assertRaises(ValueError):
            fit_and_predict(list(known), ["1"], fx, known)

    def test_released_margins(self):
        root = Path(__file__).resolve().parents[1] / "evidence/software"
        release = json.loads((root / "workload.json").read_text())
        earlier = json.loads((root / "aggregate.json").read_text())["checked"]
        self.assertEqual(
            release["archive"], json.loads((root / "aggregate.json").read_text())["revision"]
        )
        for method in METHODS:
            self.assertEqual(release["by_project"]["resolved"][method], earlier["totals"][method])
        for analysis in ("by_project", "chronological"):
            report = release[analysis]
            self.assertEqual(report["tasks"], sum(report["population_by_band"]))
            for method in METHODS:
                solved = report["resolved"][method]
                self.assertEqual(solved + sum(report["unresolved"][method]), report["tasks"])
                for residual, total in zip(
                    report["unresolved"][method], report["population_by_band"], strict=True
                ):
                    self.assertLessEqual(residual, total)
            for other in ("fixed", "native"):
                effect = compare_tails(
                    report["unresolved"]["adaptive"], report["unresolved"][other]
                )
                observed = report["adaptive_minus_" + other]
                self.assertEqual(effect, {k: observed[k] for k in effect})
            a = report["resolved"]["adaptive"] - report["resolved"]["fixed"]
            self.assertEqual(
                a,
                report["margins"]["adaptive_over_fixed"] - report["margins"]["fixed_over_adaptive"],
            )
