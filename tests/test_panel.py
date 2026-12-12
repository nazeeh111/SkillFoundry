import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from examples.releases import panel, probe, run
from skillfoundry.core import digest
from skillfoundry.panel import Panel, PanelStore


class PanelTests(unittest.TestCase):
    def setUp(self):
        root = Path("work")
        root.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_task_and_rollback(self):
        data = panel()
        training = Panel(data)
        store = PanelStore(self.root, training)
        self.assertTrue(store.activate()["checks"]["passed"])
        for tags, answer, count in [
            (["v5.8.4", "v5.12.1"], "5.12.1", 2),
            (["v5.8.4", "v5.9.5"], "5.9.5", 1),
            (["5.0.15", "5.0.9"], "5.0.15", 1),
            (["1.2.1", "1.3.5"], "1.3.5", 0),
        ]:
            observations = []
            for _ in range(3):
                result = store.next(digest(tags), observations)
                if "changes" in result:
                    break
                q = result["probe"]
                observations.append((q, probe(tags, q)))
            self.assertEqual(run(tags, result["changes"]), answer)
            self.assertEqual(len(result["changes"]), count)
        with self.assertRaises(ValueError):
            store.next(data["cases"][0]["input"])
        self.assertFalse(store.rollback()["active"])
        with self.assertRaises(ValueError):
            PanelStore(self.root, Panel(data)).activate()
        with self.assertRaises(ValueError):
            store.next(digest(tags))
        self.assertFalse(store.read())

    def test_evidence_cannot_grant_capabilities(self):
        data = panel()
        for key in ("shell", "permissions", "grader", "model_provider", "steps"):
            with self.assertRaises(ValueError):
                Panel({**data, key: "arbitrary"})
        with self.assertRaises(ValueError):
            Panel({**data, "cases": data["cases"] + [data["cases"][-1]]})
        with self.assertRaises(ValueError):
            Panel({**data, "cases": list(reversed(data["cases"]))})
        for val in (0, "ok", None):
            copy = deepcopy(data)
            copy["cases"][0]["scores"]["native"] = val
            with self.assertRaises(ValueError):
                Panel(copy)
        copy = deepcopy(data)
        copy["actions"][0]["requires"] = ["numeric-order"]
        with self.assertRaises(ValueError):
            Panel(copy)
        copy = deepcopy(data)
        del copy["cases"][0]["scores"]["numeric-order"]
        with self.assertRaises(ValueError):
            Panel(copy)

    def test_unseen_combinations_need_their_own_witness(self):
        data = panel()
        del data["cases"][6]  # transfer witness for the pair
        tree = Panel(data)
        self.assertFalse(tree.manifest()["checks"]["passed"])
        with self.assertRaises(ValueError):
            PanelStore(self.root, tree).activate()
        self.assertFalse((self.root / "policy.json").exists())
        with self.assertRaises(ValueError):
            PanelStore(self.root, tree).next(digest("future"))

    def test_joint_dependency_and_drift(self):
        data = panel()
        data["actions"][1]["requires"] = ["strip-prefix"]
        for row in data["cases"]:
            del row["scores"]["numeric-order"]
        policy = Panel(data)
        self.assertNotIn("numeric-order", policy.labels)
        store = PanelStore(self.root, policy)
        store.activate()
        with self.assertRaises(ValueError):
            store.next(digest("new"), [("unoffered", 1)])
        with self.assertRaises(ValueError):
            PanelStore(self.root, Panel({**data, "model": "a" * 64})).read()
        record = json.loads(store.path.read_text())
        record["active"] = False
        store.path.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            store.read()
