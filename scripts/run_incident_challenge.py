#!/usr/bin/env python3
"""Run Workstream 2 synthetic incident challenge scenarios (A–H) & multi-seed benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

TESTS_DIR = str((Path(__file__).resolve().parents[1] / "tests").resolve())
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from scenarios.challenge_suite import (
    evaluate_all_scenarios,
    run_stochastic_statistical_benchmark,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute SYNTHETIC_DEV_ONLY incident challenge suite.")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--n-stores", type=int, default=8)
    parser.add_argument("--n-categories", type=int, default=5)
    parser.add_argument("--n-mc", type=int, default=400)
    parser.add_argument("--base-seed", type=int, default=42)
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp_dir:
        scenario_results = evaluate_all_scenarios(tmp_dir=Path(tmp_dir))

    stochastic_results = run_stochastic_statistical_benchmark(
        n_seeds=args.seeds,
        n_stores=args.n_stores,
        n_categories=args.n_categories,
        n_mc=args.n_mc,
        seed=args.base_seed,
    )

    payload = {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "disclaimer": (
            "Controlled synthetic validation of statistical surveillance and policy context handling. "
            "Distinct from ML classifier accuracy and NOT evidence of unseen Round 2 organiser metrics."
        ),
        "scenarios_a_to_h": scenario_results,
        "stochastic_statistical_evaluation": stochastic_results,
    }
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if scenario_results["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
