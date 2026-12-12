"""Small adverse inputs for the independent archive reanalysis."""

import json
import unittest

from experiments.upstream.gepa.archived import (
    Attempt,
    attempts,
    edits,
    fit_select,
    run_folder,
    score,
    training_folder,
)
from experiments.upstream.gepa.trajectories import arc_lines, arc_pairs


class ArchivedTests(unittest.TestCase):
    def test_sealed_choices_and_same_count_expectation(self):
        success = Attempt(True, 1.0, 40, 2)
        failure = Attempt(False, 2.0, 0, 0)
        pairs = [(failure, success), (success, failure)]
        source = {f"train{i}": pairs[i % 2] for i in range(24)}
        tests = {"x": pairs[0], "y": pairs[1]}
        held = {k: v[0].features() for k, v in tests.items()}
        choices, receipt = fit_select(source, held)
        self.assertEqual(choices, {"x": 1, "y": 0})
        result = score(tests, choices, receipt)
        self.assertEqual(result["selection"]["random_same_count_expected_passes"], 1)
        self.assertEqual(result["selection"]["learned"]["changes"]["new_correct"], 2)
        self.assertIsNone(result["time_both_pass"]["reduction_pct"])
        choices["x"] = 0
        with self.assertRaisesRegex(ValueError, "decisions changed"):
            score(tests, choices, receipt)
        with self.assertRaisesRegex(ValueError, "reused"):
            fit_select(source, {"train0": held["x"]})

    def test_roster_and_skill_integrity(self):
        self.assertEqual(edits("--- x\n+++ x\n@@ -1 +1 @@\n-old\n+new\n existing\n"), 2)
        tr = training_folder("blevesearch")
        prefix = run_folder("blevesearch", "haiku", True)
        record = {
            "instance_id": "A",
            "patch": "anything",
            "test_passed": False,
            "claude_success": True,
            "duration_seconds": 3.25,
            "test_output": "failed",
            "error": None,
        }
        summary = {
            "total": 1,
            "passed": 0,
            "pass_rate": 0,
            "claude_generated_patches": 1,
            "claude_patch_rate": 1,
            "avg_duration": 3.25,
            "results": [record],
        }
        data = {
            tr + "config.json": b"{}",
            prefix + "source_config.json": b"{}",
            tr + "prompts/best_skills.txt": b"one",
            prefix + "skills_raw.txt": b"one\n",
            prefix + "test_ids.txt": b"A\n",
            prefix + "results.jsonl": json.dumps(record).encode(),
            prefix + "summary.json": json.dumps(summary).encode(),
        }

        def read(delta):
            return attempts(
                data | {prefix + k: v for k, v in delta.items()}, "blevesearch", "haiku", True
            )

        attempts_by_id, audit = read({})
        self.assertFalse(attempts_by_id["A"].ok)
        self.assertEqual(audit["grade_differs_from_patch_presence"], 1)
        with self.assertRaisesRegex(ValueError, "skill text"):
            read({"skills_raw.txt": b"other"})
        with self.assertRaisesRegex(ValueError, "roster"):
            read({"test_ids.txt": b"A\nA\n"})
        with self.assertRaisesRegex(ValueError, "summary"):
            read({"summary.json": json.dumps(dict(summary, passed=1)).encode()})

    def test_partial_log_never_invents_grade(self):
        log = (
            b"[12345678] \xe2\x9c[abcdabcd] \xe2\x9c\x97 train=0% test=0% cost=$0.1000\n"
            b"Seed: 1/2 solved (50.0%), cost=$0.20\n"
        )
        visible, lost, totals = arc_lines(log, "Seed")
        self.assertEqual(visible, {"abcdabcd": 0})
        self.assertEqual(lost, {"12345678"})
        self.assertEqual(totals["visible_hits"], 0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            arc_lines(log.replace(b"12345678", b"abcdabcd"), "Seed")
        with self.assertRaisesRegex(ValueError, "malformed"):
            arc_lines(log.replace(b"test=0", b"test=100"), "Seed")
        self.assertEqual(arc_pairs([(0, 1)] * 40)["exact_two_sided_mcnemar_p"], 2**-39)


class UpgradeTests(unittest.TestCase):
    def test_forced_and_chosen_vetoes(self):
        from experiments.upstream.gepa.upgrade import screen

        needs = {"x": (False, True), "y": (True, True)}
        strong = {"x": (True, True), "y": (True, True)}
        only_x = {"x": 1, "y": 0}
        neither = {"x": 0, "y": 0}
        paths = {"policy": (only_x, neither)}
        self.assertTrue(screen(needs, strong, paths)["candidate_for_fresh_withdrawal_trial"])
        self.assertFalse(screen(strong, strong, paths)["witnessed"])
        lost = screen(needs, needs, paths)
        self.assertEqual(lost["workflows"]["switch_native"]["losses"], 0)
        self.assertEqual(lost["workflows"]["remove_after_switch"]["losses"], 1)
        self.assertEqual(lost["selected"]["policy"]["switch"]["losses"], 1)
        # Native keeps both answers after upgrade but the chosen policy switches
        # a native success to an already failing assisted action.
        mixed = {"x": (False, True), "y": (True, False)}
        upgraded = {"x": (True, True), "y": (True, False)}
        both = {"x": 1, "y": 1}
        vetoed = screen(mixed, upgraded, {"policy": (only_x, both)})
        self.assertTrue(vetoed["preserves_forced"])
        self.assertFalse(vetoed["preserves_selected"])
        self.assertFalse(vetoed["candidate_for_fresh_withdrawal_trial"])
        with self.assertRaisesRegex(ValueError, "unpaired"):
            screen(needs, {"x": (True, True)}, paths)
        with self.assertRaisesRegex(ValueError, "choices"):
            screen(needs, strong, {"policy": (only_x, {"x": 1})})
