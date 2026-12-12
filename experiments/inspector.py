"""Produce one offline HTML file from public held-out artifacts, with no network requests."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from skillfoundry.core import ACTIONS, BITS, MENU, VERSION, canonical, digest, name

from .analyze import validate, values
from .study import EVALUATION, _stages

ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).resolve().parent / "viewer"
PLANNERS = {
    "compact": "Compact v1",
    "qwen": "Qwen · strict letter",
    "qwen-first": "Qwen · leading letter",
    "qwen-words": "Qwen · word and examples",
}
POLICIES = {
    "targeted": "Learned policy",
    "random": "Random questions",
    "native": "Native agent",
    "fresh": "Fresh search",
    "history": "History retrieval",
    "rule": "Phrase rule",
    "fixed-probes": "Default questions",
    "fixed-strategy": "Fixed strategy",
    "unprobed": "No diagnostics",
    "shuffled": "Shuffled outcomes",
    "targeted+h2": "Learned + composition",
    "skillopt": "SkillOpt",
    "gepa": "GEPA",
    "skillopt+gepa": "SkillOpt → GEPA",
    "gepa+skillopt": "GEPA → SkillOpt",
    "skillopt+h2": "SkillOpt + composition",
    "gepa+h2": "GEPA + composition",
    "skillopt+gepa+h2": "SkillOpt → GEPA + composition",
    "gepa+skillopt+h2": "GEPA → SkillOpt + composition",
}
FONTS = {
    "Geist": "2ffebe993e969069a9789d15164b7715d42491b5835516c5e3b935d5f81b05f1",
    "GeistMono": "afaacc4c5fbba89d2ebf7a02dc4070208540874592a5504d57175782fe893101",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dataset():
    groups = _stages()
    jobs = {case.uid: case for phase in EVALUATION for case in groups[phase]}
    common = {}
    planners = {}
    for slug, label in PLANNERS.items():
        folder = ROOT / "evidence" / slug
        header, rows = validate(folder)
        if set(header["arms"]) != POLICIES.keys():
            raise ValueError("unexpected experiment arms")
        observed = [r for r in rows if r["stage"] in EVALUATION]
        dated = [r for r in observed if r["stage"] != "independent"]
        summary = read(folder / "summary.json")
        spend = read(folder / "accounting.json")
        if spend["source"] != header["audit_sha256"]:
            raise ValueError("wrong accounting ledger")
        for key in POLICIES:
            if values(dated, key) != summary["scores"]["chronological"][key]:
                raise ValueError("totals differ from paper")
        records = {}
        for item in observed:
            uid = item["case"]
            job = jobs[uid]
            if digest(asdict(job.job)) != item["job_sha256"] or digest(
                asdict(job.expected)
            ) != digest(item["expected"]):
                raise ValueError("unmatched public task")
            shared = {"stage": item["stage"], "job": asdict(job.job), "key": item["expected"]}
            if common.setdefault(uid, shared) != shared:
                raise ValueError("different prompts or keys across planners")
            artifacts = list(item["artifacts"])
            outputs = [item["artifacts"][key] for key in artifacts]
            mapping = [artifacts.index(item["counterfactuals"][str(m)]) for m in MENU]
            predicted = item["predictions"]
            records[uid] = {
                "symptom": item["record"]["signal"]["symptom"],
                "signs": item["record"]["signs"],
                "passed": item["record"]["passed"],
                "predictions": {
                    k: [v["mask"], [b for b, _ in v["probes"]]] for k, v in predicted.items()
                },
                "outputs": outputs,
                "map": mapping,
            }
        if records.keys() != jobs.keys():
            raise ValueError("missing held-out job")
        planners[slug] = {
            "label": label,
            "records": records,
            "components": spend["components"],
            "seal": header["seals"]["held_out"],
            "controls": read(folder / "checks.json")["targeted"],
            "estimates": {k: v["targeted_minus_arm_dated"] for k, v in spend["arms"].items()},
        }
    return {
        "version": VERSION,
        "jobs": common,
        "order": list(jobs),
        "models": planners,
        "arms": POLICIES,
        "menu": MENU,
        "names": {str(m): name(m) for m in MENU},
        "bits": BITS,
        "actions": ACTIONS,
    }


def build(*, self_test=False):
    fonts = []
    for key, expected in FONTS.items():
        raw = (UI / "fonts" / (key + "-Variable.woff2")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("font integrity mismatch")
        b64 = base64.b64encode(raw).decode("ascii")
        fonts.append(
            "@font-face{font-family:"
            + key
            + ";font-style:normal;font-weight:100 900;font-display:swap;src:url(data:font/woff2;base64,"
            + b64
            + ") format('woff2')}"
        )
    notice = "\n\n".join((UI / "fonts" / p).read_text("utf-8") for p in ["OFL.txt", "LICENSE.txt"])
    raw = base64.b64encode(gzip.compress(canonical(dataset()).encode(), mtime=0)).decode("ascii")
    source = (UI / "viewer.js").read_text("utf-8")
    if self_test:
        marker = "    document.documentElement.dataset.ready"
        if source.count(marker) != 1:
            raise ValueError("missing load marker")
        source = source.replace(marker, (UI / "selftest.js").read_text("utf-8") + marker)
    signature = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
    page = (UI / "index.html").read_text("utf-8")
    for mark, content in (
        ("__FONTS__", "\n".join(fonts)),
        ("__CSS__", (UI / "viewer.css").read_text("utf-8")),
        ("__FONT_NOTICE__", notice.replace("&", "&amp;").replace("<", "&lt;")),
        ("__SIGNATURE__", signature),
        ("__SCRIPT__", source),
        ("__DATA__", raw),
    ):
        if page.count(mark) != 1:
            raise ValueError(f"missing or repeated marker {mark}")
        page = page.replace(mark, content)
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "work/viewer/skillfoundry.html")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run local interaction checks when the HTML is opened",
    )
    args = parser.parse_args()
    page = build(self_test=args.self_test)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(page.encode("utf-8"))
    print("Saved", args.out, len(page.encode("utf-8")), "bytes")


if __name__ == "__main__":
    main()
