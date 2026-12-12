import json
import unittest
from copy import deepcopy
from pathlib import Path

from skillfoundry import Record, Selector, Strategy, explain
from skillfoundry.core import BITS, Signal, decide, name
from skillfoundry.router import Compact
from skillfoundry.suite import audit, cases


class ExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records = [audit(case, Compact()) for case in cases("train")]
        package = json.loads(Path("evidence/compact/packages.json").read_text())
        payload = package["selector"]["payload"]
        cls.policy = Selector(records, Strategy(**payload["strategy"]))
        cls.demo = json.loads(Path("evidence/compact/replay.json").read_text())["unfamiliar"]

    def test_trace_replays_without_questions_or_key(self):
        fields = {k: self.demo[k] for k in ("symptom", "probes", "change")}
        before = self.policy.describe()
        result = explain(self.policy, fields)
        first, second = result["steps"]
        self.assertEqual(len(first["acquisition_scores"]), 5)
        self.assertEqual(len(second["acquisition_scores"]), 4)
        self.assertNotIn(first["question"], second["acquisition_scores"])
        self.assertEqual(second["preferred_after"]["change"], "glossary+merge")
        self.assertEqual(
            [(s["question"], s["sign"]) for s in result["steps"]], [("dialect", 0), ("merge", 1)]
        )
        self.assertEqual(before, self.policy.describe())

    def test_stale_and_reordered_decisions_fail(self):
        for k, v in [
            ("change", "window"),
            ("probes", []),
            ("probes", self.demo["probes"][::-1]),
            ("probes", [["dialect", True], ["merge", 1]]),
            ("probes", self.demo["probes"] + [["guide", 0]]),
        ]:
            item = deepcopy(self.demo)
            item[k] = v
            with self.assertRaises(ValueError):
                explain(self.policy, item)

    def test_unfamiliar_symptom_and_uncertainty(self):
        data = [
            Record("a", Signal("complete"), (1, 0, 0, 0, 0), (1,)),
            Record("b", Signal("empty"), (0, 0, 0, 0, 0), (0,)),
        ]
        policy = Selector(data, Strategy(acquisition="uncertainty"))
        response = decide(policy, Signal("new"), lambda b: int(b == BITS[0]))
        answer = explain(
            policy,
            {
                "symptom": "new",
                "probes": [[name(b), z] for b, z in response.probes],
                "change": name(response.mask),
            },
        )
        self.assertEqual(answer["cohort"], "*")
        self.assertEqual(answer["acquisition"], "uncertainty")
