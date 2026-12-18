#!/usr/bin/env python3
"""Run all 3 separated Policy Guardrail challenge suites and export JSON metrics."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TESTS_DIR = str((Path(__file__).resolve().parents[1] / "tests").resolve())
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from scenarios.policy_challenge_pack import evaluate_policy_challenge_pack
from scenarios.policy_challenge_v2_suite import evaluate_all_three_suites


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute SYNTHETIC policy guardrail challenge suites.")
    parser.add_argument("--json-out", default=None)
    parser.add_argument(
        "--all-suites", action="store_true", help="Output separated v1 frozen 56 + v2 dev + v2 candidate suites."
    )
    args = parser.parse_args()

    payload = evaluate_all_three_suites() if args.all_suites else evaluate_policy_challenge_pack()
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
