"""Tests for Iteration 8 reproducible setup, CI hygiene, and synthetic demo workflow."""

from __future__ import annotations

import importlib.util
import json
import sys
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from feedback_engine.config import load_configs
from feedback_engine.contracts import DedupStatus, Disposition, RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.dashboard.data_loader import generate_region_pdf_bytes, load_local_or_uploaded_workspace
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.ingestion import (
    persist_raw_artifacts,
    read_tabular_file,
    validate_raw_records,
    validate_round2_dataset,
)
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_guardrail

REPO_ROOT = Path(__file__).resolve().parents[1]
# FULL_CODE/ is the project root; .github/ stays at the git root one level up.
GIT_ROOT = REPO_ROOT.parent


def _load_demo_script_module():
    script_path = REPO_ROOT / "scripts" / "generate_demo_data.py"
    spec = importlib.util.spec_from_file_location("generate_demo_data_script", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["generate_demo_data_script"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_demo_dataset_is_deterministic_multichannel_multilingual_and_synthetic():
    demo = _load_demo_script_module()

    stores_a, recs_a, labels_a, manifest_a = demo.build_demonstration_dataset(seed=42)
    stores_b, recs_b, labels_b, manifest_b = demo.build_demonstration_dataset(seed=42)

    assert [(s.store_id, s.region, s.store_size) for s in stores_a] == [
        (s.store_id, s.region, s.store_size) for s in stores_b
    ]
    assert [(r.record_id, r.source_channel.value, r.store_id, r.timestamp, r.raw_text) for r in recs_a] == [
        (r.record_id, r.source_channel.value, r.store_id, r.timestamp, r.raw_text) for r in recs_b
    ]
    assert labels_a == labels_b
    assert manifest_a == manifest_b

    assert manifest_a["provenance_tag"] == "SYNTHETIC_DEMO_ONLY"
    assert all(r.provenance_tag == "SYNTHETIC_DEMO_ONLY" for r in recs_a)
    assert all(lbl["provenance_tag"] == "SYNTHETIC_DEMO_ONLY" for lbl in labels_a)

    # All 4 ingestion channels covered
    assert set(manifest_a["channel_distribution"].keys()) == {c.value for c in SourceChannel}
    assert all(v > 0 for v in manifest_a["channel_distribution"].values())

    # All 5 retail language / code-mix clusters present (en, hi_en, hi, mr / mr_en, ta)
    lang_keys = set(manifest_a["language_distribution"].keys())
    assert {"en", "hi", "hi_en", "mr", "mr_en", "ta"}.issubset(lang_keys)

    # Express vs flagship store size contrast (>15x ratio between DEMO-ST-04 and DEMO-ST-01)
    sizes = {s.store_id: s.store_size for s in stores_a}
    assert sizes["DEMO-ST-01"] / sizes["DEMO-ST-04"] > 15.0

    # Real normalisation + dedup + safety policy exercise all expected edge cases
    norms = normalize_batch(recs_a)
    assert any(n.is_truncated for n in norms)

    dedups = deduplicate_exact(recs_a, norms)
    statuses = {d.dedup_status for d in dedups}
    assert {
        DedupStatus.UNIQUE,
        DedupStatus.CONFIRMED_DUPLICATE,
        DedupStatus.CROSS_CHANNEL_COPY,
        DedupStatus.INDEPENDENT_IDENTICAL,
        DedupStatus.DUPLICATE_CANDIDATE,
    }.issubset(statuses)

    cfg = load_configs(REPO_ROOT / "configs")
    policy_by_id = {n.record_id: evaluate_policy_guardrail(n, cfg.safety_lexicons) for n in norms}
    clean_neg = next(r for r in recs_a if r.metadata.get("demo_scenario") == "policy_clean_negation_guardrail")
    assert policy_by_id[clean_neg.record_id].policy_flag is False
    assert policy_by_id[clean_neg.record_id].negation_suppressed is True

    quoted_denial = next(r for r in recs_a if r.metadata.get("demo_scenario") == "policy_allergen_quoted_denial_vol1")
    assert policy_by_id[quoted_denial.record_id].policy_flag is True
    assert policy_by_id[quoted_denial.record_id].is_quoted_or_denial is True


def test_demo_end_to_end_pipeline_dashboard_validation_and_pdf_export(tmp_path: Path):
    demo = _load_demo_script_module()
    res = demo.write_and_optionally_run_demo(
        output_dir=tmp_path,
        seed=42,
        run_pipeline=True,
        config_dir=REPO_ROOT / "configs",
    )

    manifest = json.loads(Path(res["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["provenance_tag"] == "SYNTHETIC_DEMO_ONLY"
    pipe_summary = manifest["pipeline_run"]
    assert pipe_summary["n_raw_records"] == manifest["record_count"]
    assert pipe_summary["n_policy_alerts"] >= 3
    assert set(pipe_summary["brief_paths"].keys()) == {"South", "West"}

    for region, pdf_path_str in pipe_summary["brief_paths"].items():
        pdf_path = Path(pdf_path_str)
        assert pdf_path.exists(), f"Missing brief PDF for {region}"
        assert pdf_path.read_bytes().startswith(b"%PDF")

    # Round 2 readiness check fails validation on synthetic data without allow_synthetic=True
    rejected_res = validate_round2_dataset(
        feedback_path=res["feedback_parquet"],
        store_master_path=res["store_master_csv"],
        cfg=load_configs(REPO_ROOT / "configs"),
        allow_synthetic=False,
    )
    assert rejected_res.report["readiness_status"] == "FAILED_VALIDATION"
    assert rejected_res.report["provenance"]["error"] is not None
    assert "Synthetic provenance rejected" in rejected_res.report["provenance"]["error"]

    val_res = validate_round2_dataset(
        feedback_path=res["feedback_parquet"],
        store_master_path=res["store_master_csv"],
        cfg=load_configs(REPO_ROOT / "configs"),
        allow_synthetic=True,
    )
    assert val_res.report["readiness_status"] == "READY_FOR_PIPELINE"
    assert val_res.report["schema_validation"]["rejected_feedback_rows"] == 0
    assert val_res.report["data_quality"]["text_length_distribution"]["truncated_count"] >= 1

    # Dashboard loader + team queues + planted bursts/drift + PDF generation
    ws = load_local_or_uploaded_workspace(
        config_dir=REPO_ROOT / "configs",
        model_artifact_path=tmp_path / "demo_level1_model.joblib",
        feedback_path=res["feedback_parquet"],
        store_master_path=res["store_master_csv"],
    )
    assert ws.is_synthetic_demo is True
    assert sorted({e.owning_function for e in ws.escalations}) == [
        "Digital",
        "HR",
        "Merchandising",
        "Store Ops",
        "Supply Chain",
    ]

    op_escs = {
        (e.store_id, e.issue_type): e for e in ws.escalations if e.disposition == Disposition.OPERATIONAL_ESCALATION
    }
    assert ("DEMO-ST-04", "Cold_Chain_Failure") in op_escs
    assert op_escs[("DEMO-ST-04", "Cold_Chain_Failure")].owning_function == "Supply Chain"
    assert ("DEMO-ST-06", "Billing_POS_Failure") in op_escs
    assert op_escs[("DEMO-ST-06", "Billing_POS_Failure")].owning_function == "Digital"

    for reg in ("South", "West"):
        pdf_bytes, summary = generate_region_pdf_bytes(ws, reg)
        assert pdf_bytes.startswith(b"%PDF")
        assert summary["region"] == reg
        assert summary["is_synthetic_dev"] is True
        assert "SYNTHETIC_DEMO_ONLY" in summary["synthetic_tags"]


def test_persist_raw_artifacts_handles_sparse_nullable_columns_past_row_100(tmp_path: Path):
    """Regression check for Polars schema inference when optional fields first appear after row 100."""
    stores = [StoreMasterRecord(store_id="ST-01", region="West", store_size=1000.0)]
    base_ts = datetime(2026, 11, 1, 9, 0)
    records = []
    for idx in range(150):
        late_non_null = idx >= 130
        records.append(
            RawRecord(
                record_id=f"REC-{idx:04d}",
                source_record_id=f"SRC-{idx:04d}" if late_non_null else None,
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id="ST-01",
                timestamp=base_ts + timedelta(hours=idx),
                raw_text=f"Sample feedback row {idx}",
                rating=3.0 if late_non_null else None,
                reporter_id=f"USR-{idx}" if late_non_null else None,
                message_id=f"MSG-{idx}" if late_non_null else None,
                ingestion_provenance="batch_late" if late_non_null else None,
                copy_provenance_id=f"ORIG-{idx}" if late_non_null else None,
            )
        )

    rec_pq, store_pq = persist_raw_artifacts(
        records=records,
        stores=stores,
        parquet_dir=tmp_path / "pq",
        duckdb_path=tmp_path / "duck.db",
    )
    assert rec_pq.exists()
    assert store_pq.exists()


def test_validate_raw_records_normalizes_mixed_tz_aware_and_naive_timestamps(tmp_path: Path):
    """Ensure ingestion normalizes mixed Z / offset-aware and naive timestamps to naive UTC cleanly."""
    fb_csv = tmp_path / "mixed_tz.csv"
    fb_csv.write_text(
        "record_id,source_channel,store_id,timestamp,raw_text\n"
        "R-UTC,online_review,ST-01,2026-11-01T10:00:00Z,UTC Z timestamp row\n"
        "R-IST,app_rating,ST-01,2026-11-01T15:30:00+05:30,IST offset timestamp row\n"
        "R-NAIVE,staff_whatsapp,ST-01,2026-11-02T09:00:00,Naive timestamp row\n",
        encoding="utf-8",
    )
    rows = read_tabular_file(fb_csv)
    validated = validate_raw_records(rows)
    assert len(validated) == 3
    assert all(r.timestamp.tzinfo is None for r in validated)
    # 15:30+05:30 converts cleanly to 10:00 naive UTC matching R-UTC
    assert validated[0].timestamp == validated[1].timestamp == datetime(2026, 11, 1, 10, 0)
    assert validated[2].timestamp == datetime(2026, 11, 2, 9, 0)

    rec_pq, _ = persist_raw_artifacts(
        validated,
        [StoreMasterRecord(store_id="ST-01", region="West", store_size=1000.0)],
        parquet_dir=tmp_path / "pq",
    )
    assert rec_pq.exists()


def test_setup_ci_and_packaging_hygiene():
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    core_deps = " ".join(pyproject["project"]["dependencies"]).lower()
    opt_deps = pyproject["project"]["optional-dependencies"]
    dash_deps = " ".join(opt_deps["dashboard"]).lower()
    dev_deps = " ".join(opt_deps["dev"]).lower()
    muril_deps = " ".join(opt_deps["muril"]).lower()

    assert "torch" not in core_deps and "transformers" not in core_deps
    assert "torch" not in dash_deps and "transformers" not in dash_deps
    assert "torch" not in dev_deps and "transformers" not in dev_deps
    assert "pytest-cov" in dev_deps
    assert "torch" in muril_deps and "transformers" in muril_deps

    ci_cfg = yaml.safe_load((GIT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert ci_cfg["permissions"] == {"contents": "read"}
    job_steps = "\n".join(str(s.get("run", "")) for s in ci_cfg["jobs"]["verify-core-and-dashboard"]["steps"])
    assert ".[dev,dashboard]" in job_steps
    assert "pytest" in job_steps
    assert "generate_demo_data.py" in job_steps

    makefile_text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    for target in (
        "setup:",
        "setup-core:",
        "setup-muril:",
        "test:",
        "test-cov:",
        "demo:",
        "dashboard:",
        "validate-data:",
        "clean-demo:",
    ):
        assert target in makefile_text
    clean_block = makefile_text.split("clean-demo:", 1)[1].strip().splitlines()[0].strip()
    assert clean_block == "rm -rf outputs/demo"

    for rel in (
        "pyproject.toml",
        "Makefile",
        "../.github/workflows/ci.yml",
        "scripts/setup_dev.sh",
        "scripts/generate_demo_data.py",
        "docs/DEMONSTRATION_GUIDE.md",
        "README.md",
    ):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "/Users/" not in text and "/home/" not in text, f"Found machine-specific path in {rel}"
