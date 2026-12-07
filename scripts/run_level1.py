#!/usr/bin/env python3
"""Single-command Level 1 end-to-end integration runner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from feedback_engine.config import load_configs
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.ingestion import (
    persist_raw_artifacts,
    read_tabular_file,
    validate_raw_records,
    validate_round2_dataset,
    validate_store_master,
)
from feedback_engine.logging_utils import get_logger
from feedback_engine.models import Level1ClassifierBundle, ModelNotTrainedError, train_level1_baseline
from feedback_engine.normalisation import normalize_batch

logger = get_logger("run_level1")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Level 1 Feedback Engine pipeline.")
    parser.add_argument(
        "--mode",
        choices=["dev-fixture", "dataset"],
        default="dev-fixture",
        help="dev-fixture runs on SYNTHETIC_DEV_ONLY fixtures; dataset loads external files.",
    )
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--feedback-file", default=None)
    parser.add_argument("--store-master", default=None)
    parser.add_argument("--model-artifact", default="data/processed/level1_baseline.joblib")
    parser.add_argument("--output-dir", default="outputs")
    args = parser.parse_args()

    cfg = load_configs(args.config_dir)

    if args.mode == "dev-fixture":
        logger.warning(
            "Running in SYNTHETIC_DEV_ONLY dev-fixture mode. "
            "Organiser Round 2 data is unreleased; results demonstrate integration only and "
            "do NOT represent real RT-05 model accuracy."
        )
        stores, raw_records, labels = build_synthetic_dev_fixture(seed=int(cfg.eval.get("random_seed", 42)))
        persist_raw_artifacts(
            raw_records,
            stores,
            parquet_dir=cfg.eval["paths"]["interim_dir"],
            duckdb_path=Path(cfg.eval["paths"]["processed_dir"]) / "feedback_dev.duckdb",
        )
        norm_records = normalize_batch(raw_records)
        dedup_res = deduplicate_exact(raw_records, norm_records)
        splits = build_leakage_free_splits(
            raw_records,
            dedup_res,
            stores,
            chrono_train_frac=float(cfg.eval["splits"]["chronological_train_fraction"]),
            chrono_val_frac=float(cfg.eval["splits"]["chronological_val_fraction"]),
            leave_store_out_frac=float(cfg.eval["splits"]["leave_store_out_fraction"]),
            seed=int(cfg.eval.get("random_seed", 42)),
        )

        # Train strictly on non-held-out training IDs (zero held-out label leakage)
        train_id_set = set(splits.chrono_train_ids)
        lbl_by_id = {x["record_id"]: x for x in labels}
        norm_by_id = {n.record_id: n for n in norm_records}
        train_raw = [r for r in raw_records if r.record_id in train_id_set]
        train_norm = [norm_by_id[r.record_id] for r in train_raw]

        bundle = train_level1_baseline(
            norm_records=train_norm,
            raw_records=train_raw,
            issue_labels=[lbl_by_id[r.record_id]["issue_type"] for r in train_raw],
            severity_labels=[lbl_by_id[r.record_id]["severity"] for r in train_raw],
            actionable_labels=[lbl_by_id[r.record_id]["actionable"] for r in train_raw],
            taxonomy_cfg=cfg.taxonomy,
            model_cfg=cfg.model,
            heldout_store_ids=splits.heldout_store_ids,
            save_path=args.model_artifact,
        )
        heldout_stores = splits.heldout_store_ids
    else:
        if not args.feedback_file or not args.store_master:
            raise SystemExit(
                "Error: --mode dataset requires both --feedback-file and --store-master paths."
            )
        has_aliases = bool(cfg.eval.get("schema_mapping") or cfg.eval.get("channel_aliases"))
        if has_aliases:
            val_res = validate_round2_dataset(
                feedback_path=args.feedback_file,
                store_master_path=args.store_master,
                cfg=cfg,
                allow_synthetic=True,
            )
            if val_res.report["readiness_status"] != "READY_FOR_PIPELINE":
                raise SystemExit(
                    f"Dataset validation failed: {json.dumps(val_res.report['schema_validation'], indent=2)}"
                )
            raw_records = val_res.valid_records
            stores = val_res.valid_stores
        else:
            raw_rows = read_tabular_file(args.feedback_file)
            store_rows = read_tabular_file(args.store_master)
            raw_records = validate_raw_records(raw_rows)
            stores = validate_store_master(store_rows)
        persist_raw_artifacts(
            raw_records,
            stores,
            parquet_dir=cfg.eval["paths"]["interim_dir"],
            duckdb_path=Path(cfg.eval["paths"]["processed_dir"]) / "feedback_engine.duckdb",
        )
        if not Path(args.model_artifact).exists():
            raise ModelNotTrainedError(
                f"Model artifact not found at {args.model_artifact}. "
                "Train the RT-05 Level 1 baseline on organiser Round 2 labels before scoring."
            )
        bundle = Level1ClassifierBundle.load(args.model_artifact)
        heldout_stores = set()

    result = run_level1_pipeline(
        raw_records=raw_records,
        stores=stores,
        cfg=cfg,
        model_bundle=bundle,
        heldout_store_ids=heldout_stores,
        output_dir=args.output_dir,
    )

    serializable = {
        "mode": args.mode,
        "provenance_note": "SYNTHETIC_DEV_ONLY" if args.mode == "dev-fixture" else "DATASET_RUN",
        "n_raw_records": result["n_raw_records"],
        "n_normalized": result["n_normalized"],
        "n_dedup_eligible": result["n_dedup_eligible"],
        "n_policy_alerts": result["n_policy_alerts"],
        "n_anomaly_hypotheses": result["n_anomaly_hypotheses"],
        "n_escalations": result["n_escalations"],
        "statistical_status": result["statistical_status"],
        "statistical_warnings": result["statistical_warnings"],
        "baseline_validation": result["baseline_validation"],
        "inference_telemetry": result["inference_telemetry"],
        "total_runtime_seconds": result["total_runtime_seconds"],
        "brief_paths": result["brief_paths"],
    }
    summary_path = Path(args.output_dir) / "level1_summary.json"
    summary_path.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    print(json.dumps(serializable, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
