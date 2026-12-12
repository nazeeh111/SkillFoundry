"""Adverse controls from the independent review, including restart and score leakage."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from skillfoundry import Compact, Library, Record, Signal, cli, execute
from skillfoundry.codex import Codex
from skillfoundry.core import BITS, MENU
from skillfoundry.demo import unfamiliar
from skillfoundry.handoff import local_trial, request
from skillfoundry.library import train_library
from skillfoundry.report import Job


class PromotionTests(unittest.TestCase):
    def setUp(self):
        Path("work").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir="work", ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / "library.sqlite3"

    def test_frozen_gate_predictions(self):
        rows = [
            Record(str(i), Signal("complete"), (i % 2, 0, 0, 0, 0), (i % 2,)) for i in range(26)
        ]
        check = [replace(rows[1], uid="check-" + str(b), passed=(b,)) for b in BITS]
        loss = replace(rows[1], uid="costly", passed=(0, 2, 4, 8, 16))
        logs = {
            "train": rows[:24],
            "valid": rows[24:],
            "transfer_gate": check,
            "regression_gate": [loss],
        }
        bad = train_library(logs, {})["gates"]["selector"]
        self.assertFalse(bad["accepted"])
        self.assertIn("guide", bad["blocked_by"])
        self.assertEqual(bad["regression"]["losses"], ["costly"])
        logs["regression_gate"] = [replace(loss, passed=MENU)]
        good = train_library(logs, {})["gates"]["selector"]
        self.assertEqual(bad["decisions"], good["decisions"])
        self.assertTrue(good["accepted"])

    def test_no_write_on_unrecognized_library(self):
        con = sqlite3.connect(self.path)
        con.execute("CREATE TABLE existing(value TEXT)")
        con.commit()
        con.close()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            Library(self.base)
        self.assertEqual(before, self.path.read_bytes())

    def test_missing_control_fails_closed_without_rebinding(self):
        for key in ("binding", "revocations"):
            root = self.base / key
            with Library(root) as lib, lib.conn:
                lib.conn.execute("DELETE FROM state WHERE k=?", (key,))
            db = root / "library.sqlite3"
            before = db.read_bytes()
            for model in (Compact(), Compact(2)):
                with self.assertRaises(ValueError):
                    Library(root, planner=model)
                self.assertEqual(db.read_bytes(), before)

    def test_null_export_and_rollback_snapshot(self):
        with Library(self.base) as lib:
            lib.train()
            with self.assertRaises(ValueError):
                lib.verify(None)
            lib.rollback("guide")
            snap = lib.active()
            proof = lib.verify(snap)
            self.assertEqual(proof["verified"], sorted(snap))
            self.assertEqual(proof["disabled"], ["guide", "selector"])
            with lib.conn:
                lib.conn.execute("DELETE FROM state WHERE k='revocations'")
            with self.assertRaises(ValueError):
                lib.active()
        with self.assertRaises(ValueError):
            Library(self.base)

    def test_null_file(self):
        path = self.base / "null.json"
        path.write_text("null")
        with redirect_stderr(io.StringIO()) as err:
            code = cli.main(["--state", str(self.base), "verify", "--export", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("object", err.getvalue())


class InputTests(unittest.TestCase):
    def test_returned_reports_are_certified_exactly_once(self):
        class Volatile:
            calls = 0

            def plan(self, request):
                self.calls += 1
                return "min" if self.calls <= 16 else "max"

        model = Volatile()
        case = unfamiliar()
        result = local_trial(case.job, model, case.expected)
        self.assertEqual(model.calls, 1)
        self.assertFalse(result["certificate"]["minimum"])
        for key, answer in result["reports"].items():
            self.assertEqual(
                result["certificate"]["trials"][key], answer == case.expected.serialize()
            )

    def test_answer_opened_after_last_planning_call(self):
        events = []
        original = cli._read

        def read(path):
            events.append("read")
            return original(path)

        def choose(self, text):
            events.append("plan")
            return "max"

        with (
            patch.object(cli, "_read", read),
            patch.object(Compact, "plan", choose),
            redirect_stdout(io.StringIO()),
        ):
            code = cli.main(["trial", "examples/report.json", "--expected", "examples/answer.json"])
        self.assertEqual(code, 0)
        self.assertEqual(events, ["read", "plan", "read"])

    def test_overlength_buffer(self):
        binding = request(unfamiliar().job)["binding"]
        raw = json.dumps({"binding": binding, "choices": ["D"]}) + " " * 4100 + "{}"
        with (
            patch("sys.stdin", io.StringIO(raw)),
            redirect_stderr(io.StringIO()),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(
                cli.main(["trial", "examples/report.json", "--executor", "handoff"]), 2
            )

    def test_invalid_event_order_and_usage(self):
        thread = {"type": "thread.started"}
        start = {"type": "turn.started"}
        item = {"type": "item.completed", "item": {"type": "agent_message", "text": "D"}}
        end = {"type": "turn.completed", "usage": {"input_tokens": 18, "output_tokens": 1}}
        good = [thread, start, item, end]
        invalid = [good + [start], good + [end], [thread, start, end, item], [thread, item, end]]
        for value in (-1, True, 1.5, "1", None):
            invalid.append(
                good[:-1] + [dict(end, usage={"input_tokens": value, "output_tokens": 1})]
            )
        for events in invalid:
            with self.assertRaises(ValueError):
                Codex.parse(b"\n".join(json.dumps(e).encode() for e in events))

    def test_impossible_dates_and_negative_zero(self):
        job = Job(
            "Compute the mean.",
            "wind",
            "2020-02-29",
            "2020-03-01",
            ("date,wind\n2020-02-29,-0.01\n2020-02-30,99\n2020-03-01,0.00\n",),
        )
        actual = execute(job, 0, Compact())
        self.assertEqual(len(actual.entries), 2)
        self.assertEqual(actual.value, "0.00")
