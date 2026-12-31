import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import docx
import openpyxl
import pytest
from reportlab.pdfgen import canvas

from feedback_engine.mapping import guess_mapping, parse_date, parse_rating, to_entries
from feedback_engine.readers import ReadError, Table, read_file, read_text

SAMPLES = Path(__file__).parent.parent / "sample_data"


def entries(table, **defaults):
    return to_entries(table, guess_mapping(table), defaults, "Asia/Kolkata")


def test_csv_with_semicolons_title_line_and_windows_encoding():
    data = "Monthly report;;\nDate;Rating;Comment\n31/12/2026;2;Café was dirty, not good\n".encode("cp1252")
    [table] = read_file("a.csv", data)
    [entry] = entries(table)
    assert entry["text"] == "Café was dirty, not good"
    assert entry["rating"] == 2
    assert entry["reported_at"].isoformat() == "2026-12-30T18:30:00+00:00"


def test_csv_without_header_keeps_the_first_row():
    [table] = read_file(
        "a.csv", b"The queue was far too long and nobody opened another counter today\nRude cashier at the desk\n"
    )
    assert [e["text"][:9] for e in entries(table)] == ["The queue", "Rude cash"]


def test_excel_reads_every_sheet_with_real_dates():
    book = openpyxl.Workbook()
    book.active.append(["Created", "Store", "Feedback"])
    book.active.append([datetime(2026, 12, 1, 9, 30), "Hebbal", "Freezer not working"])
    notes = book.create_sheet("Staff")
    notes.append(["Employee", "Note"])
    notes.append(["Asha", "Scanner broken again"])
    out = io.BytesIO()
    book.save(out)
    first, second = read_file("b.xlsx", out.getvalue())
    assert entries(first)[0]["location"] == "Hebbal"
    assert entries(first)[0]["reported_at"].hour == 4
    assert entries(second)[0]["author"] == "Asha"


def test_nested_json_and_json_lines():
    body = {
        "meta": {"tags": ["a", "b", "c", "d"]},
        "data": {"items": [{"user": {"name": "Li"}, "body": "App crashed twice"}]},
    }
    [table] = read_file("c.json", json.dumps(body).encode())
    assert entries(table)[0] == {**entries(table)[0], "text": "App crashed twice", "author": "Li"}
    [table] = read_file("c.jsonl", b'{"review":"Good quality"}\n{"review":"Bad quality"}\n')
    assert len(table.rows) == 2


def test_word_pdf_email_and_web_page():
    document = docx.Document()
    document.add_heading("Shift notes")
    document.add_paragraph("Lift not working on floor two")
    grid = document.add_table(rows=2, cols=2)
    for cell, text in zip(
        [c for r in grid.rows for c in r.cells], ["Name", "Comment", "Sam", "Wet floor near door"], strict=True
    ):
        cell.text = text
    out = io.BytesIO()
    document.save(out)
    tables = read_file("d.docx", out.getvalue())
    assert [t.rows[0].get("text") or t.rows[0]["Comment"] for t in tables] == [
        "Wet floor near door",
        "Lift not working on floor two",
    ]

    out = io.BytesIO()
    page = canvas.Canvas(out)
    page.drawString(50, 700, "- Refund still pending")
    page.drawString(50, 680, "- Parking was full")
    page.save()
    assert [r["text"] for r in read_file("e.pdf", out.getvalue())[0].rows] == ["Refund still pending", "Parking was full"]

    mail = b"From: Ana <ana@example.com>\r\nSubject: Late order\r\nDate: Mon, 28 Dec 2026 10:00:00 +0530\r\n\r\nStill waiting.\r\n\r\nOn Sun, Dec 27, 2026 Shop wrote:\r\n> Soon\r\n"
    [table] = read_file("f.eml", mail)
    entry = entries(table)[0]
    assert entry["text"] == "Late order. Still waiting."
    assert entry["reported_at"].isoformat() == "2026-12-28T04:30:00+00:00"

    [table] = read_file("g.html", b"<style>p{}</style><p>Too noisy</p><p>Tap is leaking</p>")
    assert [r["text"] for r in table.rows] == ["Too noisy", "Tap is leaking"]


def test_zip_reports_what_it_skipped():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("x/reviews.csv", "comment\nVery slow service here\n")
        archive.writestr("photo.jpg", "x")
        archive.writestr("__MACOSX/._reviews.csv", "x")
    [table] = read_file("h.zip", out.getvalue())
    assert len(table.rows) == 1
    assert "photo.jpg" in table.notes[0]


@pytest.mark.parametrize(
    ("name", "data"),
    [("a.exe", b"x"), ("a.csv", b"  "), ("a.xlsx", b"not excel"), ("a.json", b"{oops"), ("a.pdf", b"%PDF-1.4")],
)
def test_bad_files_give_a_plain_message(name, data):
    with pytest.raises(ReadError, match=name):
        read_file(name, data)


def test_chat_export_keeps_long_messages_together():
    text = "[27/12/26, 8:10:05 AM] Ravi (Hebbal): Freezer down\nsince last night\n[27/12/26, 9:00:00 AM] Asha: ok\n"
    table = read_text("chat.txt", text)
    first = entries(table)[0]
    assert first["text"] == "Freezer down\nsince last night"
    assert (first["author"], first["location"]) == ("Ravi", "Hebbal")
    assert first["reported_at"].isoformat() == "2026-12-27T02:40:05+00:00"


def test_paragraphs_lines_and_numbered_lists():
    assert len(read_text("t", "one thing\nmore of it\n\nsecond thing").rows) == 2
    assert len(read_text("t", "first line\nsecond line").rows) == 2
    assert [r["text"] for r in read_text("t", "1. late order\nby two days\n2. rude reply").rows] == [
        "late order by two days",
        "rude reply",
    ]


def test_ratings_are_put_on_one_scale():
    assert parse_rating("8/10") == 4
    assert parse_rating("★★☆☆☆") == 2
    assert parse_rating("4 stars") == 4
    assert parse_rating("great") is None
    table = Table(
        "t",
        ["score", "comment"],
        [{"score": "9", "comment": "Really good overall"}, {"score": "2", "comment": "Really bad overall"}],
    )
    assert [e["rating"] for e in entries(table)] == [4.5, 1.0]


def test_us_dates_are_detected_from_the_column():
    rows = [
        {"date": "01/02/2027", "comment": "Something went wrong"},
        {"date": "12/31/2026", "comment": "Something went wrong"},
    ]
    assert entries(Table("t", ["date", "comment"], rows))[0]["reported_at"].month == 1
    assert parse_date("01/02/2027").month == 1  # 1 February in India is 31 January 18:30 UTC
    assert parse_date("soon") is None
    assert parse_date("99999999999999999999") is None


def test_sample_files_are_read_and_mapped():
    for path in SAMPLES.iterdir():
        for table in read_file(path.name, path.read_bytes()):
            found = entries(table)
            assert all(e["text"] and e["reported_at"] and e["author"] for e in found), path.name
