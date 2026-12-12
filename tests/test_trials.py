import sqlite3
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from examples.collection import inputs, run
from examples.releases import panel
from skillfoundry import Panel, collect, panel_retirement
from skillfoundry.core import digest


class TrialTests(unittest.TestCase):
    def setUp(self):
        root = Path("work")
        root.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spec, self.cases, self.calls = inputs()
        self.db = self.root / "trials.sqlite3"

    def test_seal_occurs_before_first_grade_and_resume_never_calls_twice(self):
        events = []

        def spy(name):
            def wrapped(uid, value):
                if name == "grade":
                    with closing(sqlite3.connect(self.db)) as connection:
                        self.assertEqual(
                            connection.execute(
                                "select count(*) from receipts where id='seal'"
                            ).fetchone()[0],
                            1,
                        )
                    self.assertEqual(sum(k == "execute" for k, _, _ in events), len(self.cases) * 4)
                    self.assertEqual(sum(k == "observe" for k, _, _ in events), len(self.cases) * 2)
                self.assertNotIn((name, uid, value), events)
                events.append((name, uid, value))
                return self.calls[name](uid, value)

            return wrapped

        callbacks = {key: spy(key) for key in self.calls}
        self.assertIsNone(collect(self.root, self.spec, self.cases, limit=0, **callbacks))
        self.assertEqual(events, [])
        self.assertIsNone(collect(self.root, self.spec, self.cases, limit=53, **callbacks))
        self.assertEqual(len(events), 53)
        self.assertFalse(any(k == "grade" for k, _, _ in events))
        self.assertIsNone(collect(self.root, self.spec, self.cases, limit=2, **callbacks))
        self.assertEqual(events[-1][0], "grade")
        for _ in range(2):
            self.assertEqual(collect(self.root, self.spec, self.cases, **callbacks), panel())
        self.assertLess(sum(k == "grade" for k, _, _ in events), len(self.cases) * 4)
        self.assertNotIn(b"v11.4.3", self.db.read_bytes())

    def test_abort_and_retry_without_grading_half_an_experiment(self):
        def interrupted(*args):
            raise RuntimeError("executor unavailable")

        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            collect(self.root, self.spec, self.cases, **{**self.calls, "observe": interrupted})
        with self.assertRaises(ValueError):
            run(self.root, upgraded=True)
        obtained = run(self.root)
        self.assertTrue(Panel(obtained).manifest()["checks"]["passed"])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("delete from receipts where id='seal'")
        with self.assertRaisesRegex(ValueError, "without a seal"):
            run(self.root)

    def test_corrupt_or_incomplete_journal(self):
        run(self.root)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("delete from receipts where id like 'run/%' ")
        with self.assertRaisesRegex(ValueError, "incomplete sealed"):
            run(self.root)

    def test_no_unreviewed_fields_or_fake_observations(self):
        with self.assertRaises(ValueError):
            collect(self.root, self.spec, self.cases[:-2], **self.calls)
        with self.assertRaises(ValueError):
            collect(self.root, {**self.spec, "permissions": "write"}, self.cases, **self.calls)
        self.assertFalse(self.db.exists())
        for k, value in (("execute", "private body"), ("observe", True), ("grade", 1)):
            callbacks = {**self.calls, k: lambda *args, bad=value: bad}
            with self.assertRaises(ValueError):
                collect(self.root / k, self.spec, self.cases, **callbacks)
        self.assertNotIn(b"private body", (self.root / "execute" / "trials.sqlite3").read_bytes())

    def test_replacement_can_retire_only_the_redundant_parser(self):
        a = run(self.root / "first")
        b = run(self.root / "second", upgraded=True)
        check = panel_retirement(a, b)
        self.assertEqual(check["retire_now"], [["strip-prefix"]])
        self.assertEqual(check["upgrade_losses"], 0)
        self.assertTrue(
            all(t["lost"] for t in check["attempts"] if "numeric-order" in t["disabled"])
        )
        b["cases"][-1]["scores"]["native"] = False
        self.assertEqual(panel_retirement(a, b)["retire_now"], [])

    def test_disabling_a_prerequisite_also_removes_its_consumers(self):
        a, b = panel(), run(self.root, upgraded=True)
        for side in (a, b):
            side["actions"][1]["requires"] = ["strip-prefix"]
            for r in side["cases"]:
                del r["scores"]["numeric-order"]
        check = panel_retirement(a, b)
        self.assertEqual(check["disables"]["strip-prefix"], ["strip-prefix", "numeric-order"])
        self.assertEqual(len(check["attempts"]), 2)
        self.assertFalse(check["retire_now"])
        for key in ("checker", "model", "scope"):
            with self.assertRaises(ValueError):
                panel_retirement(a, {**b, key: a["model"] if key == "model" else digest("changed")})
        altered = deepcopy(b)
        altered["cases"][1]["input"] = digest("elsewhere")
        with self.assertRaises(ValueError):
            panel_retirement(a, altered)

    def test_only_store_issues_new_decisions(self):
        from skillfoundry import PanelStore
        from skillfoundry.active import Node

        model = Panel(panel())
        store = PanelStore(self.root, model)
        uid = digest(["v5.8.4", "v5.12.1"])
        answers = [("tagged", 1), ("ordering", 1)]
        self.assertFalse(hasattr(model, "next"))
        with self.assertRaises(ValueError):
            store.next(uid, answers)
        store.activate()
        self.assertEqual(store.next(uid, answers)["changes"], ["strip-prefix", "numeric-order"])
        prior = model.policy
        model.policy = Node(0)
        with self.assertRaisesRegex(ValueError, "runtime policy"):
            store.next(uid)
        model.policy = prior
        store.rollback()
        with self.assertRaises(ValueError):
            store.next(uid, answers)
        self.assertFalse(hasattr(model, "next"))

    def test_ambiguous_nested_json_rejected_before_activation(self):
        import io
        import json
        from contextlib import redirect_stderr

        from skillfoundry.cli import main
        from skillfoundry.wire import loads

        raw = json.dumps(panel())
        original = '"numeric-order": true'
        at = raw.index(original, raw.index(panel()["cases"][5]["input"]))
        duplicate = raw[:at] + '"numeric-order": false, ' + raw[at:]
        file = self.root / "bad.json"
        file.write_text(duplicate)
        message = io.StringIO()
        with redirect_stderr(message):
            self.assertEqual(main(["--state", str(self.root), "panel", "activate", str(file)]), 2)
        self.assertIn("duplicate JSON member", message.getvalue())
        self.assertFalse((self.root / "policy.json").exists())
        for data in ('{"choices":[],"choices":["E"]}', '{"x":NaN}', "[" * 4096 + "]" * 4096):
            with self.assertRaises(ValueError):
                loads(data)

    def test_rerouting_loss_vetoes_grid_safe_removal(self):
        a, b = panel(), run(self.root, upgraded=True)
        b["cases"][2]["scores"].update({"native": True, "strip-prefix": True})
        b["model"] = digest("new")
        check = panel_retirement(a, b)
        self.assertEqual(check["upgrade_losses"], 0)
        self.assertEqual(check["maximal_safe_sets_on_replacement"], [["strip-prefix"]])
        self.assertTrue(check["selected_policy"]["replacement_gate"])
        self.assertEqual(
            check["selected_policy"]["first_loss"],
            [a["cases"][5]["input"], "numeric-order", "native"],
        )
        self.assertFalse(check["retire_now"])

    def test_closed_witness_distinguishes_joint_from_untestable(self):
        old = panel()
        uid = old["cases"][6]["input"]
        pair = ["strip-prefix", "numeric-order"]
        explanation = Panel(old).explain(uid)
        self.assertEqual(explanation["joint_only"], [pair])
        self.assertEqual(explanation["minimum_size"], 2)
        self.assertEqual(explanation["minimum"], [pair])
        with self.assertRaises(ValueError):
            Panel(old).explain(digest("fresh"))
        old["actions"][1]["requires"] = pair[:1]
        for row in old["cases"]:
            del row["scores"]["numeric-order"]
        explanation = Panel(old).explain(uid)
        self.assertFalse(explanation["joint_only"])
        self.assertEqual(explanation["dependency_constrained"], [pair])

    def test_manifest_checks_accept_panel_on_stdin(self):
        import io
        import json
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from skillfoundry import PanelStore
        from skillfoundry.cli import main

        store = PanelStore(self.root, Panel(panel()))
        instructions = store.activate()
        for key, active in (("verify", True), ("rollback", False), ("verify", False)):
            out = io.StringIO()
            with patch("sys.stdin", io.StringIO(json.dumps(panel()))), redirect_stdout(out):
                self.assertEqual(main(["--state", str(self.root), *instructions[key][1:]]), 0)
            self.assertEqual(json.loads(out.getvalue())["active"], active)
