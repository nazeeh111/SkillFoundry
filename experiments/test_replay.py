"""Cheap executable checks for the repository experiment. No upstream imports or inference."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from experiments.analyze import bounds, validate
from experiments.arms import fresh
from experiments.infer import independent
from experiments.study import Ledger, commit
from skillfoundry import Compact
from skillfoundry.demo import unfamiliar
from skillfoundry.suite import SPLITS, cases


class StudyTests(unittest.TestCase):
    def test_exact_query_ceiling_and_ambiguity(self):
        # Four tasks agree on symptom, text and marginal probe distributions.
        # One question cannot resolve parity. A conflicting duplicate bounds accuracy.
        rows = []
        for a, b in [(1, 1), (1, 0), (0, 1), (0, 0), (0, 0)]:
            rows.append(
                {
                    "case": str(len(rows)),
                    "record": {
                        "signal": {"symptom": "x", "words": []},
                        "signs": [a, b, 0, 0, 0],
                        "passed": [1 if (a == b and len(rows) != 4) else 2],
                    },
                }
            )
        ceiling = bounds(rows, True)
        self.assertEqual([ceiling[k] for k in ("zero", "one", "two", "five")], [3, 3, 4, 4])
        self.assertEqual(ceiling["indistinguishable_loss"], 1)

    def test_decision_receives_no_target(self):
        job = unfamiliar().job
        seen = []

        def policy(signal, ask):
            self.assertEqual(set(vars(signal)), {"symptom", "words"})
            self.assertFalse(any("2020" in word for word in signal.words))
            seen.append(1)
            return fresh(signal, ask)

        row = commit(job, Compact(), {"test": policy}, (1, 2))
        self.assertEqual(len(seen), 1)
        self.assertEqual(set(row["test"]), {"artifact", "mask", "probes"})

    def test_resume_commit_is_immutable(self):
        Path("work").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="work", ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "run.sqlite"
            ledger = Ledger(path, {"version": "one"})
            try:
                ledger.save("commit/1", {"action": 1})
                with self.assertRaises(ValueError):
                    ledger.save("commit/1", {"action": 0})
                self.assertEqual(ledger.get("commit/1"), {"action": 1})
                with ledger.db:
                    ledger.db.execute("UPDATE events SET doc='{}' WHERE id='commit/1'")
                with self.assertRaises(ValueError):
                    ledger.get("commit/1")
            finally:
                ledger.db.close()

    def test_public_certificate(self):
        manifest, rows = validate(Path("evidence/compact"))
        self.assertEqual(len(manifest["arms"]), 19)
        self.assertEqual(len(independent()), 20)
        self.assertEqual(
            Counter(r["stage"] for r in rows),
            {s: n for s, n in manifest["cases"].items() if s not in ("train", "valid")},
        )
        for phase in SPLITS:
            self.assertEqual(manifest["cases"][phase], len(cases(phase)))
        for r in rows:
            self.assertEqual(
                r["predictions"]["targeted"]["probes"], r["predictions"]["targeted+h2"]["probes"]
            )
            self.assertEqual(len(r["predictions"]["random"]["probes"]), 2)
