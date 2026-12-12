import json
import tempfile
import unittest
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

from skillfoundry import (
    Compact,
    Job,
    Library,
    Record,
    Signal,
    certify,
    decide,
    execute,
    name,
    parse,
)
from skillfoundry.core import MENU, digest
from skillfoundry.demo import replay, unfamiliar
from skillfoundry.learn import Selector, Strategy, fit
from skillfoundry.library import check_gate
from skillfoundry.suite import HELD, SEEN, SPLITS, audit, cases, corrections


class BoundaryTests(unittest.TestCase):
    def test_rare_signs_have_portable_likelihoods(self):
        # A 3.11 left-to-right sum of 0.05, 8.05 and 0.05 misses the final bit.
        # This column occurs in the published strict Qwen selector.
        records = [Record(str(i), Signal("empty"), (0,) * 5, (0,)) for i in range(8)]
        model = Selector(records, Strategy(prior=0.05))
        absent, _ = model.describe()["signs_if_absent_present"]["window"]
        self.assertEqual(absent, (0.05 / 8.15, 8.05 / 8.15, 0.05 / 8.15))

    def test_menu(self):
        self.assertEqual(len(MENU), 16)
        for m in MENU:
            self.assertEqual(parse(name(m)), m)
        for value in ("grader", "guide+guide", "merge+dialect+window", "../secret", {}, "shell"):
            with self.assertRaises(ValueError):
                parse(value)
        for value in (-1, 32, 7, 1.0, True):
            with self.assertRaises(ValueError):
                name(value)

    def test_job_schema_and_isolation(self):
        example = json.loads(Path("examples/report.json").read_text())
        for bad in (
            "grants",
            "env",
            "grader",
            "labels",
            "memory",
            "executor",
            "max_calls",
            "system",
        ):
            with self.assertRaises(ValueError):
                Job.load({**example, bad: True})
        self.assertEqual(Job.load(example), unfamiliar().job)
        with self.assertRaises(ValueError):
            Job.load({**example, "pages": ["x" * 65537]})
        # CSV strings are data. No spreadsheet formula is ever interpreted.
        job = replace(unfamiliar().job, pages=("date,temp_max\n2020-03-01,=1+2\n",))
        self.assertIsNone(execute(job, 0, Compact()).value)

    def test_diagnostic_budget(self):
        log = []

        def observe(b):
            log.append(b)
            return 0

        def too_many(_, ask):
            for b in (1, 1, 2, 4):
                ask(b)
            return 0

        with self.assertRaises(ValueError):
            decide(too_many, Signal("empty"), observe)
        self.assertEqual(log, [1, 2])
        with self.assertRaises(ValueError):
            decide(lambda s, ask: 1, Signal("short"), observe, allowed=(0,))
        with self.assertRaises(ValueError):
            decide(lambda s, ask: ask(1), Signal("short"), lambda _: "answer")
        with self.assertRaises(ValueError):
            decide(lambda s, ask: 1, Signal("short"), observe, limit=3)

    def test_chronology_and_novelty(self):
        groups = [cases(stage) for stage in SPLITS]
        ids = [case.uid for group in groups for case in group]
        self.assertEqual(len(ids), len(set(ids)))
        for a, b in pairwise(groups):
            self.assertLess(max(c.job.end for c in a), min(c.job.start for c in b))
        self.assertFalse(set(SEEN).intersection(HELD))
        self.assertEqual(len(HELD), 6)
        self.assertTrue(all(m.bit_count() == 2 for m in HELD))

    def test_pair_certificate_and_failures(self):
        c = unfamiliar()
        proof = certify(c.job, c.expected, Compact())
        self.assertEqual(proof["minimum"], ["glossary+merge"])
        self.assertEqual(proof["joint_only"], proof["minimum"])
        self.assertEqual(sum(proof["trials"].values()), 1)
        self.assertFalse(proof["trials"]["native"])
        self.assertEqual(len(proof["trials"]), 16)
        self.assertEqual(corrections(c.expected, execute(c.job, 0, Compact())), 5)
        bad = replace(c.expected, value="400.00")
        self.assertEqual(certify(c.job, bad, Compact())["minimum"], [])

    def test_gate_rejects_unobserved_regression_or_overlap(self):
        win = Record("one", Signal("x"), (0,) * 5, (1,))
        loss = Record("two", Signal("y"), (1,) * 5, (0,))
        same = replace(loss, passed=(0, 1))

        choose = {"one": 1, "two": 1}

        self.assertTrue(check_gate([win], [same], choose)["accepted"])
        for left, right in (
            ([], [same]),
            ([win], []),
            ([win], [loss]),
            ([win], [replace(same, passed=())]),
        ):
            self.assertFalse(check_gate(left, right, {r.uid: 1 for r in left + right})["accepted"])
        with self.assertRaises(ValueError):
            check_gate([win], [win], choose)
        with self.assertRaises(ValueError):
            fit([win], [win])

    def test_indistinguishable_failures_have_incompatible_repairs(self):
        base = unfamiliar()
        a = replace(
            base.job,
            pages=(
                (
                    "temp_max,date\n 7.0 ,2020-02-29\n 12.0 ,2020-03-01\n 16.0 ,2020-03-02\n"
                    " 20.5 ,2020-03-03\n 15.0 ,2020-03-04\n"
                ),
            ),
        )
        b = replace(
            base.job,
            pages=(
                '"TMAX",date\n12.0,2020-03-01\n16.0,2020-03-02\n',
                '"TMAX",date\n20.5,2020-03-03\n15.0,2020-03-04\n',
            ),
        )
        left, right = [audit(replace(base, job=job), Compact()) for job in (a, b)]
        self.assertEqual((left.signal, left.signs), (right.signal, right.signs))
        self.assertEqual(left.passed, (parse("dialect+window"),))
        self.assertEqual(right.passed, (parse("glossary+merge"),))

    def test_different_learned_effects_for_the_same_sign(self):
        # Decode an inverted instrument without changing the outer protocol.
        rows = [
            Record(str(i), Signal("same"), (z, 0, 0, 0, 0), (mask,))
            for i, (z, mask) in enumerate([(1, 1), (0, 0)] * 12)
        ]
        inverse = [replace(r, passed=(1 - r.passed[0],)) for r in rows]
        for data, expected in ((rows, 1), (inverse, 0)):
            model = Selector(data, Strategy(0.05, 1.0, "value"))
            d = decide(model, Signal("same"), lambda b: int(b == 1))
            self.assertEqual(d.probes[0][0], 1)
            self.assertEqual(d.mask, expected)


class IntegrationTests(unittest.TestCase):
    def test_resume_verify_and_revoke(self):
        Path("work").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="work", ignore_cleanup_errors=True) as root:
            with Library(root) as lib:
                self.assertFalse(lib.train(limit=3)["frozen"])
                self.assertEqual(lib.progress()["completed"], 3)
                with self.assertRaises(ValueError):
                    lib.active()
            with self.assertRaises(ValueError):
                Library(root, seed=99)
            with Library(root) as lib:
                result = replay(lib)
                self.assertTrue(result["pass"])
                self.assertEqual(result["repair"]["change"], "glossary+merge")
                self.assertTrue(lib.verify(lib.active()))
                self.assertEqual(len(lib.result()["strategy_trials"]), 24)
                self.assertEqual(len(lib.active()), 6)
                before = digest(lib.result())
                self.assertEqual(lib.run(unfamiliar().job)["after"]["value"], "20.50")
                self.assertEqual(before, digest(lib.result()))
                corrupted = lib.active()
                corrupted["guide"]["description"] = "overwrite grader"
                with self.assertRaises(ValueError):
                    lib.verify(corrupted)
                self.assertEqual(lib.rollback("guide"), ["guide", "selector"])
            with Library(root) as lib:
                lib.train()
                self.assertNotIn("selector", lib.active())
                self.assertEqual(len(lib.active()), 4)
                with self.assertRaises(ValueError):
                    lib.run(unfamiliar().job)
                with lib.conn:
                    lib.conn.execute("UPDATE state SET v='{}' WHERE k='result'")
                with self.assertRaises(ValueError):
                    lib.result()


if __name__ == "__main__":
    unittest.main()
