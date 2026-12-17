#!/usr/bin/env python3
"""Reproducible TF-IDF (Level 1 Default) vs Frozen MuRIL (Level 2 Candidate) evaluation CLI.

Strict ground-truth guardrails:
- By default (`--mode evaluate`), requires genuine human-reviewed RT-05 operational labels
  matching `configs/taxonomy.yaml` and `data/annotations/README_ANNOTATION_HANDBOOK.md`.
- Rejects SYNTHETIC_DEV_ONLY, sentiment-only, language-ID, or unresolved rows cleanly, and
  reports `NOT EVALUATED — NO VALID RT-05 LABELS` together with the exact schema needed.
- `--mode synthetic-software-test` validates software execution ONLY on SYNTHETIC_DEV_ONLY
  fixtures and never substitutes synthetic scores for real RT-05 model promotion decisions.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from feedback_engine.config import load_configs


def _warm_torch_before_lightgbm_if_installed() -> None:
    """On macOS arm64, initializing PyTorch before `lightgbm` prevents dual-libomp collisions."""
    try:
        import torch

        _ = torch.zeros((2, 2)) @ torch.zeros((2, 2))
    except ImportError:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare TF-IDF baseline vs frozen MuRIL candidate on leakage-free RT-05 splits."
    )
    parser.add_argument(
        "--mode",
        choices=["check-data", "evaluate", "synthetic-software-test"],
        default="evaluate",
        help=(
            "`check-data` inspects annotation readiness; `evaluate` requires valid RT-05 labels; "
            "`synthetic-software-test` runs functional verification on SYNTHETIC_DEV_ONLY fixtures."
        ),
    )
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--annotations-file", default=None)
    parser.add_argument("--store-master", default=None)
    parser.add_argument("--feedback-file", default=None)
    parser.add_argument("--skip-muril", action="store_true")
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Allow downloading HuggingFace MuRIL weights if not already cached locally.",
    )
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    if args.mode in ("evaluate", "synthetic-software-test") and not args.skip_muril:
        _warm_torch_before_lightgbm_if_installed()

    from feedback_engine.evaluation.model_comparison import (
        ANNOTATION_SCHEMA_SPEC,
        EVAL_STATUS_NO_LABELS,
        build_synthetic_software_test_dataset,
        inspect_annotation_readiness,
        load_validated_evaluation_dataset,
        run_candidate_comparison,
    )

    cfg = load_configs(args.config_dir)

    if args.mode == "check-data":
        readiness = inspect_annotation_readiness(cfg, args.annotations_file)
        payload = {
            "evaluation_status": (
                "READY_FOR_RT05_EVALUATION"
                if readiness["has_valid_rt05_labels"]
                else EVAL_STATUS_NO_LABELS
            ),
            "readiness": readiness,
        }
        print(json.dumps(payload, indent=2))
        return 0 if readiness["has_valid_rt05_labels"] else 2

    if args.mode == "synthetic-software-test":
        dataset = build_synthetic_software_test_dataset()
        report = run_candidate_comparison(
            dataset=dataset,
            cfg=cfg,
            run_muril=not args.skip_muril,
            local_files_only=not args.allow_download,
        )
    else:
        readiness = inspect_annotation_readiness(cfg, args.annotations_file)
        if not args.annotations_file or not args.store_master:
            payload = {
                "evaluation_status": EVAL_STATUS_NO_LABELS,
                "reason": (
                    "Missing genuine RT-05 labelled inputs (`--annotations-file` and `--store-master`). "
                    "TF-IDF baseline remains default."
                ),
                "readiness": readiness,
                "how_to_run_when_labels_arrive": (
                    "python scripts/evaluate_model_candidates.py --mode evaluate "
                    "--annotations-file path/to/rt05_annotations.csv "
                    "--feedback-file path/to/raw_feedback.parquet "
                    "--store-master path/to/store_master.csv"
                ),
            }
            print(json.dumps(payload, indent=2))
            return 2

        try:
            dataset = load_validated_evaluation_dataset(
                cfg=cfg,
                annotations_path=args.annotations_file,
                store_master_path=args.store_master,
                feedback_path=args.feedback_file,
                allow_synthetic_for_software_test=False,
            )
        except Exception as exc:
            payload = {
                "evaluation_status": EVAL_STATUS_NO_LABELS,
                "error": f"{type(exc).__name__}: {exc}",
                "required_annotation_schema": ANNOTATION_SCHEMA_SPEC,
            }
            print(json.dumps(payload, indent=2))
            return 2

        report = run_candidate_comparison(
            dataset=dataset,
            cfg=cfg,
            run_muril=not args.skip_muril,
            local_files_only=not args.allow_download,
        )

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
