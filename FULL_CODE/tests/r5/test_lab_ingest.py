"""Custom Dataset Lab intake: safe file names, ZIP extraction, size limits, templates and column mapping."""

from __future__ import annotations

import io
import stat
import zipfile

import pandas as pd
import pytest

from feedback_engine.r5.lab.config import LabConfig
from feedback_engine.r5.lab.ingest import (
    KNOWN_FILES,
    IngestError,
    apply_mapping,
    extract_zip_safely,
    read_header,
    sanitize_filename,
    save_csv_upload,
    template_csv,
)


def _zip(entries: dict[str, bytes], symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in entries.items():
            z.writestr(name, body)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, "/etc/passwd")
    return buf.getvalue()


def test_sanitize_filename_strips_paths_and_odd_characters():
    assert sanitize_filename("../../etc/feedback.csv") == "feedback.csv"
    assert sanitize_filename("C:\\Users\\x\\Feedback.CSV") == "feedback.csv"
    assert sanitize_filename("we ird$name.csv") == "we_ird_name.csv"
    with pytest.raises(IngestError):
        sanitize_filename("..")


def test_zip_slip_absolute_symlink_and_unknown_entries_are_never_written(tmp_path):
    dest = tmp_path / "ws" / "upload"
    data = _zip(
        {
            "bundle/feedback.csv": b"feedback_id,channel,created_at,store_id,rating,text\n",
            "../../evil/store_master.csv": b"x",
            "/abs/issue_taxonomy.csv": b"x",
            "notes.txt": b"hello",
            "__MACOSX/._feedback.csv": b"x",
        },
        symlink="week_calendar.csv",
    )
    res = extract_zip_safely(data, dest, LabConfig())
    assert res.written == ["feedback.csv"]
    reasons = dict(res.skipped)
    assert "unsafe path" in reasons["../../evil/store_master.csv"]
    assert "unsafe path" in reasons["/abs/issue_taxonomy.csv"]
    assert reasons["week_calendar.csv"] == "symbolic link"
    assert "not one of the accepted" in reasons["notes.txt"]
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["feedback.csv"]
    assert not (tmp_path / "evil").exists()


def test_size_limits_and_zip_bomb_guard(tmp_path):
    small = LabConfig(max_file_mb=0.001, max_zip_mb=1, max_compression_ratio=5)
    with pytest.raises(IngestError, match="limit"):
        save_csv_upload("feedback.csv", b"x" * 5000, tmp_path, small)
    bomb = _zip({"feedback.csv": b"0" * 200_000})
    res_cfg = LabConfig(max_compression_ratio=5)
    with pytest.raises(IngestError, match="none of the accepted"):
        extract_zip_safely(bomb, tmp_path / "b", res_cfg)
    with pytest.raises(IngestError, match="entries"):
        extract_zip_safely(_zip({f"f{i}.csv": b"x" for i in range(5)}), tmp_path / "c", LabConfig(max_zip_members=3))
    with pytest.raises(IngestError, match="Not a valid ZIP"):
        extract_zip_safely(b"not a zip", tmp_path / "d", LabConfig())


def test_unknown_csv_name_is_refused(tmp_path):
    with pytest.raises(IngestError, match="not one of the accepted"):
        save_csv_upload("orders.csv", b"a,b\n", tmp_path, LabConfig())


def test_templates_have_exactly_the_contract_columns():
    for name, cols in KNOWN_FILES.items():
        df = pd.read_csv(io.BytesIO(template_csv(name)), dtype=str)
        assert tuple(df.columns) == cols
        assert len(df) == 1


def test_mapping_writes_a_copy_and_never_changes_the_upload(tmp_path):
    src = tmp_path / "upload" / "feedback_labels_train.csv"
    src.parent.mkdir()
    src.write_text("id,label,sev,act\nA,IT,low,1\n")
    before = src.read_bytes()
    rec = apply_mapping(
        src,
        tmp_path / "data" / "feedback_labels_train.csv",
        {"id": "feedback_id", "label": "issue_type_id", "sev": "severity", "act": "actionable"},
        KNOWN_FILES["feedback_labels_train.csv"],
    )
    assert src.read_bytes() == before
    assert rec["still_missing"] == []
    assert read_header(tmp_path / "data" / "feedback_labels_train.csv") == list(
        KNOWN_FILES["feedback_labels_train.csv"]
    )
    with pytest.raises(IngestError, match="same target"):
        apply_mapping(src, tmp_path / "x.csv", {"id": "feedback_id", "label": "feedback_id"}, ())
