"""End-to-end Workstream 5 validation for annotation pilot, leakage gates, and provenance separation."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from feedback_engine.annotation import (
    ANNOTATION_COLUMNS,
    export_records_for_annotation,
    load_annotation_batch_with_report,
    prepare_evaluation_ready_annotations,
)
from feedback_engine.config import load_configs
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import audit_split_integrity, build_leakage_free_splits
from feedback_engine.evaluation.model_comparison import (
    EVAL_STATUS_NO_LABELS,
    inspect_annotation_readiness,
    load_validated_evaluation_dataset,
)
from feedback_engine.normalisation import normalize_batch

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_end_to_end_synthetic_annotation_pilot_workflow_and_guardrails(tmp_path: Path):
    cfg = load_configs("configs")
    issues = [str(item["id"]) for item in cfg.taxonomy["issue_types"]]
    valid_issues = set(issues)

    # Production default remains Level 1 TF-IDF + LogisticRegression; Level 2 MuRIL disabled by default
    assert cfg.model["level1_baseline"]["classifier_type"] == "logistic_regression"
    assert cfg.model["level2_muril"]["enabled"] is False

    # Inspect repo annotations dir: zero genuine RT-05 ground-truth labels present pre-Round-2
    repo_readiness = inspect_annotation_readiness(cfg)
    assert repo_readiness["has_valid_rt05_labels"] is False
    assert repo_readiness["total_valid_rt05_rows"] == 0

    stores = [
        StoreMasterRecord(store_id="PILOT-ST-01", region="West", store_size=9000.0, store_format="flagship"),
        StoreMasterRecord(store_id="PILOT-ST-02", region="West", store_size=2800.0, store_format="standard"),
        StoreMasterRecord(store_id="PILOT-ST-03", region="South", store_size=3100.0, store_format="standard"),
        StoreMasterRecord(store_id="PILOT-ST-04", region="South", store_size=500.0, store_format="express"),
        StoreMasterRecord(store_id="PILOT-ST-05", region="North", store_size=4500.0, store_format="supermarket"),
    ]
    st_csv = tmp_path / "pilot_stores.csv"
    with st_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["store_id", "region", "store_size", "store_format"])
        for st in stores:
            w.writerow([st.store_id, st.region, st.store_size, st.store_format])

    t0 = datetime(2026, 11, 1, 9, 0)
    recs: list[RawRecord] = []
    for i in range(24):
        iss = issues[i % len(issues)]
        recs.append(
            RawRecord(
                record_id=f"PILOT-{i:03d}",
                source_record_id=f"SRC-PILOT-{i:03d}",
                source_channel=list(SourceChannel)[i % 4],
                store_id=stores[i % len(stores)].store_id,
                timestamp=t0 + timedelta(days=i),
                raw_text=f"Synthetic pilot operational message #{i} for {iss}",
                reporter_id=f"SECRET-PHONE-{i}",
                message_id=f"SECRET-MSG-{i}",
                provenance_tag="SYNTHETIC_DEV_ONLY",
            )
        )
    # Cross-store duplicate copy targeting PILOT-000 -> split auditor must isolate cleanly
    recs.append(
        RawRecord(
            record_id="PILOT-BRIDGE",
            source_channel=SourceChannel.STAFF_WHATSAPP,
            store_id=stores[2].store_id,
            timestamp=t0 + timedelta(days=23, hours=2),
            raw_text="Forwarded note: Synthetic pilot operational message #0",
            copy_provenance_id="SRC-PILOT-000",
            reporter_id="SECRET-STAFF-BRIDGE",
            provenance_tag="SYNTHETIC_DEV_ONLY",
        )
    )

    norms = normalize_batch(recs)
    dedups = deduplicate_exact(recs, norms)
    # 1. Export PII-free pilot annotation sheet
    export_csv = export_records_for_annotation(
        recs, tmp_path / "pilot_export.csv", dedup_results=dedups, eligible_only=True
    )
    exported_txt = export_csv.read_text(encoding="utf-8")
    assert "SECRET-PHONE-" not in exported_txt
    assert "SECRET-MSG-" not in exported_txt
    assert "PILOT-BRIDGE" not in exported_txt  # CROSS_CHANNEL_COPY excluded from eligible export

    with export_csv.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 24

    # 2. Simulate independent dual annotators + controlled disagreements + invalid label check
    for idx, row in enumerate(rows):
        iss1 = issues[idx % len(issues)]
        iss2 = issues[(idx + 1) % len(issues)] if idx in {2, 9, 17} else iss1
        sev = (
            "HIGH"
            if iss1 in {"Cold_Chain_Failure", "Food_Safety_Allergen", "Store_Hygiene_Pest", "Staff_Misconduct"}
            else "MEDIUM"
        )
        act = "0" if iss1 == "General_Praise_Noise" else "1"
        row.update(
            {
                "annotator_1_id": "PILOT-ANN-1",
                "annotator_1_timestamp": "2026-11-26T10:00:00",
                "annotator_1_issue": iss1,
                "annotator_1_severity": sev,
                "annotator_1_actionable": act,
                "annotator_1_policy_sensitive": "true" if sev == "HIGH" else "false",
                "annotator_2_id": "PILOT-ANN-2",
                "annotator_2_timestamp": "2026-11-26T11:30:00",
                "annotator_2_issue": iss2,
                "annotator_2_severity": sev,
                "annotator_2_actionable": act,
                "annotator_2_policy_sensitive": "true" if sev == "HIGH" else "false",
            }
        )

    # Check rejection of sentiment label as issue_type
    bad_sent = [dict(r) for r in rows]
    bad_sent[0]["annotator_2_issue"] = "negative"
    bad_sent_path = tmp_path / "bad_sentiment.csv"
    with bad_sent_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(bad_sent)
    with pytest.raises(ValueError, match="sentiment polarity"):
        load_annotation_batch_with_report(bad_sent_path, valid_issues=valid_issues)

    # Check rejection of missing required column
    bad_schema_path = tmp_path / "bad_cols.csv"
    bad_schema_path.write_text("record_id,raw_text\nPILOT-000,hello\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required columns"):
        load_annotation_batch_with_report(bad_schema_path, valid_issues=valid_issues)

    # Save pending disagreement file -> must preserve disagreements and block eval export
    pending_path = tmp_path / "pilot_pending.csv"
    with pending_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    parsed_p, summary_p, rep_p = load_annotation_batch_with_report(pending_path, valid_issues=valid_issues)
    assert rep_p["unresolved_disagreement_count"] == 3
    assert summary_p["raw_issue_agreement"] == pytest.approx(21 / 24, abs=1e-4)
    assert 0.0 < summary_p["cohen_kappa_issue"] < 1.0
    assert parsed_p[2].adjudication_status == "PENDING_ADJUDICATION"

    with pytest.raises(ValueError, match="unresolved disagreements"):
        prepare_evaluation_ready_annotations(
            annotation_path=pending_path,
            output_path=tmp_path / "blocked.parquet",
            valid_issues=valid_issues,
            allow_synthetic=True,
        )

    # 3. Complete adjudication on all 3 disagreement rows -> eval_ready succeeds for isolated synthetic software test
    for idx in (2, 9, 17):
        iss1 = rows[idx]["annotator_1_issue"]
        rows[idx].update(
            {
                "adjudicator_id": "PILOT-LEAD-01",
                "adjudication_timestamp": "2026-11-27T09:00:00",
                "adjudicator_issue": iss1,
                "adjudicator_severity": rows[idx]["annotator_1_severity"],
                "adjudicator_actionable": rows[idx]["annotator_1_actionable"],
                "adjudicator_policy_sensitive": rows[idx]["annotator_1_policy_sensitive"],
                "adjudication_notes": "Resolved cleanly in pilot audit",
            }
        )
    adj_path = tmp_path / "pilot_adjudicated.csv"
    with adj_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    # Real evaluation path MUST REJECT SYNTHETIC_DEV_ONLY pilot annotations cleanly!
    with pytest.raises(ValueError, match=EVAL_STATUS_NO_LABELS):
        load_validated_evaluation_dataset(
            cfg=cfg,
            annotations_path=adj_path,
            store_master_path=st_csv,
            allow_synthetic_for_software_test=False,
        )

    cli_eval = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "evaluate_model_candidates.py"),
            "--mode",
            "evaluate",
            "--annotations-file",
            str(adj_path),
            "--store-master",
            str(st_csv),
            "--skip-muril",
        ],
        capture_output=True,
        text=True,
    )
    assert cli_eval.returncode == 2
    payload = json.loads(cli_eval.stdout)
    assert payload["evaluation_status"] == EVAL_STATUS_NO_LABELS
    assert "SYNTHETIC_DEV_ONLY" in payload["error"]

    # Isolated software export with explicit allow_synthetic=True succeeds
    eval_pq = tmp_path / "pilot_eval_ready.parquet"
    ready_res = prepare_evaluation_ready_annotations(
        annotation_path=adj_path,
        output_path=eval_pq,
        valid_issues=valid_issues,
        allow_synthetic=True,
    )
    assert ready_res["n_evaluation_ready_rows"] == 24
    assert ready_res["annotation_report"]["adjudicated_count"] == 3
    assert eval_pq.exists()

    # 4. Verify leakage-free chronological + leave-store-out split + bridge isolation
    splits = build_leakage_free_splits(recs, dedups, stores, leave_store_out_frac=0.25, seed=42)
    audit = audit_split_integrity(
        splits,
        recs,
        dedups,
        issue_labels={r.record_id: issues[i % len(issues)] for i, r in enumerate(recs)},
        calibration_fraction=0.20,
    )
    assert audit["group_overlap"]["zero_group_leakage"] is True
    assert audit["store_overlap"]["zero_store_leakage"] is True
    assert audit["calibration_separation"]["disjoint_from_base_train"] is True
    assert audit["calibration_separation"]["disjoint_from_val_and_test"] is True
