"""Exercise the release contract from a source tree or an installed console command."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def expected(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def require(value, message):
    if not value:
        raise ValueError(message)


def check(installed=None):
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="verify-cli-", dir=work))
    executable = (
        [str(installed.resolve(strict=True))]
        if installed
        else [sys.executable, "-B", "-m", "skillfoundry"]
    )
    cwd = base if installed else ROOT
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    print("Fresh state", base, flush=True)

    def invoke(*args, directory="compact", stdin=None, error=None, words=False):
        prefix = [*executable, "--state", str(base / directory)]
        if words:
            prefix.extend(["--word-table", str(ROOT / "evidence/qwen-words/responses.json")])
        command = prefix + list(map(str, args))
        reply = subprocess.run(
            command, cwd=cwd, env=env, input=stdin, capture_output=True, check=False
        )
        if error:
            require(
                reply.returncode == 2 and error in reply.stderr.decode(),
                "failed to reject a disabled policy",
            )
            return None
        require(not reply.returncode, reply.stderr.decode()[:2000])
        return json.loads(reply.stdout)

    paused = invoke("train", "--limit", 5)
    require(paused["completed"] == 5 and not paused["frozen"], "premature calibration")
    require(invoke("status") == paused, "progress did not survive resume")
    report = invoke("replay")
    require(report == expected("evidence/compact/replay.json"), "replay drift")
    fix, later = report["repair"], report["unfamiliar"]
    require(report["pass"] and not report["failure"]["report"]["entries"], "missing failure")
    require(fix["joint_only"] == fix["minimum"] == ["glossary+merge"], "wrong repair")
    require(len(fix["trials"]) == 16 and sum(fix["trials"].values()) == 1, "unproved minimum")
    require(
        fix["report"]["value"] == "25.50" and later["after"]["value"] == "20.50", "wrong report"
    )
    print("Verified original failure, 16 configurations, 25.50 repair, 20.50 transfer", flush=True)
    invoke("verify", "--export", ROOT / "evidence/compact/packages.json")
    diagnosis = invoke("run", ROOT / "examples/report.json", "--explain")
    require(diagnosis["after"] == expected("examples/answer.json"), "example report")
    why = diagnosis.pop("explanation")
    require(diagnosis == invoke("run", ROOT / "examples/report.json"), "explanation drift")
    require(
        why["initial"]["change"] == "dialect+glossary"
        and [step["preferred_after"]["change"] for step in why["steps"]]
        == ["glossary", "glossary+merge"],
        "diagnostic updates",
    )
    require(set(invoke("rollback", "glossary")["disabled"]) == {"glossary", "selector"}, "rollback")
    invoke("train")
    invoke("run", ROOT / "examples/report.json", error="no active selector")
    print("Verified manifests and persistent dependent rollback", flush=True)
    handoff = invoke(
        "trial",
        ROOT / "evidence/codex/job.json",
        "--executor",
        "handoff",
        "--expected",
        ROOT / "evidence/codex/key.json",
        stdin=(ROOT / "evidence/codex/reply.json").read_bytes(),
    )
    require(handoff == expected("evidence/codex/result.json"), "handoff changed")
    require(
        invoke("upgrade") == expected("evidence/compact/upgrade.json"), "compact upgrade changed"
    )
    invoke("train", directory="words", words=True)
    invoke(
        "verify",
        "--export",
        ROOT / "evidence/qwen-words/packages.json",
        directory="words",
        words=True,
    )
    require(
        invoke("upgrade", directory="words", words=True)
        == expected("evidence/qwen-words/upgrade.json"),
        "Qwen upgrade changed",
    )
    print("Verified Codex reply, Qwen packages and both 3,296-workflow upgrade grids", flush=True)
    old, new = (ROOT / "evidence/tags" / f"{name}.json" for name in ("old", "new"))
    policy = invoke("panel", "activate", old, directory="tags")
    require(policy == expected("evidence/tags/policy.json"), "tag policy drift")
    require(
        invoke("panel", "verify", directory="tags", stdin=old.read_bytes())["active"], "activation"
    )
    uid = "98aa187a42f78eda8be869f771cb8a0bdd988ea71ebd09c9eea722a19d2f31c4"
    result = invoke(
        "panel",
        "next",
        old,
        uid,
        "--answer",
        "tagged=1",
        "--answer",
        "ordering=1",
        directory="tags",
    )
    require(result["changes"] == ["strip-prefix", "numeric-order"], "missing joint action")
    require(
        invoke("panel", "upgrade", old, new) == expected("evidence/tags/upgrade.json"),
        "tag retirement",
    )
    invoke("panel", "rollback", old, directory="tags")
    invoke("panel", "next", old, uid, directory="tags", error="policy revoked")
    print("Verified two-edit decision, retirement and revocation", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--installed", type=Path, help="path to a wheel-installed skillfoundry executable"
    )
    check(parser.parse_args().installed)
