"""Check the effect of a real catalog reduction, including a changed probe."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from examples import reduced, releases, transfer

from . import retire_tags as experiment


class WithdrawalTests(unittest.TestCase):
    def setUp(self):
        work = Path("work")
        work.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_reduced_parser_and_policy(self):
        report = experiment.verify(self.root)
        self.assertEqual(report, experiment.saved("withdrawal"))
        self.assertTrue(report["confirmed"])
        self.assertEqual(report["forced_successes"], [31, 40, 40])
        self.assertEqual(report["rerouted_successes"], [12, 12, 12])
        self.assertEqual(report["removing_both_losses"], 8)
        self.assertEqual(report["reduced_policy"]["menu"], ["native", "numeric-order"])
        self.assertEqual(report["reduced_policy"]["probes"], ["ordering"])
        self.assertEqual(len(list((self.root / "isolated").iterdir())), 1)

    def test_correct_forced_outputs_do_not_excuse_a_broken_diagnostic(self):
        def defect(root, jobs):
            values = [reduced.inspect_catalog(job) for job in jobs]
            offset = len(releases.DATA) + list(transfer.inputs()).index("python/cpython")
            values[offset]["ordering"] = 0
            return values

        with patch.object(experiment, "isolated", defect):
            report = experiment.verify(self.root)
        self.assertEqual(report["removal_losses"], 0)
        self.assertEqual(report["rerouted_successes"], [12, 12, 11])
        self.assertFalse(report["confirmed"])
        self.assertEqual(report["routing_losses"], ["python/cpython"])

    def test_detect_a_broken_forced_workflow_with_unchanged_selected_output(self):
        def defect(root, jobs):
            values = [reduced.inspect_catalog(job) for job in jobs]
            offset = len(releases.DATA) + list(transfer.inputs()).index("django/django")
            values[offset]["numeric-order"] = None
            return values

        with patch.object(experiment, "isolated", defect):
            report = experiment.verify(self.root)
        self.assertGreater(report["removal_losses"], 0)
        self.assertEqual(report["rerouted_successes"], [12, 12, 12])
        self.assertFalse(report["confirmed"])
