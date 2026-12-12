"""Small adverse controls for the upstream components. Run after prepare --fetch."""

import itertools
import json
import sqlite3
import unittest
from contextlib import closing

from .adapter import optimize
from .position import analyze
from .replay import ARMS, digest, load_study, score
from .sources import materialize
from .stats import paired, table_one, verify


class ProtocolChecks(unittest.TestCase):
    def test_panel(self):
        class Unavailable(list):
            def __iter__(self):
                raise AssertionError("Unvisited validation row read")

        # The highest-training procedure ties on validation. Its near duplicate
        # then loses priority to the procedure repairing a disjoint miss.
        procedures = ["seed", "tie", "repeat", "other"]
        train = [[0, 0], [1, 0], [0.99, 0], [0, 0.93]]
        valid = [[0], [0], Unavailable([1]), [1]]
        out = optimize(procedures, train, valid, budget=3)
        self.assertEqual((out["best"], out["visited"], out["metrics"]), (3, [0, 1, 3], 11))
        self.assertEqual(optimize(procedures, train, valid, budget=1)["metrics"], 1)
        with self.assertRaises(ValueError):
            optimize(procedures, train, valid, budget=0)
        with self.assertRaises(ValueError):
            optimize(procedures, train, [[float("nan")]] * 4)

    def test_stats(self):
        self.assertEqual([x["gain_pp"] for x in table_one().values()], [23.5, 24.8, 19.1])
        rows = [(0, 1), (0, 1), (1, 0), (0, 0)]
        dist = sorted(
            25 * sum(b - a for a, b in sample) for sample in itertools.product(rows, repeat=4)
        )
        self.assertEqual(paired(rows)["paired_percentile95_pp"], [dist[6], dist[249]])
        self.assertEqual(paired([(0, 1)] * 6)["exact_two_sided_mcnemar_p"], 0.03125)

    def test_score_and_resume_guards(self):
        materialize(False)
        requests, truth, meta, checkpoint = load_study()
        self.assertEqual(len(requests), 284)
        # An in-memory control only. No model, disk checkpoint or public results.
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE protocol (id,config,binary)")
            db.execute("INSERT INTO protocol VALUES (1, ?, 'control')", (digest(meta),))
            db.execute("CREATE TABLE calls (id, response)")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                score(db, requests, truth, meta, checkpoint)
            for key, (_, answer, _) in truth.items():
                for arm in ARMS:
                    correct = (arm == "checkpoint") == key.startswith("val/")
                    text = answer["label"] if correct else "?"
                    out = {"text": text, "input_tokens": 1, "output_tokens": 1, "seconds": 1.0}
                    db.execute("INSERT INTO calls VALUES (?, ?)", (f"{key}/{arm}", json.dumps(out)))
            # Perfect validation, catastrophic test. The gate must not see test labels.
            report = score(db, requests, truth, meta, checkpoint)
            self.assertEqual(report["validation_gate"], "accept_new_best")
            self.assertEqual(report["gate_selected_test_correct"], 0)
            verify(report)
            calls = {key: json.loads(v) for key, v in db.execute("SELECT id,response FROM calls")}
            closure = {
                "configuration": digest(meta),
                "records_sha256": digest(calls),
                "worker": "control",
            }
            analysis = analyze(closure, calls, report)
            self.assertEqual(analysis["by_condition"]["no_skill"]["observed"], 125)
            self.assertEqual(analysis["by_condition"]["checkpoint"]["observed"], 0)
            self.assertEqual(analysis["transitions"], {"became_invalid": 125})
            with self.assertRaisesRegex(ValueError, "provenance"):
                analyze({**closure, "worker": "stale"}, calls, report)
            report["scores"]["test"]["new_correct"] += 1
            with self.assertRaises(ValueError):
                verify(report)
            with self.assertRaisesRegex(ValueError, "Protocol"):
                score(db, requests, truth, {**meta, "context": 1}, checkpoint)


if __name__ == "__main__":
    unittest.main()
