"""Deterministic pytest coverage for Workstream 1 synthetic scale generation and benchmarking."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from feedback_engine.config import load_configs
from feedback_engine.contracts import DedupStatus, SourceChannel
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.ingestion import validate_round2_dataset
from feedback_engine.normalisation import normalize_batch

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, rel_path: str):
    mod_path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    scripts_dir = str((REPO_ROOT / "scripts").resolve())
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    spec.loader.exec_module(mod)
    return mod


def test_scale_generator_is_deterministic_multichannel_and_tagged():
    gen = _load_module("generate_scale_test_data_test", "scripts/generate_scale_test_data.py")

    b1 = gen.build_scale_dataset(n_records=260, n_stores=10, n_categories=10, seed=42, inject_incidents=False)
    b2 = gen.build_scale_dataset(n_records=260, n_stores=10, n_categories=10, seed=42, inject_incidents=False)

    assert [(r.record_id, r.source_channel.value, r.store_id, r.timestamp, r.raw_text) for r in b1["records"]] == [
        (r.record_id, r.source_channel.value, r.store_id, r.timestamp, r.raw_text) for r in b2["records"]
    ]
    assert b1["labels"] == b2["labels"]
    assert b1["manifest"] == b2["manifest"]
    assert b1["manifest"]["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert b1["manifest"]["n_hypotheses"] == 100
    assert len(b1["records"]) == 260
    assert all(r.provenance_tag == "SYNTHETIC_DEV_ONLY" for r in b1["records"])
    assert set(ch.value for ch in SourceChannel) == {r.source_channel.value for r in b1["records"]}

    norms = normalize_batch(b1["records"])
    dedups = deduplicate_exact(b1["records"], norms)
    statuses = {d.dedup_status for d in dedups}
    assert {
        DedupStatus.UNIQUE,
        DedupStatus.CONFIRMED_DUPLICATE,
        DedupStatus.CROSS_CHANNEL_COPY,
        DedupStatus.DUPLICATE_CANDIDATE,
        DedupStatus.INDEPENDENT_IDENTICAL,
    }.issubset(statuses)
    assert any(n.is_truncated for n in norms)
    assert any(not r.raw_text.strip() for r in b1["records"])

    # Optional incident flag adds safety + burst slices cleanly without touching non-injected runs
    b_inc = gen.build_scale_dataset(n_records=260, n_stores=10, n_categories=10, seed=42, inject_incidents=True)
    assert b_inc["manifest"]["slice_counts"].get("injected_policy", 0) >= 4
    assert b_inc["manifest"]["slice_counts"].get("injected_burst", 0) >= 8


def test_scale_placeholder_taxonomy_and_invalid_row_handling(tmp_path: Path):
    gen = _load_module("generate_scale_test_data_test", "scripts/generate_scale_test_data.py")

    b30 = gen.build_scale_dataset(
        n_records=300,
        n_stores=25,
        n_categories=30,
        seed=7,
        inject_incidents=False,
        include_invalid_rows=True,
    )
    assert b30["manifest"]["n_hypotheses"] == 25 * 30
    assert b30["cfg"].taxonomy["schema_status"] == "SYNTHETIC_SCALE_PLACEHOLDER_TAXONOMY"
    cat_ids = [item["id"] for item in b30["cfg"].taxonomy["issue_types"]]
    assert len(cat_ids) == 30
    assert all(cid.startswith("Scale_Placeholder_Cat_") for cid in cat_ids)

    paths = gen.write_scale_dataset(b30, tmp_path / "scale_30")
    res_ok = validate_round2_dataset(
        feedback_path=paths["feedback_parquet"],
        store_master_path=paths["store_master_csv"],
        cfg=b30["cfg"],
        allow_synthetic=True,
    )
    assert res_ok.report["schema_validation"]["accepted_feedback_rows"] == 300
    assert res_ok.report["schema_validation"]["rejected_feedback_rows"] == 3

    # Must refuse synthetic provenance if allow_synthetic=False
    res_rej = validate_round2_dataset(
        feedback_path=paths["feedback_parquet"],
        store_master_path=paths["store_master_csv"],
        cfg=b30["cfg"],
        allow_synthetic=False,
    )
    assert res_rej.report["readiness_status"] == "FAILED_VALIDATION"
    assert "Synthetic provenance rejected" in str(res_rej.report["provenance"].get("error", ""))


def test_benchmark_scale_trial_reports_all_stages_and_exact_hypothesis_family():
    bench = _load_module("benchmark_scale_test", "scripts/benchmark_scale.py")

    trial = bench.run_single_benchmark_trial(
        n_records=220,
        n_stores=10,
        n_categories=10,
        seed=42,
        inject_incidents=True,
        run_full_pipeline_verify=False,
    )
    required_stages = {
        "ingestion",
        "schema_validation",
        "normalisation",
        "deduplication",
        "policy_checks",
        "classification_train",
        "classification",
        "statistical_detection",
        "routing",
        "pdf_generation",
        "dashboard_preparation",
    }
    assert required_stages <= set(trial["stage_seconds"].keys())
    assert trial["n_hypotheses"] == 100
    assert trial["total_mc_simulations"] > 0
    assert trial["end_to_end_scoring_seconds"] > 0.0
    assert trial["records_per_second_scoring"] > 0.0
    assert trial["peak_rss_mb"] > 0.0
    assert trial["python_traced_peak_mb"] > 0.0


def test_uninstrumented_final_40k_harness_modes_and_hypothesis_invariance():
    qg3 = _load_module("run_final_40k_benchmark_test", "scripts/run_final_40k_benchmark.py")

    pure = qg3.execute_single_worker(
        mode="pure_e2e",
        n_records=220,
        n_stores=10,
        n_categories=10,
        seed=42,
        inject_incidents=False,
    )
    assert pure["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert pure["stage_seconds"] == {}
    assert pure["python_traced_peak_mib"] is None
    assert pure["n_hypotheses"] == 100
    assert pure["total_mc_draws"] > 0
    assert pure["peak_rss_mib"] > 0.0

    staged = qg3.execute_single_worker(
        mode="stage_timed",
        n_records=220,
        n_stores=10,
        n_categories=10,
        seed=42,
        inject_incidents=True,
    )
    assert set(staged["stage_seconds"].keys()) >= {
        "ingestion",
        "schema_validation",
        "normalisation",
        "deduplication",
        "policy_checks",
        "classification_train",
        "classification",
        "statistical_detection",
        "routing",
        "pdf_generation",
        "dashboard_preparation",
    }
    assert staged["n_policy_alerts"] >= 4
    assert staged["total_mc_draws"] > 0
