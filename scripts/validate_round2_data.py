#!/usr/bin/env python3
"""Organiser Round 2 dataset readiness, annotation audit, and split-integrity validator."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from feedback_engine.annotation import (
    export_records_for_annotation,
    load_annotation_batch_with_report,
    prepare_evaluation_ready_annotations,
)
from feedback_engine.config import load_configs
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import audit_split_integrity, build_leakage_free_splits
from feedback_engine.ingestion import validate_round2_dataset
from feedback_engine.normalisation import normalize_batch


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate organiser Round 2 RT-05 data, audit annotations, and check split integrity."
    )
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--feedback-file", required=False, default=None)
    parser.add_argument("--store-master", required=False, default=None)
    parser.add_argument("--annotations-file", default=None)
    parser.add_argument(
        "--allow-synthetic",
        action="store_true",
        help="Explicitly allow isolated SYNTHETIC_DEV_ONLY / SYNTHETIC_DEMO_ONLY validation runs.",
    )
    parser.add_argument(
        "--export-annotations-out",
        default=None,
        help="Optional CSV/Parquet path to export eligible records for dual human annotation (no overwrite).",
    )
    parser.add_argument(
        "--prepare-eval-ready-out",
        default=None,
        help="Optional CSV/Parquet path to export adjudicated evaluation-ready annotations (no overwrite).",
    )
    parser.add_argument(
        "--audit-splits",
        action="store_true",
        help="Run leakage-free chronological + leave-store-out + group + calibration split audit on valid records.",
    )
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    cfg = load_configs(args.config_dir)
    valid_issues = {str(x["id"]) for x in cfg.taxonomy.get("issue_types", [])}
    valid_sevs = set(cfg.taxonomy.get("severity_levels", ["LOW", "MEDIUM", "HIGH"]))

    if not args.feedback_file or not args.store_master:
        if not args.annotations_file:
            payload = {
                "readiness_status": "AWAITING_ORGANISER_DATA",
                "reason": (
                    "No --feedback-file and --store-master provided. Supply organiser Round 2 files "
                    "(or --annotations-file) to run validation."
                ),
                "example_command": (
                    "python scripts/validate_round2_data.py "
                    "--feedback-file path/to/feedback.parquet "
                    "--store-master path/to/store_master.csv "
                    "--audit-splits"
                ),
            }
            print(json.dumps(payload, indent=2))
            return 2

    combined_report: dict[str, Any] = {}
    ok = True
    val_res = None

    if args.feedback_file and args.store_master:
        val_res = validate_round2_dataset(
            feedback_path=args.feedback_file,
            store_master_path=args.store_master,
            cfg=cfg,
            allow_synthetic=args.allow_synthetic,
        )
        combined_report["dataset_validation"] = val_res.report
        if val_res.report["readiness_status"] != "READY_FOR_PIPELINE":
            ok = False

        if args.audit_splits and val_res.valid_records and val_res.valid_stores:
            norms = normalize_batch(val_res.valid_records)
            dedups = deduplicate_exact(val_res.valid_records, norms)
            splits = build_leakage_free_splits(
                val_res.valid_records,
                dedups,
                val_res.valid_stores,
                chrono_train_frac=float(cfg.eval["splits"]["chronological_train_fraction"]),
                chrono_val_frac=float(cfg.eval["splits"]["chronological_val_fraction"]),
                leave_store_out_frac=float(cfg.eval["splits"]["leave_store_out_fraction"]),
                seed=int(cfg.eval.get("random_seed", 42)),
            )
            combined_report["split_audit"] = audit_split_integrity(
                splits,
                val_res.valid_records,
                dedups,
                calibration_fraction=float(
                    cfg.model.get("level1_baseline", {}).get("calibration", {}).get("calibration_fraction", 0.20)
                ),
            )

        if args.export_annotations_out and val_res.valid_records:
            norms = normalize_batch(val_res.valid_records)
            dedups = deduplicate_exact(val_res.valid_records, norms)
            exported_path = export_records_for_annotation(
                val_res.valid_records,
                args.export_annotations_out,
                dedup_results=dedups,
                eligible_only=True,
            )
            combined_report["annotation_export_path"] = str(exported_path)

    if args.annotations_file:
        ann_records, _, ann_report = load_annotation_batch_with_report(
            args.annotations_file,
            valid_issues=valid_issues,
            valid_severities=valid_sevs,
        )
        combined_report["annotation_audit"] = ann_report
        if args.prepare_eval_ready_out:
            raw_map = {r.record_id: r for r in val_res.valid_records} if val_res is not None else None
            eval_ready = prepare_evaluation_ready_annotations(
                annotation_path=args.annotations_file,
                output_path=args.prepare_eval_ready_out,
                valid_issues=valid_issues,
                valid_severities=valid_sevs,
                raw_records_by_id=raw_map,
                allow_synthetic=args.allow_synthetic,
            )
            combined_report["evaluation_ready_export"] = eval_ready

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(combined_report, indent=2), encoding="utf-8")

    print(json.dumps(combined_report, indent=2))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
