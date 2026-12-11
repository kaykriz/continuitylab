#!/usr/bin/env python3
"""Reproducible performance baseline harness for ContinuityLab.

Measures the operations recorded in docs/v020-audit.md §4 so v0.2.0 can
report honest deltas instead of speculative claims. Run from the repository
root with the project venv active:

    .venv/bin/python scripts/bench.py [--json out.json]

Operations measured:
  demo        continuitylab demo --force (full pipeline, mock adapter)
  gate        continuitylab gate on a regressed demo project
  explore     continuitylab explore on the demo scenario
  canonicalize canonical.canonicalize on a 5k-leaf observation
  diff-same   comparison.diff_observations on identical 5k-leaf observations
  diff-div    comparison.diff_observations on one divergent leaf

Timings are wall-clock medians of N repetitions; the harness prints a table
and optionally writes machine-readable JSON. Environment: Python 3.14,
single workstation; results are baselines, not guarantees.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _run_cli(args: list[str], cwd: Path) -> float:
    """Run a CLI command once; return wall-clock seconds (exit code ignored)."""
    started = time.perf_counter()
    subprocess.run(args, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return time.perf_counter() - started


def _median(reps: int, fn) -> float:
    return statistics.median(fn() for _ in range(reps))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=None, help="write results JSON here")
    parser.add_argument("--reps", type=int, default=5, help="repetitions per CLI operation")
    parser.add_argument("--micro-reps", type=int, default=50, help="repetitions per microbench")
    parser.add_argument("--leaves", type=int, default=5000, help="observation leaf count")
    args = parser.parse_args()

    cli_bin = str(REPO / ".venv" / "bin" / "continuitylab")
    if not Path(cli_bin).exists():
        print(f"error: {cli_bin} not found; activate the project venv", file=sys.stderr)
        return 2

    results: dict[str, float] = {}
    with tempfile.TemporaryDirectory(prefix="cl-bench-") as tmp:
        tmp_path = Path(tmp)

        # demo pipeline
        demo_dir = tmp_path / "demo"
        _run_cli([cli_bin, "demo", "--dir", str(demo_dir), "--force"], REPO)  # warm-up
        results["demo_s"] = _median(args.reps, lambda: _run_cli(
            [cli_bin, "demo", "--dir", str(demo_dir), "--force"], REPO))

        # gate on a regressed project (exit 1 expected; timing only)
        regressed = tmp_path / "regressed"
        _run_cli([cli_bin, "demo", "--dir", str(regressed), "--force"], REPO)
        results["gate_s"] = _median(args.reps, lambda: _run_cli(
            [cli_bin, "gate", "--project", str(regressed)], REPO))

        # exploration on the demo scenario (generate one if the repo checkout
        # does not ship a demo project — it is gitignored)
        scenario = REPO / "demo-project" / "scenarios" / "demo-quest.json"
        if not scenario.exists():
            explore_dir = tmp_path / "explore"
            _run_cli([cli_bin, "demo", "--dir", str(explore_dir), "--force"], REPO)
            scenario = explore_dir / "scenarios" / "demo-quest.json"
            explore_project = explore_dir
        else:
            explore_project = REPO / "demo-project"
        if scenario.exists():
            results["explore_s"] = _median(args.reps, lambda: _run_cli(
                [cli_bin, "explore", "--project", str(explore_project),
                 "--scenario", str(scenario)], REPO))
        else:
            results["explore_s"] = float("nan")

    # microbenchmarks (in-process)
    import random
    from continuitylab.core import canonical, comparison

    random.seed(7)

    def observation(n: int) -> dict:
        return {
            "state": {
                f"k{i}": {"v": random.randint(0, 10**6), "s": f"str{i % 97}", "f": i / 7.0}
                for i in range(n)
            },
            "meta": {"turn": n, "flags": [random.random() > 0.5 for _ in range(200)]},
        }

    a = observation(args.leaves)
    b = observation(args.leaves)
    b["state"]["k123"]["v"] += 1

    def timed(fn) -> float:
        started = time.perf_counter()
        fn()
        return time.perf_counter() - started

    results[f"canonicalize_ms"] = _median(args.micro_reps, lambda: timed(
        lambda: canonical.canonicalize(a))) * 1000
    results[f"diff_same_ms"] = _median(args.micro_reps, lambda: timed(
        lambda: comparison.diff_observations(a, a))) * 1000
    results[f"diff_div_ms"] = _median(args.micro_reps, lambda: timed(
        lambda: comparison.diff_observations(a, b))) * 1000

    results["_meta"] = {  # type: ignore[assignment]
        "leaves": args.leaves,
        "reps": args.reps,
        "micro_reps": args.micro_reps,
        "python": sys.version.split()[0],
    }

    width = max(len(k) for k in results)
    for key, value in results.items():
        if key == "_meta":
            continue
        print(f"{key:<{width}}  {value:.3f}")
    if args.json:
        args.json.write_text(json.dumps(results, indent=2))
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())