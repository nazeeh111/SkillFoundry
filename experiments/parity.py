"""Re-run each logged GEPA step with the native DSPy compiler, without model calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .upstream.gepa.adapter import optimize_dspy


def check(folder):
    trial = json.loads((folder / "search.json").read_text())
    totals = {}
    for label, steps in trial["optimizers"].items():
        panel = trial["panels"]["compose" if label.endswith("+h2") else "conditional"]
        for step in steps:
            if step["engine"] != "gepa.optimize":
                continue
            subset = step["panel_indices"]
            inputs = [[panel[key][i] for i in subset] for key in ("programs", "train", "valid")]
            outcome = optimize_dspy(*inputs, seed=17, budget=len(subset))
            for k, value in step.items():
                if k not in ("engine", "panel_indices", "selected") and outcome.get(k) != value:
                    raise ValueError(f"{label} differs on {k}")
            if subset[outcome["best"]] != step["selected"]:
                raise ValueError(f"{label} selected a different program")
            totals[label] = {
                "program": step["selected"],
                "lookups": step["metrics"],
                "proposals": len(step["visited"]),
            }
    if len(totals) != 6:
        raise ValueError("missing search")
    return totals


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    verified = check(args.folder)
    result = json.dumps(verified, indent=2, sort_keys=True)
    if args.out:
        args.out.write_text(result + "\n")
    print(result)
