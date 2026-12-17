"""Test Suite 8: Three separate classifier outputs, annotation workflow, and sentiment rejection."""

import pytest

from feedback_engine.annotation import (
    load_and_adjudicate_annotations,
    validate_not_sentiment_label,
)
from feedback_engine.config import load_configs
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.models import ModelNotTrainedError, run_level1_inference, train_level1_baseline
from feedback_engine.normalisation import normalize_batch


def test_sentiment_labels_strictly_rejected():
    for bad in ["positive", "Negative", "NEUTRAL", "pos", "neg"]:
        with pytest.raises(ValueError, match="sentiment polarity"):
            validate_not_sentiment_label(bad, "issue_type")


def test_annotation_dual_review_and_adjudication(tmp_path):
    csv_file = tmp_path / "ann.csv"
    csv_file.write_text(
        "record_id,source_channel,store_id,raw_text,"
        "annotator_1_issue,annotator_1_severity,annotator_1_actionable,"
        "annotator_2_issue,annotator_2_severity,annotator_2_actionable,"
        "adjudicator_issue,adjudicator_severity,adjudicator_actionable,adjudication_notes,needs_adjudication,provenance_tag\n"
        "R1,app_rating,S1,ice cream melted,Cold_Chain_Failure,HIGH,1,Cold_Chain_Failure,HIGH,1,,,,agreed,false,HUMAN\n"
        "R2,online_review,S1,slow app,App_Digital_Ordering,MEDIUM,1,Billing_POS_Failure,LOW,1,App_Digital_Ordering,MEDIUM,1,app not pos,false,HUMAN\n"
        "R3,online_review,S1,weird noise,Cold_Chain_Failure,LOW,1,Store_Hygiene_Pest,MEDIUM,1,,,,,true,HUMAN\n",
        encoding="utf-8",
    )
    cfg = load_configs("configs")
    valid_issues = {x["id"] for x in cfg.taxonomy["issue_types"]}
    rows, summary = load_and_adjudicate_annotations(csv_file, valid_issues=valid_issues)

    assert len(rows) == 3
    assert rows[0].resolved_issue == "Cold_Chain_Failure"
    assert rows[1].resolved_issue == "App_Digital_Ordering"
    assert rows[2].needs_adjudication is True
    assert rows[2].resolved_issue is None
    assert summary["resolved_rows"] == 2.0
    assert summary["needs_adjudication"] == 1.0


def test_three_independent_classifier_outputs_and_untrained_error(tmp_path):
    cfg = load_configs("configs")
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    lbl_map = {x["record_id"]: x for x in labels}
    norm_records = normalize_batch(raw_records)

    bundle = train_level1_baseline(
        norm_records=norm_records,
        raw_records=raw_records,
        issue_labels=[lbl_map[r.record_id]["issue_type"] for r in raw_records],
        severity_labels=[lbl_map[r.record_id]["severity"] for r in raw_records],
        actionable_labels=[lbl_map[r.record_id]["actionable"] for r in raw_records],
        taxonomy_cfg=cfg.taxonomy,
        model_cfg=cfg.model,
        save_path=tmp_path / "m.joblib",
    )
    preds, telemetry = run_level1_inference(bundle, norm_records, raw_records)
    assert len(preds) == len(raw_records)
    assert telemetry["records_per_second"] > 0
    for p in preds:
        assert p.pred_issue in {x["id"] for x in cfg.taxonomy["issue_types"]}
        assert p.pred_severity.value in {"LOW", "MEDIUM", "HIGH"}
        assert 0.0 <= p.actionability_prob <= 1.0

    with pytest.raises(ModelNotTrainedError):
        bundle.__class__.load(tmp_path / "does_not_exist.joblib")
