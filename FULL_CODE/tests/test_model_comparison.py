"""Tests for TF-IDF vs MuRIL evaluation harness, strict label gating, and decision rules."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from feedback_engine.config import load_configs
from feedback_engine.contracts import SourceChannel
from feedback_engine.evaluation.model_comparison import (
    EVAL_STATUS_NO_LABELS,
    build_synthetic_software_test_dataset,
    inspect_annotation_readiness,
    load_validated_evaluation_dataset,
    recommend_model_decision,
    run_candidate_comparison,
)
from feedback_engine.features import FrozenMuRILEncoder


class _FastMockTokenizer:
    def __call__(
        self,
        texts: list[str],
        *,
        padding: bool = True,
        truncation: bool = True,
        max_length: int = 160,
        return_tensors: str = "pt",
    ) -> dict[str, Any]:
        import torch

        rows = []
        for t in texts:
            toks = [101] + [200 + (sum(ord(c) for c in w) % 200) for w in t.lower().split()[: max_length - 2]] + [102]
            rows.append(toks)
        max_len = max(len(r) for r in rows) if rows else 1
        ids = [r + [0] * (max_len - len(r)) for r in rows]
        masks = [[1] * len(r) + [0] * (max_len - len(r)) for r in rows]
        return {
            "input_ids": torch.tensor(ids, dtype=torch.long),
            "attention_mask": torch.tensor(masks, dtype=torch.long),
        }


def _make_fast_mock_bert(hidden_size: int = 16) -> Any:
    import torch

    class _FastMockBert(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.config = SimpleNamespace(hidden_size=hidden_size, max_position_embeddings=512)
            self.emb = torch.nn.Embedding(512, hidden_size)

        def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor | None = None):
            return SimpleNamespace(last_hidden_state=self.emb(input_ids % 512))

    return _FastMockBert()


def test_repo_has_no_valid_rt05_ground_truth_by_default():
    cfg = load_configs("configs")
    readiness = inspect_annotation_readiness(cfg)
    assert readiness["has_valid_rt05_labels"] is False
    assert readiness["total_valid_rt05_rows"] == 0


def test_synthetic_and_sentiment_provenance_rejected_for_real_evaluation(tmp_path):
    cfg = load_configs("configs")
    stores_csv = tmp_path / "stores.csv"
    with stores_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["store_id", "region", "store_size"])
        w.writerow(["S-01", "West", "1200"])

    # 1. Synthetic provenance must be blocked unless synthetic software test mode
    syn_csv = tmp_path / "syn.csv"
    with syn_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "record_id",
                "source_channel",
                "store_id",
                "timestamp",
                "raw_text",
                "issue_type",
                "severity",
                "actionable",
                "provenance_tag",
            ]
        )
        w.writerow(
            [
                "R1",
                "online_review",
                "S-01",
                "2026-11-01T10:00:00",
                "freezer warm",
                "Cold_Chain_Failure",
                "HIGH",
                "1",
                "SYNTHETIC_DEV_ONLY",
            ]
        )

    with pytest.raises(ValueError, match="NOT EVALUATED — NO VALID RT-05 LABELS"):
        load_validated_evaluation_dataset(
            cfg=cfg, annotations_path=syn_csv, store_master_path=stores_csv, allow_synthetic_for_software_test=False
        )

    # 2. Sentiment labels masquerading as RT-05 must be rejected even with arbitrary provenance
    sent_csv = tmp_path / "sentiment.csv"
    with sent_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "record_id",
                "source_channel",
                "store_id",
                "timestamp",
                "raw_text",
                "issue_type",
                "severity",
                "actionable",
                "provenance_tag",
            ]
        )
        w.writerow(
            [
                "R2",
                "online_review",
                "S-01",
                "2026-11-01T10:00:00",
                "bad store",
                "negative",
                "HIGH",
                "1",
                "HUMAN_REVIEWED",
            ]
        )

    with pytest.raises(ValueError, match="sentiment polarity"):
        load_validated_evaluation_dataset(
            cfg=cfg, annotations_path=sent_csv, store_master_path=stores_csv, allow_synthetic_for_software_test=False
        )


def test_dual_annotated_handbook_schema_and_end_to_end_candidate_comparison(tmp_path):
    cfg = load_configs("configs")
    stores_csv = tmp_path / "stores.csv"
    with stores_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["store_id", "region", "store_size", "store_format"])
        for idx in range(5):
            w.writerow([f"ST-{idx}", "West" if idx < 3 else "South", 1000 + idx * 300, "standard"])

    fb_csv = tmp_path / "raw_feedback.csv"
    ann_csv = tmp_path / "adjudicated_rt05.csv"
    t0 = datetime(2026, 10, 1, 9, 0)

    patterns = [
        ("Freezer 2 warm milk spoiling +9C", "Cold_Chain_Failure", "HIGH", "1"),
        ("POS counter 1 UPI fail payment stuck", "Billing_POS_Failure", "MEDIUM", "1"),
        ("Great service and friendly cashier", "General_Praise_Noise", "LOW", "0"),
        ("Oil spill on aisle floor customer slipped", "Store_Hygiene_Pest", "HIGH", "1"),
        ("Rice bags empty out of stock on shelf", "Stock_Availability_Mismatch", "MEDIUM", "1"),
    ]

    with (
        fb_csv.open("w", newline="", encoding="utf-8") as f_fb,
        ann_csv.open("w", newline="", encoding="utf-8") as f_an,
    ):
        fb_w = csv.writer(f_fb)
        an_w = csv.writer(f_an)
        fb_w.writerow(["record_id", "source_channel", "store_id", "timestamp", "raw_text", "provenance_tag"])
        an_w.writerow(
            [
                "record_id",
                "source_channel",
                "store_id",
                "raw_text",
                "annotator_1_issue",
                "annotator_1_severity",
                "annotator_1_actionable",
                "annotator_2_issue",
                "annotator_2_severity",
                "annotator_2_actionable",
                "adjudicator_issue",
                "adjudicator_severity",
                "adjudicator_actionable",
                "adjudication_notes",
                "needs_adjudication",
                "provenance_tag",
            ]
        )
        for i in range(120):
            txt, iss, sev, act = patterns[i % len(patterns)]
            rid = f"RT05-{i:03d}"
            sid = f"ST-{(i // len(patterns)) % 5}"
            ts = (t0 + timedelta(days=i // 4, hours=i % 5)).isoformat()
            ch = SourceChannel.ONLINE_REVIEW.value if i % 2 == 0 else SourceChannel.STAFF_WHATSAPP.value
            full_txt = f"{txt} item #{i}"
            fb_w.writerow([rid, ch, sid, ts, full_txt, "HUMAN_REVIEWED_RT05_PILOT"])
            an_w.writerow(
                [
                    rid,
                    ch,
                    sid,
                    full_txt,
                    iss,
                    sev,
                    act,
                    iss,
                    sev,
                    act,
                    "",
                    "",
                    "",
                    "",
                    "false",
                    "HUMAN_REVIEWED_RT05_PILOT",
                ]
            )

    dataset = load_validated_evaluation_dataset(
        cfg=cfg,
        annotations_path=ann_csv,
        store_master_path=stores_csv,
        feedback_path=fb_csv,
        allow_synthetic_for_software_test=False,
    )
    assert dataset.is_genuine_rt05 is True
    assert len(dataset.raw_records) == 120

    pytest.importorskip("torch", reason="Optional [muril] extra ('torch') not installed")
    mock_enc = FrozenMuRILEncoder(tokenizer=_FastMockTokenizer(), model=_make_fast_mock_bert(hidden_size=16))
    report = run_candidate_comparison(dataset, cfg, c_grid=(0.5, 2.0), muril_encoder=mock_enc, run_muril=True)

    assert report["is_genuine_rt05_ground_truth"] is True
    assert all(report["split_leakage_checks"].values())
    assert report["split_sizes"]["chrono_train"] > 0
    assert report["split_sizes"]["chrono_test"] > 0
    assert report["split_sizes"]["heldout_test"] > 0

    for key in ("tfidf_baseline", "muril_experimental"):
        cand = report["candidates"][key]
        assert cand["status"] == "COMPLETED"
        chrono_m = cand["splits"]["chronological_test"]
        assert "per_category" in chrono_m["issue_classification"]
        assert "confusion_matrix" in chrono_m["issue_classification"]
        assert "high_severity_recall" in chrono_m["severity"]
        assert "brier_score" in chrono_m["actionability"]
        assert "ece" in chrono_m["actionability"]
        assert "precision_at_threshold" in chrono_m["actionability"]
        assert "recall_at_threshold" in chrono_m["actionability"]


def test_synthetic_software_validation_never_claims_real_promotion_and_handles_missing_muril():
    cfg = load_configs("configs")
    syn_ds = build_synthetic_software_test_dataset()

    # Simulate unavailable MuRIL by passing failing loader -> TF-IDF completes, MuRIL reports UNAVAILABLE
    failing_enc = FrozenMuRILEncoder(
        local_files_only=True,
        tokenizer_loader=lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")),
        model_loader=lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")),
    )
    report = run_candidate_comparison(syn_ds, cfg, c_grid=(2.0,), muril_encoder=failing_enc, run_muril=True)

    assert "NOT EVALUATED — NO VALID RT-05 LABELS" in report["evaluation_status"]
    assert report["candidates"]["tfidf_baseline"]["status"] == "COMPLETED"
    assert report["candidates"]["muril_experimental"]["status"] == "UNAVAILABLE"
    assert report["decision"]["recommendation"] == "RETAIN_TFIDF_BASELINE"
    assert report["decision"]["production_default_changed"] is False


def test_decision_rules_cover_all_promotion_outcomes():
    fake_tfidf = {
        "status": "COMPLETED",
        "splits": {
            "chronological_test": {
                "issue_classification": {"macro_f1": 0.72},
                "severity": {"high_severity_recall": 0.88},
                "actionability": {"brier_score": 0.14, "ece": 0.08},
            }
        },
    }
    better_muril_slow = {
        "status": "COMPLETED",
        "splits": {
            "chronological_test": {
                "issue_classification": {"macro_f1": 0.80},
                "severity": {"high_severity_recall": 0.90},
                "actionability": {"brier_score": 0.12, "ece": 0.06},
            }
        },
        "efficiency": {"chronological_test": {"records_per_second": 91.4}},
    }
    better_muril_fast = {
        **better_muril_slow,
        "efficiency": {"chronological_test": {"records_per_second": 420.0}},
    }
    worse_safety_muril = {
        **better_muril_fast,
        "splits": {
            "chronological_test": {
                "issue_classification": {"macro_f1": 0.81},
                "severity": {"high_severity_recall": 0.70},
                "actionability": {"brier_score": 0.12, "ece": 0.06},
            }
        },
    }

    assert (
        recommend_model_decision(is_genuine_rt05=False, tfidf_report=fake_tfidf, muril_report=better_muril_fast)[
            "recommendation"
        ]
        == "RETAIN_TFIDF_BASELINE"
    )

    assert (
        recommend_model_decision(
            is_genuine_rt05=True, tfidf_report=fake_tfidf, muril_report=better_muril_slow, min_practical_rps=250.0
        )["recommendation"]
        == "CONTINUE_MURIL_EXPERIMENTATION"
    )

    eligible = recommend_model_decision(
        is_genuine_rt05=True, tfidf_report=fake_tfidf, muril_report=better_muril_fast, min_practical_rps=250.0
    )
    assert eligible["recommendation"] == "ELIGIBLE_FOR_CONTROLLED_MURIL_INTEGRATION"
    assert eligible["production_default_changed"] is False

    assert (
        recommend_model_decision(
            is_genuine_rt05=True, tfidf_report=fake_tfidf, muril_report=worse_safety_muril, min_practical_rps=250.0
        )["recommendation"]
        == "RETAIN_TFIDF_BASELINE"
    )


def test_evaluate_cli_check_data_and_synthetic_software_mode():
    root = Path(__file__).resolve().parents[1]
    script = root / "scripts" / "evaluate_model_candidates.py"

    chk = subprocess.run([sys.executable, str(script), "--mode", "check-data"], capture_output=True, text=True)
    assert chk.returncode == 2
    chk_json = json.loads(chk.stdout)
    assert chk_json["evaluation_status"] == EVAL_STATUS_NO_LABELS

    syn = subprocess.run(
        [sys.executable, str(script), "--mode", "synthetic-software-test", "--skip-muril"],
        capture_output=True,
        text=True,
        check=True,
    )
    syn_json = json.loads(syn.stdout)
    assert "NOT EVALUATED — NO VALID RT-05 LABELS" in syn_json["evaluation_status"]
    assert syn_json["candidates"]["tfidf_baseline"]["status"] == "COMPLETED"
    assert syn_json["decision"]["recommendation"] == "RETAIN_TFIDF_BASELINE"
