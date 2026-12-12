"""Local Qwen3 inference over a bounded, length-prefixed pipe.

Only the operator selects the trusted binary and weights. The worker never
interprets an answer as code or opens a network listener.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import time
from pathlib import Path
from threading import Timer


class LocalModel:
    """One serial greedy worker. Each call starts cold unless system-only reuse is requested."""

    def __init__(
        self,
        binary: str | Path,
        weights: str | Path,
        *,
        context: int = 4096,
        threads: int = 2,
        gpu_layers: int = 0,
        reuse_system: bool = False,
        timeout: float = 180.0,
        expected_sha256: str | None = None,
    ):
        self.binary = Path(binary).resolve(strict=True)
        self.weights = Path(weights).resolve(strict=True)
        self.context = context
        self.timeout = timeout
        self.options = [str(context), str(threads), str(gpu_layers)]
        if reuse_system:
            self.options.append("system-cache")
        self.proc = None
        with self.weights.open("rb") as handle:
            self.sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
        if expected_sha256 is not None and self.sha256 != expected_sha256:
            raise ValueError("weight digest mismatch")

    def __enter__(self):
        if self.proc is not None:
            raise RuntimeError("worker already started")
        self.proc = subprocess.Popen(
            [str(self.binary), str(self.weights), *self.options],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            cwd=self.binary.parent,
        )
        timer = Timer(self.timeout, self.proc.kill)
        timer.start()
        try:
            if self.proc.stdout.readline(80) != b"READY\n":
                raise RuntimeError("model worker did not start")
        except BaseException:
            self.close()
            raise
        finally:
            timer.cancel()
        return self

    def close(self):
        if self.proc is None:
            return
        p, self.proc = self.proc, None
        try:
            p.stdin.close()
        except BrokenPipeError:
            pass
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()

    def __exit__(self, *exc):
        self.close()

    def chat(self, system: str, user: str, max_tokens: int = 64) -> dict:
        """Use Qwen3's hard no-thinking prefix. Sampled counts include EOS."""
        if any(re.search(r"<\|[^<>\n]{1,96}\|>", msg) for msg in (system, user)):
            raise ValueError("reserved chat delimiter")
        prompt = (
            (f"<|im_start|>system\n{system}<|im_end|>\n" if system else "")
            + f"<|im_start|>user\n{user}<|im_end|>\n"
            + "<|im_start|>assistant\n<think>\n\n</think>\n\n"
        ).encode()
        if (
            len(prompt) > 1048576
            or type(max_tokens) is not int
            or not 1 <= max_tokens <= self.context
        ):
            raise ValueError("request exceeds worker bounds")
        p = self.proc
        if p is None:
            raise RuntimeError("open LocalModel in a with block")
        start = time.perf_counter()
        timer = Timer(self.timeout, p.kill)
        timer.start()
        try:
            p.stdin.write(f"{len(prompt)} {max_tokens}\n".encode() + prompt)
            p.stdin.flush()
            reply = p.stdout.readline(80)
            if reply == b"OVERFLOW\n":
                raise ValueError("context exceeded, no truncation applied")
            if not reply:
                raise RuntimeError("model worker stopped or timed out")
            n_in, n_out, length = map(int, reply.split())
            if not (
                0 < n_in <= self.context and 0 < n_out <= max_tokens and 0 <= length <= 4096 * n_out
            ):
                raise RuntimeError("invalid worker frame")
            answer = p.stdout.read(length)
            if len(answer) != length:
                raise RuntimeError("incomplete worker frame")
            return {
                "text": answer.decode("utf-8", "replace"),
                "input_tokens": n_in,
                "output_tokens": n_out,
                "seconds": time.perf_counter() - start,
            }
        finally:
            timer.cancel()
