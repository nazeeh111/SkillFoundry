"""The public receipt is a comparison target, never an execution input."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from skillfoundry import Library, verify_replay
from skillfoundry.cli import main
from skillfoundry.core import digest
from skillfoundry.demo import replay

ROOT = Path(__file__).resolve().parents[1] / "evidence/compact"
ARCHIVE = ROOT / "replay.json"


class PublicReplay(unittest.TestCase):
    def test_both_grids_and_component_effects(self):
        receipt = json.loads(ARCHIVE.read_bytes())
        verified = verify_replay(receipt)
        self.assertEqual(verified["canonical_receipt_sha256"], digest(receipt))
        binding = verified["reconstruction"]
        study = json.loads((ROOT / "manifest.json").read_bytes())
        for field in ("model", "implementation", "protocol", "seed"):
            self.assertEqual(binding[field], study[field])
        self.assertEqual(binding["source"], study["weather"])
        packages = json.loads((ROOT / "packages.json").read_bytes())
        self.assertEqual(binding["active_packages_sha256"], digest(packages))
        for case, rows, partial, value in zip(
            verified["cases"], (7, 4), ("16.60", "16.00"), ("25.50", "20.50"), strict=True
        ):
            self.assertEqual(case["trials_checked"], 16)
            self.assertEqual(case["successful"], ["glossary+merge"])
            self.assertEqual(case["successful"], case["minimum"])
            self.assertEqual(case["successful"], case["joint_only"])
            parts = case["subsets"]
            self.assertEqual(set(parts), {"native", "merge", "glossary", "glossary+merge"})
            self.assertEqual(parts["native"]["rows"], 0)
            self.assertEqual(parts["merge"]["rows"], 0)
            self.assertFalse(parts["glossary"]["pass"])
            self.assertEqual(parts["glossary"]["value"], partial)
            self.assertEqual(
                len(parts["glossary"]["missing_dates"]), rows - parts["glossary"]["rows"]
            )
            self.assertEqual(
                parts[case["chosen"]],
                {
                    "value": value,
                    "rows": rows,
                    "missing_dates": [],
                    "pass": True,
                },
            )

    def test_wrong_numeric_types_missing_trial_and_stale_rows(self):
        for field, change in (
            ("replay.pass", lambda r: r.update({"pass": 1})),
            ("calibration.completed", lambda r: r["calibration"].update(completed=96.0)),
            ("repair.trials.merge", lambda r: r["repair"]["trials"].pop("merge")),
            ("repair.probes", lambda r: r["repair"]["probes"].reverse()),
            ("unfamiliar.after.entries", lambda r: r["unfamiliar"]["after"]["entries"].pop()),
            ("replay.unfamiliar", lambda r: r["unfamiliar"].update(extra=True)),
        ):
            receipt = json.loads(ARCHIVE.read_bytes())
            change(receipt)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                verify_replay(receipt)

    def test_cli_leaves_the_chosen_library_and_partial_calibration_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            with Library(folder) as active:
                paused = active.train(limit=3)
            file = Path(folder) / "library.sqlite3"
            before = file.read_bytes()
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["--state", folder, "verify", "--replay", str(ARCHIVE)]), 0)
            self.assertTrue(json.loads(output.getvalue())["verified"])
            self.assertEqual(file.read_bytes(), before)
            with Library(folder) as active:
                self.assertEqual(active.progress(), paused)
                recovered = replay(active)
            self.assertEqual(digest(recovered), digest(json.loads(ARCHIVE.read_bytes())))
            self.assertTrue(verify_replay(recovered)["verified"])

    def test_cli_refuses_ambiguous_json_before_replay(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("skillfoundry.demo.Library") as factory,
        ):
            path = Path(directory) / "input.json"
            path.write_text('{"pass":true,"pass":false}')
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["verify", "--replay", str(path)]), 2)
            self.assertFalse(out.getvalue())
            self.assertIn("duplicate JSON member", err.getvalue())
            factory.assert_not_called()
