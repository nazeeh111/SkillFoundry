"""Check advertised replay modes without launching inference in the unit suite."""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest.mock import patch

from . import reproduce


class ReproductionCommands(unittest.TestCase):
    def test_all_models_are_reachable_and_refuse_public_output_dirs(self):
        models = ("compact", "qwen", "qwen-first", "qwen-words")
        for name in models:
            out = reproduce.ROOT / "evidence" / name
            stderr = io.StringIO()
            with (
                self.subTest(name=name),
                patch("sys.argv", ["reproduce", name, "--out", str(out)]),
                contextlib.redirect_stderr(stderr),
                self.assertRaises(SystemExit) as exc,
            ):
                reproduce.main()
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("use a separate output directory", stderr.getvalue())
