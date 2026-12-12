import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch

from skillfoundry import Job, Library, QwenWords, certify
from skillfoundry.cli import main
from skillfoundry.core import digest
from skillfoundry.handoff import load_key
from skillfoundry.router import FrozenTable
from skillfoundry.words import WEIGHTS

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "evidence/qwen-words"
TABLE = RELEASE / "responses.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class WordTests(unittest.TestCase):
    def setUp(self):
        root = Path("work")
        root.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_no_training_on_edited_recording(self):
        data = read(TABLE)
        data["rows"][0]["text"] = "changed"
        data["sha256"] = digest([data["header"], data["rows"]])
        wrong = self.path / "wrong.json"
        wrong.write_text(json.dumps(data))
        state = self.path / "state"
        with redirect_stderr(io.StringIO()):
            code = main(["--state", str(state), "--word-table", str(wrong), "train"])
        self.assertEqual(code, 2)
        self.assertFalse(state.exists())

    def test_live_request_is_scoped_and_unseen(self):
        model = QwenWords(TABLE)
        request = read(ROOT / "examples/word-report.json")["request"]
        with self.assertRaises(ValueError):
            model.plan(request)
        backend = MagicMock()
        backend.chat.return_value = {
            "text": "Maximum",
            "input_tokens": 110,
            "output_tokens": 2,
            "seconds": 0.1,
        }
        with patch("skillfoundry.words.LocalModel") as worker:
            worker.return_value.__enter__.return_value = backend
            with model.live("binary", "weights") as usage:
                self.assertEqual(model.plan(request), "max")
                self.assertEqual(model.plan(request), "max")
                self.assertEqual(usage["calls"], 1)
                self.assertEqual(worker.call_args.kwargs["expected_sha256"], WEIGHTS)
                self.assertEqual(backend.chat.call_args.args[1], request)
                with self.assertRaises(RuntimeError), model.live("other", "other"):
                    pass
                self.assertEqual(model.plan("Another request"), "max")
                with self.assertRaises(ValueError):
                    model.plan("Over budget")
            with self.assertRaises(ValueError):
                model.plan(request)
        self.assertEqual(backend.chat.call_count, 2)

    def test_replay_export_and_independent_witness(self):
        model = QwenWords(TABLE)
        witness = read(RELEASE / "live.json")
        source = read(ROOT / "examples/word-report.json")
        answer = read(ROOT / "examples/word-key.json")
        self.assertEqual(digest(source), witness["input"])
        self.assertEqual(digest(answer), witness["key"])
        job = Job.load(source)
        report = witness["receipt"]
        self.assertEqual(model.model_id, report["model"])
        self.assertNotEqual(report["before"], answer)
        self.assertEqual(report["after"], answer)
        self.assertEqual(report["usage"]["calls"], 1)
        replay = FrozenTable({job.request: report["after"]["operation"]}, "test")
        proof = certify(job, load_key(answer), replay)
        self.assertEqual(proof, witness["audit"])
        self.assertEqual(proof["minimum"], [report["change"]])
        with Library(self.path, planner=model) as library:
            library.train(limit=2)
        with Library(self.path, planner=model) as library:
            library.train()
            package = read(RELEASE / "packages.json")
            self.assertEqual(library.verify(package)["sha256"], digest(package))
            with patch("skillfoundry.words.LocalModel") as worker:
                worker.return_value.__enter__.return_value.chat.return_value = {
                    "text": "maximum",
                    "input_tokens": 110,
                    "output_tokens": 2,
                    "seconds": 0.1,
                }
                with model.live("binary", "weights"):
                    actual = library.run(job)
            for field in ("before", "after", "change", "probes", "symptom"):
                self.assertEqual(json.loads(json.dumps(actual[field])), report[field])
            library.rollback("dialect")
            self.assertNotIn("selector", library.active())
        with self.assertRaises(ValueError):
            Library(self.path)
