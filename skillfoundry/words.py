"""Use the admitted Qwen word planner with a recorded calibration or a live task.

The public recording is pinned. It contains no expected answers, model files
or private prompts. Fresh user requests and replies do not enter the library.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from .core import digest
from .gguf import LocalModel
from .router import OPS
from .wire import loads

RECORDING = "8a4bd7dcf9cd940b75d8d2c6ea3af6ab02bd72b310f83514e0c862345d248f1c"
WEIGHTS = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
NAMES = ("sum", "mean", "minimum", "maximum", "range", "median")


def decode(text):
    word = text.strip().casefold()
    return OPS[NAMES.index(word)] if word in NAMES else "invalid"


class QwenWords:
    """Calibration stays offline. The optional context enables unseen requests for one job."""

    def __init__(self, table: Path | str):
        with Path(table).open("rb") as f:
            raw = f.read(100_001)
        if len(raw) > 100_000:
            raise ValueError("unexpected calibration file size")
        data = loads(raw)
        if (
            type(data) is not dict
            or set(data) != {"header", "rows", "sha256"}
            or data["sha256"] != RECORDING
            or digest([data["header"], data["rows"]]) != RECORDING
        ):
            raise ValueError("use the released word-planner calibration table")
        self._routes = {item["request"]: decode(item["text"]) for item in data["rows"]}
        self._system = data["header"]["system"]
        self.model_id = data["header"]["model"] + "/words-" + digest(self._routes)
        self._backend = None
        self._session = None

    def plan(self, request: str) -> str:
        if self._backend is None:
            if request not in self._routes:
                raise ValueError("unseen request requires a live worker and matching weights")
            return self._routes[request]
        if request not in self._session:
            if len(self._session) >= 2:
                raise ValueError("only two distinct planner questions per task")
            reply = self._backend.chat(self._system, request, max_tokens=4)
            self._session[request] = decode(reply["text"])
            self._usage["calls"] += 1
            for key in ("input_tokens", "output_tokens", "seconds"):
                self._usage[key] += reply[key]
        return self._session[request]

    @contextmanager
    def live(self, binary: Path | str, weights: Path | str):
        """Route within a single task using only this explicit local worker."""
        if self._backend is not None:
            raise RuntimeError("planner already active")
        with LocalModel(
            binary,
            weights,
            context=1024,
            threads=1,
            reuse_system=True,
            expected_sha256=WEIGHTS,
            timeout=1200,
        ) as backend:
            self._session = {}
            self._usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}
            self._backend = backend
            try:
                yield self._usage
            finally:
                self._backend = self._session = self._usage = None
