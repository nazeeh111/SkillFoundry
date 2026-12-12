import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from examples import collection, releases, transfer
from skillfoundry import Panel, PanelStore, evaluate
from skillfoundry.core import digest


class TransferTests(unittest.TestCase):
    def setUp(self):
        root = Path("work")
        root.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "transfer.sqlite3"
        self.store = PanelStore(self.root / "policy", Panel(releases.panel()))
        self.store.activate()
        self.spec = collection.inputs()[0]
        self.tags = {
            digest(tags): tags
            for tags in (
                ["v8.1.0", "v8.2.1"],
                ["9.2.0", "9.1.2"],
                ["v5.8.4", "v5.12.1"],
                ["1.9.0", "1.10.0"],
            )
        }
        self.ids = list(self.tags)
        self.log = []

    def state(self):
        with closing(sqlite3.connect(self.db)) as db:
            return {key for (key,) in db.execute("SELECT id FROM receipts")}

    def note(self, label, uid, value):
        event = (label, uid, value)
        self.assertNotIn(event, self.log)
        self.log.append(event)

    def execute(self, uid, changes):
        self.assertNotIn("decisions", self.state())
        self.note("run", uid, changes)
        return digest(releases.run(self.tags[uid], changes))

    def observe(self, uid, probe):
        self.assertNotIn("decisions", self.state())
        self.note("probe", uid, probe)
        return releases.probe(self.tags[uid], probe)

    def audit(self, uid, changes):
        rows = self.state()
        self.assertIn("decisions", rows)
        self.assertNotIn("seal", rows)
        self.assertEqual(sum(k.startswith("run/") for k in rows), 7)
        self.assertNotIn(("run", uid, changes), self.log)
        self.note("audit", uid, changes)
        return digest(releases.run(self.tags[uid], changes))

    def grade(self, uid, artifact):
        rows = self.state()
        self.assertTrue({"decisions", "seal"} <= rows)
        self.assertEqual(sum(k.startswith(("run/", "audit/")) for k in rows), 16)
        self.note("grade", uid, artifact)
        return artifact == digest(transfer.reference(self.tags[uid]))

    def go(self, **opts):
        cbs = {
            "execute": self.execute,
            "observe": self.observe,
            "audit": self.audit,
            "grade": self.grade,
        }
        return evaluate(self.root, self.store, self.spec, self.ids, **{**cbs, **opts})

    def test_resume_during_all_stages_and_verify_no_rescoring(self):
        self.assertIsNone(self.go(limit=0))
        self.assertEqual(self.log, [])
        self.assertIsNone(self.go(limit=15))
        self.assertIn("decisions", self.state())
        self.assertNotIn("seal", self.state())
        self.assertIsNone(self.go(limit=4))
        self.assertEqual(self.log[-1][0], "audit")
        self.assertIsNone(self.go(limit=6))
        self.assertEqual(self.log[-1][0], "grade")
        result = self.go()
        self.assertEqual(self.go(limit=0), result)
        self.assertEqual(
            result["summary"],
            {
                "jobs": 4,
                "native": 1,
                "selected": 4,
                "rescued": 3,
                "regressions": 0,
                "minimum_repairs": 3,
                "joint_only_repairs": 1,
            },
        )
        self.assertEqual(result["usage"]["additional_trials"], 9)
        self.assertEqual(result["usage"]["probes"], 8)
        self.assertLess(result["usage"]["distinct_grades"], 16)
        self.assertEqual(result["cases"][2]["audit"]["minimum"], [list(releases.ACTIONS)])
        self.assertNotIn(b"v5.8.4", self.db.read_bytes())

    def test_no_counterfactual_work_without_explicit_audit(self):
        report = self.go(
            audit=None, grade=lambda uid, sha: sha == digest(transfer.reference(self.tags[uid]))
        )
        self.assertEqual(report["usage"]["additional_trials"], 0)
        self.assertIsNone(report["summary"]["minimum_repairs"])
        self.assertTrue(all(c["audit"] is None for c in report["cases"]))
        self.assertEqual(report["summary"]["selected"], 4)
        with self.assertRaises(ValueError):
            self.go()

    def test_bind_input_order_gate_catalog_and_revocation(self):
        saved = deepcopy(self.spec)
        self.spec["actions"][0]["sha256"] = digest("changed")
        with self.assertRaisesRegex(ValueError, "catalog differs"):
            self.go()
        self.spec = saved
        self.ids.append(next(iter(self.store.panel.prior_ids)))
        with self.assertRaises(ValueError):
            self.go()
        self.assertFalse(self.db.exists())
        self.ids.pop()
        self.assertIsNone(self.go(limit=3))
        self.ids.reverse()
        with self.assertRaises(ValueError):
            self.go()
        self.ids.reverse()
        self.store.rollback()
        with self.assertRaisesRegex(ValueError, "revoked"):
            self.go()
        self.assertEqual(len(self.log), 3)

    def test_rollback_in_probe_stops_before_issuing_an_action(self):
        def stop(uid, q):
            self.store.rollback()
            return 0

        with self.assertRaisesRegex(ValueError, "revoked"):
            self.go(observe=stop)
        self.assertEqual(len(self.log), 1)
        self.assertNotIn("decisions", self.state())

    def test_missing_receipts_after_commit_never_reexecute(self):
        self.assertIsNone(self.go(limit=17))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM receipts WHERE id LIKE 'probe/%'")
        with self.assertRaisesRegex(ValueError, "incomplete sealed"):
            self.go()
        self.assertEqual(len(self.log), 17)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM receipts WHERE id='decisions'")
        with self.assertRaisesRegex(ValueError, "without a decision"):
            self.go()

    def test_abort_on_invalid_observation_or_grade(self):
        with self.assertRaises(ValueError):
            self.go(observe=lambda uid, q: True)
        with self.assertRaises(ValueError):
            self.go(grade=lambda uid, sha: 1)
        self.assertEqual(self.go()["summary"]["selected"], 4)

    def test_training_ids_and_label_order_are_read_only(self):
        panel = self.store.panel
        with self.assertRaises(AttributeError):
            panel.prior_ids = frozenset()
        with self.assertRaises(AttributeError):
            panel.labels = tuple(sorted(panel.labels))
        with self.assertRaisesRegex(ValueError, "prior case"):
            self.store.next(next(iter(panel.prior_ids)))
        run = self.go()
        self.assertEqual(run["cases"][0]["audit"]["minimum"], [["strip-prefix"]])
        self.assertEqual(self.go(limit=0), run)

    def test_example_pins_grader_on_partial_and_complete_resume(self):
        complete, partial = self.root / "full", self.root / "partial"
        self.assertIsNone(transfer.run(partial, audit=True, limit=73))
        original = transfer.run(complete, audit=True)
        read = Path.read_text

        def alternative(path, *args, **kwargs):
            content = read(path, *args, **kwargs)
            if path.name == "transfer.py":
                content = content.replace("return max(names,", "return min(names,")
            return content

        with patch.object(Path, "read_text", alternative):
            for path in (complete, partial):
                with self.assertRaisesRegex(ValueError, "differs from this evidence"):
                    transfer.run(path, audit=True)
        self.assertEqual(transfer.run(complete, audit=True, limit=0), original)
        self.assertEqual(transfer.run(partial, audit=True), original)

    def test_snapshot_receipt_and_independent_version_keys(self):
        data = transfer.inputs()
        for tags in data.values():
            for name in tags:
                self.assertRegex(name, r"^v?(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}$")
            numbers = [tuple(map(int, tag.lstrip("v").split("."))) for tag in tags]
            self.assertEqual(transfer.reference(tags), ".".join(map(str, max(numbers))))
        receipt = json.loads(Path("evidence/tags/transfer.json").read_text())
        self.assertEqual(transfer.run(self.root / "snapshot", audit=True), receipt)
