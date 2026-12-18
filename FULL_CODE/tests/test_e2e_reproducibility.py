"""Test Suite 15: End-to-end pipeline runtime, PDF generation, and deterministic reproducibility."""

from pathlib import Path

from feedback_engine.config import load_configs
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.models import train_level1_baseline
from feedback_engine.normalisation import normalize_batch


def test_end_to_end_reproducibility_and_pdf_brief_generation(tmp_path):
    cfg = load_configs("configs")
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    norms = normalize_batch(raw_records)
    dedups = deduplicate_exact(raw_records, norms)
    splits = build_leakage_free_splits(raw_records, dedups, stores, seed=42)

    train_ids = set(splits.chrono_train_ids)
    lbl_map = {x["record_id"]: x for x in labels}
    norm_map = {n.record_id: n for n in norms}
    train_raw = [r for r in raw_records if r.record_id in train_ids]

    bundle = train_level1_baseline(
        norm_records=[norm_map[r.record_id] for r in train_raw],
        raw_records=train_raw,
        issue_labels=[lbl_map[r.record_id]["issue_type"] for r in train_raw],
        severity_labels=[lbl_map[r.record_id]["severity"] for r in train_raw],
        actionable_labels=[lbl_map[r.record_id]["actionable"] for r in train_raw],
        taxonomy_cfg=cfg.taxonomy,
        model_cfg=cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
    )

    out1 = run_level1_pipeline(
        raw_records=raw_records,
        stores=stores,
        cfg=cfg,
        model_bundle=bundle,
        heldout_store_ids=splits.heldout_store_ids,
        output_dir=tmp_path / "run1",
    )
    out2 = run_level1_pipeline(
        raw_records=raw_records,
        stores=stores,
        cfg=cfg,
        model_bundle=bundle,
        heldout_store_ids=splits.heldout_store_ids,
        output_dir=tmp_path / "run2",
    )

    assert out1["n_raw_records"] == len(raw_records)
    assert out1["n_policy_alerts"] >= 1
    assert out1["total_runtime_seconds"] > 0.0
    assert Path(out1["brief_paths"]["West"]).exists()
    assert Path(out1["brief_paths"]["South"]).exists()
    assert Path(out1["brief_paths"]["West"]).stat().st_size > 1000

    # Deterministic reproducibility across runs
    assert out1["n_escalations"] == out2["n_escalations"]
    assert [e.escalation_id for e in out1["escalations"]] == [e.escalation_id for e in out2["escalations"]]
    assert [a.by_adjusted_q for a in out1["anomaly_signals"]] == [a.by_adjusted_q for a in out2["anomaly_signals"]]
