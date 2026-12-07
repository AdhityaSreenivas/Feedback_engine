#!/usr/bin/env python3
"""Non-destructive Round 2 organiser release intake & cutover preflight orchestrator.

Inspects intake manifest, organiser file presence, taxonomy & routing alignment,
schema mapping & aliases, store exposure provenance, annotation readiness,
leakage-free split integrity, and official evaluator harness readiness.

Never fabricates missing inputs, never overwrites source data or hidden test sets,
and returns an explicit incomplete status whenever required artifacts are absent.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Optional

import yaml

from feedback_engine.annotation import load_annotation_batch_with_report
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import (
    audit_split_integrity,
    build_leakage_free_splits,
    compute_files_sha256,
    inspect_official_evaluator_status,
)
from feedback_engine.evaluation.model_comparison import inspect_annotation_readiness
from feedback_engine.ingestion import validate_round2_dataset
from feedback_engine.models import Level1ClassifierBundle
from feedback_engine.normalisation import normalize_batch
from feedback_engine.routing.dispatcher import validate_routing_configuration

ALLOWED_INTAKE_STATUSES = ("Missing", "Received", "Validated", "Integrated", "Evaluated")


def _load_intake_manifest(manifest_path: str | Path) -> dict[str, Any]:
    p = Path(manifest_path)
    if not p.exists():
        raise FileNotFoundError(f"Intake manifest not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Intake manifest must be a YAML mapping: {p}")
    return raw


def _is_placeholder_path(raw_path: Any) -> bool:
    if raw_path is None:
        return True
    txt = str(raw_path).strip()
    return not txt or "TO_BE_SUPPLIED" in txt


def run_preflight(
    *,
    manifest_path: str | Path = "data/round2/ROUND2_INTAKE_TEMPLATE.yaml",
    config_dir: str | Path = "configs",
    feedback_file: Optional[str | Path] = None,
    store_master: Optional[str | Path] = None,
    annotations_file: Optional[str | Path] = None,
    evaluate_py: Optional[str | Path] = None,
    model_artifact: Optional[str | Path] = None,
    allow_synthetic: bool = False,
) -> tuple[dict[str, Any], int]:
    """Execute full non-destructive Round 2 preflight checks without altering inputs."""
    cfg: EngineConfig = load_configs(config_dir)
    manifest = _load_intake_manifest(manifest_path)

    artifacts = dict(manifest.get("artifacts") or {})
    manifest_errors: list[str] = []
    artifact_statuses: dict[str, str] = {}
    for name, entry in artifacts.items():
        if not isinstance(entry, dict):
            manifest_errors.append(f"Artifact entry {name!r} must be a mapping.")
            continue
        st = str(entry.get("status", "Missing"))
        if st not in ALLOWED_INTAKE_STATUSES:
            manifest_errors.append(f"Artifact {name!r} has invalid status {st!r}; allowed: {ALLOWED_INTAKE_STATUSES}.")
        artifact_statuses[name] = st

    # Resolve explicit paths (CLI overrides take precedence over non-placeholder manifest entries)
    def _resolve_candidate(cli_val: Optional[str | Path], key: str) -> Optional[Path]:
        if cli_val is not None:
            return Path(cli_val)
        entry = artifacts.get(key, {})
        raw_p = entry.get("path")
        if _is_placeholder_path(raw_p) or entry.get("status") == "Missing":
            return None
        return Path(str(raw_p))

    fb_path = _resolve_candidate(feedback_file, "feedback_dataset")
    st_path = _resolve_candidate(store_master, "store_master")
    ann_path = _resolve_candidate(annotations_file, "human_reviewed_annotations")

    # 1. Taxonomy & Routing consistency
    issue_items = list(cfg.taxonomy.get("issue_types") or [])
    issue_ids = [str(item.get("id", "")).strip() for item in issue_items if str(item.get("id", "")).strip()]
    duplicate_issue_ids = sorted({cid for cid in issue_ids if issue_ids.count(cid) > 1})
    routing_errors = validate_routing_configuration(cfg.department_routing, cfg.safety_lexicons, cfg.taxonomy)
    if duplicate_issue_ids:
        routing_errors.append(f"Duplicate taxonomy category IDs: {duplicate_issue_ids}")
    stale_routing_keys = sorted(
        set((cfg.department_routing.get("issue_to_owner") or {}).keys()) - set(issue_ids)
    )

    # Optional model-to-taxonomy compatibility check
    model_compatibility: dict[str, Any] = {"checked": False, "compatible": None, "errors": []}
    if model_artifact is not None:
        m_path = Path(model_artifact)
        if not m_path.exists():
            model_compatibility = {
                "checked": True,
                "compatible": False,
                "model_path": str(m_path),
                "errors": [f"Model artifact not found: {m_path}"],
            }
        else:
            bundle = Level1ClassifierBundle.load(m_path)
            model_classes = {str(c) for c in getattr(getattr(bundle, "issue_head", None), "classes_", [])}
            extra_in_model = sorted(model_classes - set(issue_ids))
            missing_in_model = sorted(set(issue_ids) - model_classes)
            m_errs: list[str] = []
            if extra_in_model:
                m_errs.append(f"Model predicts categories absent from active taxonomy: {extra_in_model}")
            if missing_in_model:
                m_errs.append(f"Active taxonomy categories absent from loaded model bundle: {missing_in_model}")
            model_compatibility = {
                "checked": True,
                "compatible": len(m_errs) == 0,
                "model_path": str(m_path),
                "model_classes_count": len(model_classes),
                "taxonomy_classes_count": len(issue_ids),
                "errors": m_errs,
            }

    # 2. Check external artifact presence
    missing_required_files: list[str] = []
    if fb_path is None or not fb_path.exists():
        missing_required_files.append("feedback_dataset")
    if st_path is None or not st_path.exists():
        missing_required_files.append("store_master")

    eval_cfg_effective = dict(cfg.eval)
    if evaluate_py is not None:
        eval_cfg_effective["official_evaluator"] = {
            **dict(cfg.eval.get("official_evaluator") or {}),
            "evaluate_py_path": str(evaluate_py),
        }
    elif "official_evaluation_script" in artifacts and not _is_placeholder_path(artifacts["official_evaluation_script"].get("path")):
        if not (cfg.eval.get("official_evaluator") or {}).get("evaluate_py_path"):
            eval_cfg_effective["official_evaluator"] = {
                **dict(cfg.eval.get("official_evaluator") or {}),
                "evaluate_py_path": str(artifacts["official_evaluation_script"]["path"]),
            }

    evaluator_status = inspect_official_evaluator_status(eval_cfg_effective)

    if missing_required_files:
        ann_readiness = inspect_annotation_readiness(cfg, ann_path)
        report = {
            "preflight_status": "INCOMPLETE_AWAITING_ORGANISER_ARTIFACTS",
            "manifest_path": str(manifest_path),
            "manifest_errors": manifest_errors,
            "missing_required_artifacts": missing_required_files,
            "artifact_statuses": artifact_statuses,
            "taxonomy_and_routing": {
                "taxonomy_version": cfg.taxonomy.get("taxonomy_version"),
                "schema_status": cfg.taxonomy.get("schema_status"),
                "category_count": len(issue_ids),
                "valid_routing": len(routing_errors) == 0,
                "stale_routing_keys": stale_routing_keys,
                "errors": routing_errors,
            },
            "model_compatibility": model_compatibility,
            "exposure_config": {
                "configured_field": cfg.exposure.get("exposure_field"),
                "is_proxy": bool(cfg.exposure.get("is_proxy", True)),
                "units": cfg.exposure.get("exposure_units"),
            },
            "annotation_readiness": ann_readiness,
            "official_evaluator": evaluator_status,
            "next_actions": [
                "Supply non-placeholder `--feedback-file` and `--store-master` (or update intake manifest paths and status to Received).",
                "Do not synthesize substitute data when organiser artifacts are absent.",
            ],
        }
        return report, 2

    # Compute source checksums before checks to guarantee read-only immutability
    protected = [p for p in (fb_path, st_path, ann_path) if p is not None and p.exists()]
    pre_hashes = compute_files_sha256(protected)

    # 3. Validate dataset, schema mapping, exposure, provenance & extra columns
    val_res = validate_round2_dataset(
        feedback_path=fb_path,
        store_master_path=st_path,
        cfg=cfg,
        allow_synthetic=allow_synthetic,
    )

    # 4. Validate leakage-free splits if dataset passed core validation
    split_audit: Optional[dict[str, Any]] = None
    split_ok = False
    if val_res.valid_records and val_res.valid_stores:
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
        split_audit = audit_split_integrity(
            splits,
            val_res.valid_records,
            dedups,
            calibration_fraction=float(
                cfg.model.get("level1_baseline", {}).get("calibration", {}).get("calibration_fraction", 0.20)
            ),
        )
        split_ok = bool(
            split_audit["group_overlap"]["zero_group_leakage"]
            and split_audit["store_overlap"]["zero_store_leakage"]
            and split_audit["calibration_separation"]["disjoint_from_base_train"]
            and split_audit["calibration_separation"]["disjoint_from_val_and_test"]
        )

    # 5. Annotation readiness / audit
    valid_sevs = set(cfg.taxonomy.get("severity_levels", ["LOW", "MEDIUM", "HIGH"]))
    ann_audit: dict[str, Any]
    ann_ok = True
    if ann_path is not None and ann_path.exists():
        try:
            _, iaa, ann_rep = load_annotation_batch_with_report(
                ann_path,
                valid_issues=set(issue_ids),
                valid_severities=valid_sevs,
            )
            ann_audit = {"status": "VALIDATED", "path": str(ann_path), "iaa": iaa, "report": ann_rep}
            if ann_rep.get("unresolved_disagreement_count", 0) > 0:
                ann_audit["status"] = "NEEDS_ADJUDICATION"
        except Exception as exc:
            ann_ok = False
            ann_audit = {"status": "FAILED_ANNOTATION_VALIDATION", "path": str(ann_path), "error": str(exc)}
    else:
        ann_audit = inspect_annotation_readiness(cfg, ann_path)

    post_hashes = compute_files_sha256(protected)
    inputs_preserved_read_only = (pre_hashes == post_hashes)

    validation_ok = (
        len(manifest_errors) == 0
        and len(routing_errors) == 0
        and (model_compatibility["compatible"] is not False)
        and val_res.report["readiness_status"] == "READY_FOR_PIPELINE"
        and split_ok
        and ann_ok
        and inputs_preserved_read_only
    )

    if validation_ok:
        overall_status = (
            "READY_FOR_FULL_EVALUATION"
            if (ann_audit.get("status") == "VALIDATED" and evaluator_status["exists"])
            else "READY_FOR_INGESTION_AND_BASELINE_SCORING"
        )
    else:
        overall_status = "FAILED_VALIDATION"

    report = {
        "preflight_status": overall_status,
        "manifest_path": str(manifest_path),
        "manifest_errors": manifest_errors,
        "artifact_statuses": artifact_statuses,
        "inputs_preserved_read_only": inputs_preserved_read_only,
        "protected_inputs_sha256": pre_hashes,
        "taxonomy_and_routing": {
            "taxonomy_version": cfg.taxonomy.get("taxonomy_version"),
            "schema_status": cfg.taxonomy.get("schema_status"),
            "category_count": len(issue_ids),
            "valid_routing": len(routing_errors) == 0,
            "stale_routing_keys": stale_routing_keys,
            "errors": routing_errors,
        },
        "model_compatibility": model_compatibility,
        "dataset_validation": val_res.report,
        "split_audit": split_audit,
        "annotation_audit": ann_audit,
        "official_evaluator": evaluator_status,
    }
    return report, (0 if validation_ok else 2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Execute non-destructive Round 2 organiser intake and cutover preflight."
    )
    parser.add_argument("--manifest", default="data/round2/ROUND2_INTAKE_TEMPLATE.yaml")
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--feedback-file", default=None)
    parser.add_argument("--store-master", default=None)
    parser.add_argument("--annotations-file", default=None)
    parser.add_argument("--evaluate-py", default=None)
    parser.add_argument("--model-artifact", default=None)
    parser.add_argument("--allow-synthetic", action="store_true")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    report, exit_code = run_preflight(
        manifest_path=args.manifest,
        config_dir=args.config_dir,
        feedback_file=args.feedback_file,
        store_master=args.store_master,
        annotations_file=args.annotations_file,
        evaluate_py=args.evaluate_py,
        model_artifact=args.model_artifact,
        allow_synthetic=args.allow_synthetic,
    )
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
