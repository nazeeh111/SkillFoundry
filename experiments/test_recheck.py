import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from skillfoundry.core import digest

from .runtime.recheck import compare


class WorkerComparisonTests(unittest.TestCase):
    def test_fresh_build_against_both_saved_runs(self):
        from .infer import WEIGHTS

        folder = Path("evidence/gguf")
        saved = json.loads((folder / "rebuild.json").read_bytes())
        worker = Path("integrations/gguf.cpp").read_bytes()
        self.assertEqual(saved["worker_source"], hashlib.sha256(worker).hexdigest())
        self.assertEqual(saved["weights"], WEIGHTS)
        self.assertEqual(saved["ignored_fields"], ["seconds"])
        for model, name in (("qwen", "letters"), ("qwen-words", "words")):
            first = folder.parent / model / "responses.json"
            repeated = folder / f"rebuilt-{name}.json"
            info = compare(first, repeated)
            self.assertEqual(info, saved["checks"][model])
            self.assertEqual(info["unchanged"], info["requests"])
            self.assertEqual(info["requests"], 116)
            self.assertNotEqual(info["original"]["receipt"], info["rebuild"]["receipt"])

    def test_durations_and_bound_content(self):
        source = Path("evidence/qwen/responses.json")
        data = json.loads(source.read_text())

        def save(path):
            data["sha256"] = digest([data["header"], data["rows"]])
            path.write_text(json.dumps(data))

        base = Path("work")
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as tmp:
            other = Path(tmp) / "measurements.json"
            data["rows"][0]["seconds"] = 77.0
            save(other)
            info = compare(source, other)
            self.assertEqual(info["unchanged"], 116)
            self.assertNotEqual(info["original"]["receipt"], info["rebuild"]["receipt"])
            self.assertEqual(info["original"]["content"], info["rebuild"]["content"])
            data["rows"][0]["text"] = "some other text"
            data["rows"][1]["output_tokens"] = 7
            save(other)
            info = compare(source, other)
            self.assertEqual(info["unchanged"], 114)
            self.assertEqual(info["token_differences"], [1])
            self.assertEqual(info["reply_differences"], [0])
            data["rows"].reverse()
            save(other)
            with self.assertRaisesRegex(ValueError, "protocol or prompt"):
                compare(source, other)
            data["rows"].reverse()
            other.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "changed planner"):
                compare(source, other)
