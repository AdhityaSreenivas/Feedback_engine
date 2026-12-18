#!/usr/bin/env python3
"""Reproducible CLI for two-reviewer guardrail packet prep, merge, and human evaluation."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from feedback_engine.annotation import (
    evaluate_policy_guardrail_human_adjudication,
    export_two_reviewer_blinded_packet,
    merge_two_reviewer_submissions,
)
from feedback_engine.config import load_configs


def _load_base_cases_csv(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Base review CSV not found: {p}")
    with p.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export blinded two-reviewer guardrail packet, merge independent passes, "
            "and evaluate Policy Guardrail v2 against completed human-adjudicated labels."
        )
    )
    parser.add_argument(
        "--base-csv",
        default="data/annotations/policy_guardrail_independent_review_blinded.csv",
        help="Canonical 128-case QG1 CSV used ONLY for packet export (original_text + language_script).",
    )
    parser.add_argument(
        "--export-packet-dir",
        default=None,
        help="Write shuffled blinded Reviewer 1 & Reviewer 2 CSVs, adjudicator key, and instructions.",
    )
    parser.add_argument("--reviewer1-csv", default=None, help="Completed Reviewer 1 CSV path.")
    parser.add_argument("--reviewer2-csv", default=None, help="Completed Reviewer 2 CSV path.")
    parser.add_argument(
        "--key-csv",
        default="data/annotations/qg1_reviewer_packet/adjudicator_case_key.csv",
        help="Adjudicator key CSV mapping opaque review_item_id values back to case_id.",
    )
    parser.add_argument("--merged-adjudication-out", default=None, help="Output CSV path when merging R1 + R2.")
    parser.add_argument(
        "--adjudication-csv",
        default="data/annotations/policy_guardrail_independent_review_adjudication.csv",
        help="Completed human-adjudicated CSV to evaluate frozen Guardrail v2 against.",
    )
    parser.add_argument(
        "--config-dir", default="configs", help="Configuration directory containing routing & lexicons."
    )
    parser.add_argument("--json-out", default=None, help="Optional path to write JSON evaluation/audit payload.")
    args = parser.parse_args()

    exit_code = 0
    if args.export_packet_dir:
        cases = _load_base_cases_csv(args.base_csv)
        payload = export_two_reviewer_blinded_packet(cases=cases, output_dir=args.export_packet_dir)
    elif args.reviewer1_csv or args.reviewer2_csv:
        if not (args.reviewer1_csv and args.reviewer2_csv):
            raise SystemExit("Both --reviewer1-csv and --reviewer2-csv are required together.")
        payload = merge_two_reviewer_submissions(
            reviewer1_csv=args.reviewer1_csv,
            reviewer2_csv=args.reviewer2_csv,
            key_csv=args.key_csv,
            merged_adjudication_out=args.merged_adjudication_out,
        )
        if payload["merge_status"] != "READY_FOR_EVALUATION":
            exit_code = 2
    else:
        cfg = load_configs(args.config_dir)
        payload, exit_code = evaluate_policy_guardrail_human_adjudication(
            adjudication_csv=args.adjudication_csv,
            cfg=cfg,
        )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
