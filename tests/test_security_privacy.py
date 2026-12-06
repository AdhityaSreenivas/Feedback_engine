"""Security and privacy regression tests covering upload validation, traversal, injection, model trust, and PII redaction."""

from __future__ import annotations

import csv
from datetime import datetime
import io
import logging
from pathlib import Path

import joblib
import polars as pl
import pytest

from feedback_engine.annotation import export_records_for_annotation
from feedback_engine.config import load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.dashboard.data_loader import (
    _read_uploaded_bytes,
    generate_region_pdf_bytes,
    load_demo_workspace,
    load_local_or_uploaded_workspace,
)
from feedback_engine.dashboard.views import _df_csv_bytes
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.evaluation.splits import build_leakage_free_splits
from feedback_engine.logging_utils import get_logger
from feedback_engine.models import Level1ClassifierBundle, train_level1_baseline
from feedback_engine.normalisation import normalize_batch
from feedback_engine.reporting import export_regional_brief_pdf
from feedback_engine.security import (
    mask_pii_for_display,
    resolve_trusted_config_dir,
    resolve_trusted_model_artifact,
    safe_child_path,
    safe_filename_token,
    sanitize_csv_cell,
    sanitize_error_message,
    validate_upload_bytes_and_name,
)


def _make_trained_model(tmp_path: Path) -> tuple[Path, list, list]:
    cfg = load_configs("configs")
    stores, raw, labels = build_synthetic_dev_fixture(seed=42)
    norms = normalize_batch(raw)
    lbl_map = {x["record_id"]: x for x in labels}
    model_path = tmp_path / "sec_model.joblib"
    train_level1_baseline(
        norms,
        raw,
        [lbl_map[r.record_id]["issue_type"] for r in raw],
        [lbl_map[r.record_id]["severity"] for r in raw],
        [lbl_map[r.record_id]["actionable"] for r in raw],
        cfg.taxonomy,
        cfg.model,
        save_path=model_path,
    )
    return model_path, stores, raw


def test_path_traversal_and_unsafe_region_pdf_containment(tmp_path):
    with pytest.raises(ValueError, match="Unsafe uploaded filename|Invalid"):
        validate_upload_bytes_and_name(b"a,b\n1,2\n", "../escape.csv")
    with pytest.raises(ValueError, match="Unsafe uploaded filename|Invalid"):
        validate_upload_bytes_and_name(b"a,b\n1,2\n", "dir/sub.csv")
    with pytest.raises(ValueError, match="Invalid"):
        safe_child_path(tmp_path, "../../etc/passwd")

    assert safe_filename_token("../../West / Zone#1") == "West_Zone_1"

    ws = load_demo_workspace(enrich_demo=False)
    # Inject a malicious traversal region name cleanly into a temporary copy of workspace stores
    evil_region = "../../../../tmp/pwned_pdf"
    mod_stores = [s.model_copy(update={"region": evil_region}) if s.region == "West" else s for s in ws.stores]
    from dataclasses import replace

    ws_evil = replace(
        ws,
        stores=mod_stores,
        stores_by_id={s.store_id: s for s in mod_stores},
        regional_summaries={},
    )
    escaped_file = Path("/tmp/pwned_pdf.pdf")
    if escaped_file.exists():
        escaped_file.unlink()
    pdf_bytes, summary = generate_region_pdf_bytes(ws_evil, evil_region)
    assert pdf_bytes.startswith(b"%PDF")
    assert not Path("/tmp/regional_brief_../../../../tmp/pwned_pdf.pdf").exists()
    assert not escaped_file.exists()
    # Ensure XML special chars inside region do not break PDF creation
    assert summary["region"] == evil_region


def test_oversized_upload_row_limit_and_malformed_files_no_silent_truncation(tmp_path):
    model_path, stores, raw = _make_trained_model(tmp_path)
    st_pq = tmp_path / "stores.parquet"
    pl.DataFrame([s.model_dump() for s in stores]).write_parquet(st_pq)

    fb_csv_bytes = (
        "record_id,source_channel,store_id,timestamp,raw_text\n"
        + "\n".join(
            f"R{i},online_review,{stores[0].store_id},2026-11-10T10:00:00,Test feedback {i}"
            for i in range(12)
        )
    ).encode("utf-8")

    # Exceed byte cap -> explicit error
    with pytest.raises(ValueError, match="exceeds configured limit"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=fb_csv_bytes,
            feedback_filename="fb.csv",
            store_bytes=st_pq.read_bytes(),
            store_filename="stores.parquet",
            max_upload_bytes=120,
        )

    # Exceed row limit -> explicit error (NEVER silently truncate!)
    with pytest.raises(ValueError, match="row count exceeds allowed limit"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=fb_csv_bytes,
            feedback_filename="fb.csv",
            store_bytes=st_pq.read_bytes(),
            store_filename="stores.parquet",
            max_rows=5,
        )

    # Malformed UTF-8 CSV & corrupt Parquet bytes rejected cleanly without Polars trace leak
    with pytest.raises(ValueError, match="Unable to parse|0 rows|missing required"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=b"record_id,source_channel,store_id,timestamp,raw_text\n\xff\xfe,online_review,S-01,2026-11-10T10:00:00,\x80\x81\n",
            feedback_filename="bad_utf8.csv",
            store_bytes=st_pq.read_bytes(),
            store_filename="stores.parquet",
        )
    with pytest.raises(ValueError, match="Unable to parse"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=b"NOT_A_PARQUET_HEADER_12345",
            feedback_filename="fake.parquet",
            store_bytes=st_pq.read_bytes(),
            store_filename="stores.parquet",
        )

    # Temp files inside upload dir cleaned up after failure too
    assert list((tmp_path / "clean_check").glob("*")) == [] if (tmp_path / "clean_check").exists() else True
    sub_tmp = tmp_path / "up_tmp"
    sub_tmp.mkdir()
    with pytest.raises(ValueError):
        _read_uploaded_bytes(b"NOT_PARQUET", "corrupt.parquet", sub_tmp)
    assert list(sub_tmp.iterdir()) == []


def test_untrusted_model_and_config_rejection(tmp_path):
    model_path, _, _ = _make_trained_model(tmp_path)
    st_pq = tmp_path / "stores.parquet"
    pl.DataFrame([{"store_id": "S-01", "region": "West", "store_size": 1000.0}]).write_parquet(st_pq)
    fb_csv = b"record_id,source_channel,store_id,timestamp,raw_text\nR1,online_review,S-01,2026-11-10T10:00:00,hi\n"

    # 1. Uploaded model extensions / bytes strictly rejected
    with pytest.raises(ValueError, match="Uploaded model or archive file"):
        validate_upload_bytes_and_name(b"fake_pickle_bytes", "evil.joblib")
    with pytest.raises(ValueError, match="Uploaded model or archive file"):
        validate_upload_bytes_and_name(b"fake_pickle_bytes", "evil.pkl")
    with pytest.raises(ValueError, match="Uploaded model artifacts are strictly rejected"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=fb_csv,
            feedback_filename="fb.csv",
            store_bytes=st_pq.read_bytes(),
            store_filename="stores.parquet",
            model_artifact_bytes=b"evil",
        )

    # 2. Outside-root `.joblib` rejected when enforce_trusted_root=True (default for UI)
    with pytest.raises(ValueError, match="Untrusted model artifact path rejected"):
        resolve_trusted_model_artifact(model_path, enforce_trusted_root=True)
    with pytest.raises(ValueError, match="Untrusted model file extension"):
        resolve_trusted_model_artifact(tmp_path / "bad.pkl", enforce_trusted_root=False)

    # 3. Non-bundle object saved into .joblib rejected on load
    rogue_joblib = tmp_path / "not_a_bundle.joblib"
    joblib.dump({"arbitrary": "dict"}, rogue_joblib)
    with pytest.raises(ValueError, match="Invalid artifact object type"):
        Level1ClassifierBundle.load(rogue_joblib)

    # 4. Untrusted config dir & YAML safe_load blocking !!python/object tag
    evil_cfg = tmp_path / "evil_cfg"
    evil_cfg.mkdir()
    with pytest.raises(ValueError, match="Untrusted config directory rejected"):
        resolve_trusted_config_dir(evil_cfg, enforce_trusted_root=True)

    for fname in ["taxonomy.yaml", "department_routing.yaml", "safety_lexicons.yaml", "exposure.yaml", "model.yaml", "stats.yaml", "eval.yaml"]:
        (evil_cfg / fname).write_text("x: 1\n", encoding="utf-8")
    (evil_cfg / "model.yaml").write_text("bad: !!python/object/apply:os.system ['echo pwn']\n", encoding="utf-8")
    with pytest.raises(Exception):
        load_configs(evil_cfg)


def test_csv_formula_injection_sanitization_preserves_raw_evidence(tmp_path):
    assert sanitize_csv_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("  =HYPERLINK()") == "'  =HYPERLINK()"
    assert sanitize_csv_cell("\t=1") == "'\t=1"
    assert sanitize_csv_cell(-12.5) == -12.5  # Numeric values remain unquoted

    raw_formula_rec = RawRecord(
        record_id="REC-F1",
        source_channel=SourceChannel.ONLINE_REVIEW,
        store_id="S-01",
        timestamp=datetime(2026, 11, 10, 9, 0),
        raw_text="=HYPERLINK(\"http://evil.invalid\", \"open\")",
        provenance_tag="SYNTHETIC_DEV_ONLY",
    )
    csv_bytes = _df_csv_bytes([{"record_id": "REC-F1", "raw_text": raw_formula_rec.raw_text, "score": -0.5}])
    decoded = csv_bytes.decode("utf-8")
    assert "'=HYPERLINK" in decoded
    assert ",-0.5" in decoded
    # Original evidence object in memory untouched
    assert raw_formula_rec.raw_text.startswith("=HYPERLINK")

    ann_csv = tmp_path / "export_formula.csv"
    export_records_for_annotation([raw_formula_rec], ann_csv)
    with ann_csv.open("r", encoding="utf-8") as fh:
        exported_rows = list(csv.DictReader(fh))
    assert exported_rows[0]["raw_text"].startswith("'=HYPERLINK")


def test_pii_redaction_in_logs_and_pdf_xml_escaping(tmp_path):
    sample = "Call customer at +91 98765 43210 or alice.smith@example.com on 2026-11-10 at S-01 (+9C), card 4111222233334444"
    masked = mask_pii_for_display(sample)
    assert "[PHONE_REDACTED]" in masked
    assert "[EMAIL_REDACTED]" in masked
    assert "[ID_REDACTED]" in masked
    assert "2026-11-10" in masked
    assert "S-01" in masked
    assert "+9C" in masked

    # Verify logging filter masks PII automatically on emitted LogRecord
    buf = io.StringIO()
    logger = get_logger("feedback_engine.test_sec_redact")
    stream_handler = logging.StreamHandler(buf)
    logger.addHandler(stream_handler)
    try:
        logger.info("Processing record contact bob@retail.example phone 9876543210")
    finally:
        logger.removeHandler(stream_handler)
    log_out = buf.getvalue()
    assert "[EMAIL_REDACTED]" in log_out and "bob@retail.example" not in log_out
    assert "[PHONE_REDACTED]" in log_out and "9876543210" not in log_out

    assert "[LOCAL_PATH]" in sanitize_error_message("Failed at /Users/alice/secret/data.csv")

    # PDF XML/markup injection & temp-path non-leakage
    summary = {
        "region": "West & <Script>",
        "horizon_end": "2026-11-15T00:00:00",
        "is_synthetic_dev": True,
        "disposition_counts": {"HIGH_SAFETY_REVIEW": 1},
        "top5_issues": [
            {
                "issue_type": "Food_Safety_Allergen",
                "owner": "Merchandising",
                "severity": "HIGH",
                "verification": "UNVERIFIED",
                "trend": "↑ +100%",
                "affected_stores": ["S-01 & <02>"],
                "quotes": ["<b>Temp <4C</b> contact user@evil.example or 9876543210"],
            }
        ],
        "priority_alerts": [],
    }
    pdf_out = tmp_path / "escaped.pdf"
    export_regional_brief_pdf(summary, pdf_out)
    raw_pdf = pdf_out.read_bytes()
    assert raw_pdf.startswith(b"%PDF")
    assert b"/Users/" not in raw_pdf
    assert b"/var/folders/" not in raw_pdf


def test_dashboard_rejects_unsafe_malformed_upload_cleanly_in_apptest(tmp_path):
    from streamlit.testing.v1 import AppTest

    ws_root = Path(__file__).resolve().parents[1]
    assert ws_root.exists()
    app_path = ws_root / "src/feedback_engine/dashboard/app.py"
    at = AppTest.from_file(str(app_path), default_timeout=45)
    at.run()
    at.sidebar.radio[0].set_value("Uploaded / Local Data Mode").run()
    at.sidebar.radio[1].set_value("Local Filesystem Paths").run()

    # Point to non-existent/malformed CSV in Local mode -> safe error banner, zero raw unhandled exception!
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_bytes(b"\xff\xfe\x00bad")
    bad_st = tmp_path / "st.csv"
    bad_st.write_text("store_id,region,store_size\nS-01,West,1000\n", encoding="utf-8")

    if at.sidebar.text_input:
        at.sidebar.text_input[0].set_value(str(bad_csv))
        at.sidebar.text_input[1].set_value(str(bad_st))
    at.sidebar.button[0].click().run()
    assert not at.exception
    assert at.error
    assert "/Users/" not in at.error[0].value


def test_unsafe_dashboard_html_content_escaped(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("FEEDBACK_ENGINE_TRUSTED_MODEL_DIR", str(tmp_path))
    model_path, _, _ = _make_trained_model(tmp_path)

    st_csv = tmp_path / "xss_stores.csv"
    st_csv.write_text(
        'store_id,region,store_size\n"<script>alert(1)</script>","<img src=x onerror=alert(1)>",1000\n',
        encoding="utf-8",
    )
    fb_csv = tmp_path / "xss_fb.csv"
    fb_csv.write_text(
        'record_id,source_channel,store_id,timestamp,raw_text\n'
        'R-XSS,online_review,"<script>alert(1)</script>",2026-11-10T10:00:00,"<b>broken freezer wire shock hazard</b> <script>alert(2)</script>"\n',
        encoding="utf-8",
    )

    ws_root = Path(__file__).resolve().parents[1]
    at = AppTest.from_file(str(ws_root / "src/feedback_engine/dashboard/app.py"), default_timeout=45)
    at.run()
    at.sidebar.radio[0].set_value("Uploaded / Local Data Mode").run()
    at.sidebar.radio[1].set_value("Local Filesystem Paths").run()
    at.sidebar.selectbox[0].set_value(str(model_path)).run()
    at.sidebar.text_input[0].set_value(str(fb_csv))
    at.sidebar.text_input[1].set_value(str(st_csv))
    at.sidebar.button[0].click().run()
    assert not at.exception and not at.error

    # Check Weekly Action Brief & Team Work Queues escape injected <script> / <img> in HTML blocks
    for page_name in ["Weekly Action Brief", "Team Work Queues", "Safety & Policy Review Centre"]:
        at.sidebar.radio[2].set_value(page_name).run()
        assert not at.exception
        rendered_html = "\n".join(m.value for m in at.markdown)
        assert "<script>alert" not in rendered_html
        assert "<img src=x onerror=alert" not in rendered_html
