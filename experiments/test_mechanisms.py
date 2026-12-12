"""Checks for the accounting and matched-transcript analyses."""

import itertools
import json
import unittest
from pathlib import Path

from skillfoundry.core import digest

from .accounting import allocation_distribution, search_cost
from .diagnosis import factorial
from .formats import decode


class MechanismTests(unittest.TestCase):
    def test_exact_discrete_distribution(self):
        counts = [0, 1, 2, 4, 7]
        all_counts = sorted(
            sum(i < k for i, k in zip(indices, counts, strict=True))
            for indices in itertools.product(range(7), repeat=5)
        )
        result = allocation_distribution(counts, 2, schedules=7)
        self.assertAlmostEqual(result["expected"], sum(all_counts) / len(all_counts))
        self.assertAlmostEqual(
            result["chance_at_least_targeted"], sum(x >= 2 for x in all_counts) / len(all_counts)
        )
        self.assertEqual(
            result["random_assignment_central95"], [all_counts[420], all_counts[16386]]
        )
        with self.assertRaises(ValueError):
            allocation_distribution([11], 1)

    def test_cannot_claim_unequal_observations_match(self):
        p = {"fresh": {"probes": [[1, 0]]}, "fixed-probes": {"probes": [[1, 1]]}}
        with self.assertRaisesRegex(ValueError, "not the same transcript"):
            factorial([{"predictions": p}])

    def test_interfaces_are_distinct(self):
        self.assertEqual(decode("A sum, B", "first"), "sum")
        self.assertEqual(decode("A sum, B", "words"), "invalid")
        self.assertEqual(decode("Alpha", "first"), "invalid")
        self.assertEqual(decode(" MINIMUM\n", "words"), "min")
        self.assertEqual(decode("mean.", "words"), "invalid")
        self.assertEqual(decode("maximum", "first"), "invalid")

    def test_spending_and_active_manifest(self):
        base = Path(__file__).resolve().parents[1] / "evidence/compact"
        audit = json.loads((base / "accounting.json").read_text())
        packages = json.loads((base / "packages.json").read_text())
        self.assertEqual(audit["components"]["package_digest"], digest(packages))
        trace = json.loads((base / "search.json").read_text())
        for arm in trace["optimizers"]:
            report = search_cost(arm, trace)
            self.assertLessEqual(report["candidates"], 24)
            self.assertEqual(report["panel_reads"], audit["arms"][arm]["panel_reads"])
            trace["optimizers"][arm][0]["metrics"] += 1
            with self.assertRaises(ValueError):
                search_cost(arm, trace)
