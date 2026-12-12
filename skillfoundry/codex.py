"""Codex CLI adapter for an operator-provisioned local Responses endpoint.

A prompt can only choose the report statistic. No ambient auth, tools, or CSV
pages are passed to Codex. A changed provider cannot be selected by a task.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .router import SYSTEM
from .wire import loads


class Codex:
    """Use a separate temporary home and read-only working directory per call."""

    def __init__(
        self,
        model: str,
        *,
        port: int = 11434,
        binary: str = "codex",
        scratch: Path | str = ".skillfoundry/codex",
        timeout: float = 90,
    ):
        if not re.fullmatch(r"[a-zA-Z0-9][\w./:-]{0,95}", model) or ".." in model:
            raise ValueError("invalid operator model name")
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("expected an unprivileged local port")
        exe = shutil.which(binary)
        if not exe:
            raise ValueError("Codex CLI is not installed")
        self.binary = str(Path(exe).resolve(strict=True))
        self.model, self.port, self.timeout = model, port, timeout
        self.scratch = Path(scratch).resolve()

    def command(self):
        args = [
            self.binary,
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--json",
            "--color",
            "never",
            "--model",
            self.model,
        ]
        for flag in (
            "shell_tool",
            "unified_exec",
            "multi_agent",
            "apps",
            "plugins",
            "memories",
            "in_app_browser",
            "shell_snapshot",
        ):
            args.extend(["--disable", flag])
        for setting in (
            'approval_policy="never"',
            'web_search="disabled"',
            "project_doc_max_bytes=0",
            'model_provider="report_local"',
            'model_providers.report_local.name="Report local"',
            f'model_providers.report_local.base_url="http://127.0.0.1:{self.port}/v1"',
            'model_providers.report_local.wire_api="responses"',
            "model_providers.report_local.request_max_retries=0",
            "model_providers.report_local.stream_max_retries=0",
            "model_providers.report_local.requires_openai_auth=false",
        ):
            args.extend(["-c", setting])
        return [*args, "-"]

    @staticmethod
    def parse(events: bytes) -> dict:
        if len(events) > 1_048_576:
            raise ValueError("unexpected Codex event volume")
        state = "initial"
        answer = None
        usage = None
        for line in events.splitlines():
            event = loads(line)
            if not isinstance(event, dict) or state == "finished":
                raise ValueError("unexpected data outside the turn")
            kind = event.get("type")
            if kind in ("error", "turn.failed"):
                raise RuntimeError("Codex turn failed")
            if kind == "thread.started" and state == "initial":
                state = "ready"
                continue
            if kind == "turn.started" and state == "ready":
                state = "running"
                continue
            if kind == "turn.completed" and state == "running" and answer is not None:
                usage = event.get("usage")
                state = "finished"
                continue
            if kind not in ("item.started", "item.updated", "item.completed"):
                raise ValueError("unexpected Codex turn order")
            item = event.get("item")
            if not isinstance(item, dict) or "type" not in item:
                raise ValueError("invalid Codex item")
            if (
                kind == "item.completed"
                and item.get("type") == "error"
                and state in ("ready", "running")
                and re.fullmatch(
                    r"Model metadata for .+ not found\. Defaulting to fallback metadata[^\n]*",
                    item.get("message", ""),
                )
            ):
                continue
            if state != "running" or item.get("type") not in ("agent_message", "reasoning"):
                raise ValueError("unexpected Codex event or tool")
            if kind == "item.completed" and item["type"] == "agent_message":
                if answer is not None or type(item.get("text")) is not str:
                    raise ValueError("unexpected message")
                answer = item["text"].strip()
        if state != "finished" or not re.fullmatch("[A-F]", answer or ""):
            raise ValueError("expected one completed statistic choice")
        fields = ("input_tokens", "output_tokens")
        if not isinstance(usage, dict) or any(
            type(usage.get(k)) is not int or usage[k] < 0 for k in fields
        ):
            raise ValueError("invalid Codex usage")
        return {"text": answer, **{k: usage[k] for k in fields}}

    def chat(self, system: str, user: str, max_tokens: int = 4) -> dict:
        if (
            system != SYSTEM
            or not isinstance(user, str)
            or not 0 < len(user) <= 512
            or max_tokens != 4
        ):
            raise ValueError("only statistic-planning requests are supported")
        self.scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.scratch, ignore_cleanup_errors=True) as root:
            run = Path(root) / "input"
            home = Path(root) / "home"
            run.mkdir(mode=0o700)
            home.mkdir(mode=0o700)
            temp = Path(root) / "tmp"
            temp.mkdir(mode=0o700)
            env = {
                "PATH": os.defpath,
                "HOME": str(home),
                "CODEX_HOME": str(home),
                "TMPDIR": str(temp),
                "NO_COLOR": "1",
                "LC_ALL": "C",
            }
            try:
                result = subprocess.run(
                    self.command(),
                    cwd=run,
                    env=env,
                    timeout=self.timeout,
                    input=(system + "\nRequest as JSON: " + json.dumps(user)).encode(),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise RuntimeError("Codex timed out waiting for a local response") from None
        if result.returncode:
            raise RuntimeError(
                "Codex failed. Check CLI compatibility and the local Responses endpoint."
            )
        return self.parse(result.stdout)
