import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from skillfoundry.active import Observation, certify_policy, induce
from skillfoundry.codex import Codex
from skillfoundry.core import GUIDE
from skillfoundry.demo import unfamiliar
from skillfoundry.handoff import accept, collect, local_trial, request
from skillfoundry.report import execute
from skillfoundry.router import SYSTEM, Compact
from skillfoundry.upgrade import retirement


class PlannerTests(unittest.TestCase):
    def test_minimal_handoff(self):
        c = unfamiliar()
        spec = request(c.job)
        self.assertNotIn("2020-03-01", json.dumps(spec))
        self.assertNotIn("20.5", json.dumps(spec))
        answer = {"binding": spec["binding"], "choices": ["D"]}
        planner = accept(c.job, answer)
        result = local_trial(c.job, planner, c.expected)
        self.assertEqual(result["certificate"]["minimum"], ["glossary+merge"])
        self.assertEqual(result["scope"], "task-local")
        for bad in (
            {**answer, "grants": "write"},
            {**answer, "binding": ""},
            {**answer, "choices": ["D", "D"]},
            {**answer, "choices": ["D\\nrun"]},
        ):
            with self.assertRaises(ValueError):
                accept(c.job, bad)
        with self.assertRaises(ValueError):
            accept(replace(c.job, start="2020-03-02"), answer)
        with self.assertRaises(ValueError):
            execute(replace(c.job, request="different"), 0, planner)

    def test_closed_codex_interface(self):
        events = [
            {"type": "thread.started", "thread_id": "example"},
            {
                "type": "item.completed",
                "item": {
                    "type": "error",
                    "message": "Model metadata for qwen3:0.6b not found. Defaulting to fallback metadata.",
                },
            },
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "D"}},
            {"type": "turn.completed", "usage": {"input_tokens": 38, "output_tokens": 1}},
        ]

        def response(items):
            return b"\n".join(json.dumps(x).encode() for x in items)

        self.assertEqual(Codex.parse(response(events))["text"], "D")
        for items in (
            events[:-1],
            [*events, events[3]],
            [*events, {"type": "turn.failed"}],
            [*events, {"type": "item.started", "item": {"type": "command_execution"}}],
        ):
            with self.assertRaises((ValueError, RuntimeError)):
                Codex.parse(response(items))
        Path("work").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="work", ignore_cleanup_errors=True) as temp:
            backend = Codex("qwen3:0.6b", binary=sys.executable, scratch=temp)

            def pretend(argv, **kw):
                self.assertIn("read-only", argv)
                self.assertIn("shell_tool", argv)
                self.assertIn('approval_policy="never"', argv)
                self.assertNotIn("USELESS_CANARY", kw["env"])
                self.assertNotIn(b"TMAX", kw["input"])
                self.assertFalse(any(kw["cwd"].iterdir()))
                self.assertNotEqual(kw["env"]["CODEX_HOME"], os.environ.get("CODEX_HOME"))
                self.assertNotIn("shell", kw)
                return subprocess.CompletedProcess(argv, 0, response(events))

            with (
                patch.dict(os.environ, {"USELESS_CANARY": "never-forward"}),
                patch("skillfoundry.codex.subprocess.run", side_effect=pretend),
            ):
                p, usage = collect(unfamiliar().job, backend)
                self.assertEqual(usage, {"calls": 1, "input_tokens": 38, "output_tokens": 1})
                self.assertEqual(p.plan(unfamiliar().job.request), "max")
            with (
                patch(
                    "skillfoundry.codex.subprocess.run",
                    side_effect=subprocess.TimeoutExpired(["codex"], 1),
                ),
                self.assertRaises(RuntimeError),
            ):
                backend.chat(SYSTEM, "Test")
        with self.assertRaises(ValueError):
            Codex("--set-grants", binary=sys.executable)


class AdaptiveTests(unittest.TestCase):
    def test_joint_information_and_gate(self):
        # Neither feature has marginal value. A depth-two policy can solve parity.
        data = [
            Observation(f"train-{a}-{b}", (a, b, 0), (a == b, a != b))
            for a in (0, 1)
            for b in (0, 1)
        ]
        self.assertIsNone(induce(data, depth=1).query)
        tree = induce(data)
        self.assertIsNotNone(tree.query)
        for r in data:
            choice, queries = tree.select(r.signs.__getitem__)
            self.assertTrue(r.wins[choice])
            self.assertEqual(len(queries), 2)
        self.assertIsNone(induce(data, probe_cost=0.5).query)
        ids = [r.uid for r in data]
        win = replace(data[1], uid="different")
        control = replace(data[0], uid="preserve")
        self.assertTrue(certify_policy(tree, ids, [win], [control])["passed"])
        self.assertFalse(
            certify_policy(tree, ids, [win], [replace(control, signs=win.signs)])["passed"]
        )
        with self.assertRaises(ValueError):
            certify_policy(tree, ids, [win], [data[1]])

    def test_upgrade_requires_every_joint_check(self):
        case = unfamiliar()
        v1, v2 = Compact(), Compact(2)

        def serve(_, action, planner):
            # Each skill can substitute for the other after upgrade.
            ok = action == (GUIDE | 2) if planner is v1 else bool(action & (GUIDE | 2))
            return case.expected if ok else replace(case.expected, value=None)

        with patch("skillfoundry.upgrade.execute", side_effect=serve):
            result = retirement((case,), v1, v2)
        # Single-component workflows on v2 would regress if their only skill vanished.
        self.assertEqual(result["retire_now"], [])
        with self.assertRaises(ValueError):
            retirement((case,), v1, v1)
        with self.assertRaises(ValueError):
            retirement((), v1, v2)
