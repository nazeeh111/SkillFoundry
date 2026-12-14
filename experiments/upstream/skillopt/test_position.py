"""Independent finite enumeration and guardrails for the position diagnostic."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from itertools import permutations
from pathlib import Path

from .position import describe, distribution, seal


class PositionTests(unittest.TestCase):
    def test_literal_permutations_with_repeated_labels_and_invalid_answers(self):
        for answer, key in [
            ("ABCAB", "CCBBA"),
            ("A-CB-", "DEBBB"),
            ("AAAAA", "BCDEE"),
            ("-A--BA", "EDBABC"),
            ("ABCEDAB", "BACDBEA"),
            ("ABCCCDA", "BCCCCAA"),
        ]:
            counts = [0] * (len(answer) + 1)
            for candidate in permutations(key):
                counts[sum(a == b for a, b in zip(answer, candidate))] += 1
            self.assertEqual(distribution(list(answer), list(key)), counts)

    def test_the_margins_can_force_every_pairing_to_tie(self):
        x = describe(list("BBBBB"), list("ABCBD"))
        self.assertEqual(x["observed"], 2)
        self.assertEqual(x["central_95"], [2, 2])
        self.assertEqual(x["expected_under_permutation"], 2)
        self.assertEqual(x["at_least_observed"], 1.0)
        self.assertEqual(describe(list("-----"), list("ABCBD"))["central_95"], [0, 0])
        for left, right in [([], []), (["A"], ["?"]), (["A"], ["A", "B"])]:
            with self.assertRaises(ValueError):
                distribution(left, right)

    def test_complete_and_unchanged_journal_required(self):
        base = Path("work")
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as tmp:
            work = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                seal(work)
            with closing(sqlite3.connect(work / "generation.sqlite")) as db:
                db.executescript("""
                CREATE TABLE protocol (id INTEGER PRIMARY KEY,config TEXT,binary TEXT);
                INSERT INTO protocol VALUES(1,'sample','worker');
                CREATE TABLE calls (id TEXT PRIMARY KEY, response TEXT);
                """)
                sample = {"text": "attempt", "input_tokens": 5, "output_tokens": 2, "seconds": 1.2}
                with db:
                    db.executemany(
                        "INSERT INTO calls VALUES (?,?)",
                        [
                            (f"{label}/{i:03d}/{arm}", json.dumps(sample))
                            for label, n in (("val", 17), ("test", 125))
                            for i in range(n)
                            for arm in ("no_skill", "checkpoint")
                            if (label, i, arm) != ("test", 124, "checkpoint")
                        ],
                    )
                with self.assertRaisesRegex(ValueError, "complete every"):
                    seal(work)
                self.assertFalse((work / "closure.json").exists())
                with db:
                    db.execute(
                        "INSERT INTO calls VALUES ('test/124/checkpoint',?)", (json.dumps(sample),)
                    )
                closure, records = seal(work)
                self.assertEqual(closure["calls"], 284)
                self.assertEqual(closure, seal(work)[0])
                self.assertEqual(len(records), 284)
                self.assertNotIn("attempt", (work / "closure.json").read_text())
                with db:
                    db.execute(
                        "UPDATE calls SET response=? WHERE id='val/001/no_skill'",
                        (json.dumps({**sample, "seconds": 1.3}),),
                    )
                with self.assertRaisesRegex(ValueError, "changed the sealed journal"):
                    seal(work)


class PublicSummaryTests(unittest.TestCase):
    def test_margins_are_sufficient(self):
        from . import audit, stats

        grades = stats.paired([(1, 1), (0, 1), (1, 0), (0, 0)])
        detail = {
            "test_tasks": 4,
            "validity_changes": {"recovered": 1, "regressed": 1},
            "key_position_counts": {"A": 2, "B": 1, "D": 1},
            "transitions": {
                "same_valid": 1,
                "became_valid": 1,
                "became_invalid": 1,
                "both_invalid": 1,
            },
            "by_condition": {
                "no_skill": describe(list("A-B-"), list("AABD")),
                "checkpoint": describe(list("AA--"), list("AABD")),
            },
        }
        checks = {
            arm: {
                "final_tag": 0,
                "invalid_native_labels": 2,
                "final_tag_correct": 0,
                "at_token_cap": 0,
            }
            for arm in ("no_skill", "checkpoint")
        }
        audit.verify_position(detail, grades, checks)
        for wrong in (0, 2):
            detail["validity_changes"]["recovered"] = wrong
            with self.assertRaisesRegex(ValueError, "correctness"):
                audit.verify_position(detail, grades, checks)
        detail["validity_changes"]["recovered"] = 1
        detail["by_condition"]["no_skill"]["at_least_observed"] = 0
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            audit.verify_position(detail, grades, checks)
        with self.assertRaisesRegex(ValueError, "impossible"):
            audit.position.reference(list("AAAA"), list("ABCD"), 2)

    def test_costs_bind_both_arms(self):
        from .audit import verify_campaign

        closure = {"calls": 2, "records_sha256": "receipt"}
        timing = {"calls": 1, "seconds": 3.01, "input_tokens": 50, "output_tokens": 4}
        shard = {k: [timing.copy()] for k in ("no_skill", "checkpoint")}
        phase = {"calls": 2, "streams_per_condition": 1, "completed": shard}
        campaign = {
            "records_sha256": "receipt",
            "counted_calls": 2,
            "all_earlier_receipts_unchanged": True,
            "stages": [phase],
        }
        totals = {k: timing for k in shard}
        verify_campaign(campaign, totals, closure)
        shard["no_skill"][0]["input_tokens"] += 1
        with self.assertRaisesRegex(ValueError, "wrong per-condition"):
            verify_campaign(campaign, totals, closure)
