#!/usr/bin/env python3
"""Run Workstream 3 Policy Guardrail Challenge Pack and output JSON metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

TESTS_DIR = str((Path(__file__).resolve().parents[1] / "tests").resolve())
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from scenarios.policy_challenge_pack import evaluate_policy_challenge_pack


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute SYNTHETIC_DEV_ONLY policy challenge pack.")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    payload = evaluate_policy_challenge_pack()
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
