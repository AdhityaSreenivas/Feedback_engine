"""Read bulk input in many formats and return plain tables.

Every reader returns a list of Table objects: named columns and rows of text values. Tabular files keep their
columns. Documents without columns (text, Word, PDF) become one row per entry in a "text" column.
"""

from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any

MAX_ROWS = 200_000
MAX_ZIP_FILES = 200
MAX_UNZIPPED = 200 * 1024 * 1024

FORMATS = {
    ".csv": "CSV", ".tsv": "TSV", ".xlsx": "Excel", ".xlsm": "Excel", ".xls": "Excel",
    ".json": "JSON", ".jsonl": "JSON lines", ".ndjson": "JSON lines", ".txt": "Text", ".md": "Text",
    ".log": "Text", ".docx": "Word", ".pdf": "PDF", ".eml": "Email", ".html": "Web page", ".htm": "Web page",
    ".zip": "ZIP",
}  # fmt: skip


class ReadError(ValueError):
    """A file could not be read. The message is shown to the user."""


@dataclass
class Table:
    name: str
    columns: list[str]
    rows: list[dict[str, Any]]
    kind: str = "table"
    notes: list[str] = field(default_factory=list)


def read_file(name: str, data: bytes) -> list[Table]:
    """Read one file. Raises ReadError with a plain explanation when it cannot be used."""
    suffix = PurePosixPath(name.replace("\\", "/")).suffix.lower()
    if suffix not in FORMATS:
        raise ReadError(f"{name}: this file type is not supported. Use one of: {', '.join(sorted(FORMATS))}.")
    if not data.strip():
        raise ReadError(f"{name}: the file is empty.")
    try:
        if suffix in (".csv", ".tsv"):
            tables = [_read_csv(name, decode(data), "\t" if suffix == ".tsv" else None)]
        elif suffix in (".xlsx", ".xlsm"):
            tables = _read_xlsx(name, data)
        elif suffix == ".xls":
            tables = _read_xls(name, data)
        elif suffix == ".json":
            tables = [_read_json(name, decode(data))]
        elif suffix in (".jsonl", ".ndjson"):
            tables = [_from_records(name, [json.loads(x) for x in decode(data).splitlines() if x.strip()])]
        elif suffix == ".docx":
            tables = _read_docx(name, data)
        elif suffix == ".pdf":
            tables = [_read_pdf(name, data)]
        elif suffix == ".eml":
            tables = [_read_email(name, data)]
        elif suffix in (".html", ".htm"):
            tables = [read_text(name, _strip_html(decode(data)))]
        elif suffix == ".zip":
            return _read_zip(name, data)
        else:
            tables = [read_text(name, decode(data))]
    except ReadError:
        raise
    except Exception as exc:
        raise ReadError(f"{name}: could not be read as {FORMATS[suffix]} ({type(exc).__name__}).") from exc
    tables = [t for t in tables if t.rows]
    if not tables:
        raise ReadError(f"{name}: no feedback was found inside.")
    for table in tables:
        if len(table.rows) > MAX_ROWS:
            raise ReadError(f"{table.name}: more than {MAX_ROWS:,} rows. Split it into smaller files.")
    return tables


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _from_grid(name: str, grid: list[list[Any]]) -> Table:
    """Build a table from raw rows, skipping title lines above the real header."""
    grid = [[_cell(c) for c in row] for row in grid]
    grid = [row for row in grid if any(row)]
    if not grid:
        return Table(name, [], [])
    width = max(sum(1 for c in row if c) for row in grid[:50])
    head = next((i for i, row in enumerate(grid[:10]) if sum(1 for c in row if c) >= max(1, width * 0.6)), 0)
    if width == 1:
        head = 0
    header = grid[head]
    if _looks_like_data(header):
        columns = [f"Column {i + 1}" for i in range(max(len(r) for r in grid))]
        body = grid[head:]
    else:
        columns, body = _unique(header), grid[head + 1 :]
    rows = []
    for row in body:
        item = {c: (row[i] if i < len(row) else "") for i, c in enumerate(columns)}
        if len(row) > len(columns):  # an unquoted comma in the last column
            item[columns[-1]] = ", ".join(x for x in row[len(columns) - 1 :] if x)
        if any(item.values()):
            rows.append(item)
    return Table(name, columns, rows)


def _looks_like_data(header: list[str]) -> bool:
    cells = [c for c in header if c]
    return any(len(c) > 60 or len(c.split()) > 8 for c in cells) or all(re.fullmatch(r"[\d.,:/ -]+", c) for c in cells)


def _unique(names: list[str]) -> list[str]:
    out: list[str] = []
    for i, raw in enumerate(names):
        base = raw or f"Column {i + 1}"
        name, n = base, 2
        while name in out:
            name, n = f"{base} ({n})", n + 1
        out.append(name)
    return out


def _read_csv(name: str, text: str, delimiter: str | None) -> Table:
    csv.field_size_limit(10_000_000)
    if delimiter is None:
        first = next((x for x in text.splitlines() if x.strip()), "")
        counts = {d: first.count(d) for d in ",;\t|"}
        delimiter = max(counts, key=counts.get) if any(counts.values()) else ","
    grid = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    return _from_grid(name, grid)


def _read_xlsx(name: str, data: bytes) -> list[Table]:
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheets = [(s.title, [list(r) for r in s.iter_rows(values_only=True)]) for s in book.worksheets]
    book.close()
    return _sheets(name, sheets)


def _read_xls(name: str, data: bytes) -> list[Table]:
    import xlrd

    book = xlrd.open_workbook(file_contents=data)
    sheets = []
    for sheet in book.sheets():
        grid = []
        for r in range(sheet.nrows):
            row = []
            for cell in sheet.row(r):
                is_date = cell.ctype == xlrd.XL_CELL_DATE
                row.append(xlrd.xldate_as_datetime(cell.value, book.datemode) if is_date else cell.value)
            grid.append(row)
        sheets.append((sheet.name, grid))
    return _sheets(name, sheets)


def _sheets(name: str, sheets: list[tuple[str, list]]) -> list[Table]:
    tables = [_from_grid(f"{name}, {title}" if len(sheets) > 1 else name, grid) for title, grid in sheets]
    return [t for t in tables if t.rows]


def _read_json(name: str, text: str) -> Table:
    try:
        return _from_records(name, _find_records(json.loads(text)))
    except json.JSONDecodeError as exc:
        raise ReadError(f"{name}: the JSON is not valid (line {exc.lineno}).") from exc


def _find_records(value: Any) -> list[Any]:
    """Find the longest list in the document, preferring objects; exports often wrap it in other keys."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        best: list[Any] = []
        best_rank = (False, 0)
        for child in value.values():
            if isinstance(child, (list, dict)):
                found = _find_records(child)
                objects = bool(found) and all(isinstance(x, dict) for x in found)
                texts = bool(found) and all(isinstance(x, str) for x in found)
                rank = (objects, len(found)) if objects or texts else (False, 0)
                if rank > best_rank:
                    best, best_rank = found, rank
        return best or [value]
    return [value]


def _from_records(name: str, records: list[Any]) -> Table:
    columns: dict[str, None] = {}
    rows = []
    for record in records:
        row = _flatten(record) if isinstance(record, dict) else {"text": _cell(record)}
        columns.update(dict.fromkeys(row))
        rows.append(row)
    return Table(name, list(columns), rows)


def _flatten(record: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in record.items():
        label = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(_flatten(value, f"{label}."))
        elif isinstance(value, list):
            out[label] = ", ".join(_cell(v) for v in value if not isinstance(v, (dict, list)))
        else:
            out[label] = _cell(value)
    return out


_BULLET = re.compile(r"^\s*(?:[-*•▪●–]|\(?\d{1,3}[.)])\s+")
_CHAT = re.compile(
    r"^\[?(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:[\s\u202f]*[APap][Mm])?)\]?\s*(?:-\s*)?([^:]{1,40}):\s(.*)$"
)


def read_text(name: str, text: str) -> Table:
    """Split free text into entries: chat export lines, bullets, blank-line paragraphs, or single lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u200e", "")
    lines = text.split("\n")
    filled = [x for x in lines if x.strip()]
    if not filled:
        return Table(name, ["text"], [], "text")

    chat = [_CHAT.match(x) for x in filled]
    if sum(1 for m in chat if m) >= max(2, len(filled) * 0.4):
        rows: list[dict[str, Any]] = []
        for line, match in zip(filled, chat, strict=True):
            if match:
                rows.append({"date": match[1].replace("\u202f", " "), "author": match[2].strip(), "text": match[3]})
            elif rows:
                rows[-1]["text"] += "\n" + line.strip()
        rows = [r for r in rows if r["text"].strip() and "<Media omitted>" not in r["text"]]
        return Table(name, ["date", "author", "text"], rows, "text", ["Read as a chat export, one entry per message."])

    if sum(1 for x in filled if _BULLET.match(x)) >= max(2, len(filled) * 0.4):
        entries: list[str] = []
        blank = True
        for line in lines:
            if not line.strip():
                blank = True
                continue
            if _BULLET.match(line) or not entries or blank:
                entries.append(_BULLET.sub("", line).strip())
            else:
                entries[-1] += " " + line.strip()
            blank = False
        note = "One entry per list item."
    elif re.search(r"\n\s*\n", text.strip()):
        entries = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text)]
        note = "One entry per paragraph."
    else:
        entries, note = [x.strip() for x in filled], "One entry per line."
    return Table(name, ["text"], [{"text": e} for e in entries if len(e) > 1], "text", [note])


def _read_docx(name: str, data: bytes) -> list[Table]:
    import docx

    document = docx.Document(io.BytesIO(data))
    tables = []
    for i, source in enumerate(document.tables, 1):
        table = _from_grid(f"{name}, table {i}", [[c.text for c in row.cells] for row in source.rows])
        if table.rows:
            tables.append(table)
    rows = [
        {"text": p.text.strip()}
        for p in document.paragraphs
        if p.text.strip() and not (p.style and p.style.name.startswith(("Heading", "Title", "Subtitle")))
    ]
    if rows:
        tables.append(Table(name, ["text"], rows, "text", ["One entry per paragraph. Headings are left out."]))
    return tables


def _read_pdf(name: str, data: bytes) -> Table:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ReadError(f"{name}: the PDF needs a password. Save a copy without one and try again.")
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n\n".join(p for p in pages if p)
    if not text:
        raise ReadError(f"{name}: this PDF has no readable text. It is probably a scan, which is not supported yet.")
    table = read_text(name, text)
    table.notes.append("PDFs lose their layout, so check how the entries were split.")
    return table


def _read_email(name: str, data: bytes) -> Table:
    message = email.message_from_bytes(data, policy=email.policy.default)
    body = message.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body and body.get_content_type() == "text/html":
        text = _strip_html(text)
    text = re.split(r"\n(?:On .{5,120} wrote:|-{2,} ?Original Message|From: .+\n(?:Sent|Date): )", "\n" + text)[0]
    lines = [x for x in text.splitlines() if not x.startswith(">")]
    row = {
        "subject": str(message["subject"] or ""),
        "text": "\n".join(lines).strip(),
        "author": str(message["from"] or ""),
        "date": str(message["date"] or ""),
        "channel": "Email",
    }
    return Table(name, list(row), [row] if row["text"] or row["subject"] else [], "text")


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3"):
            self.parts.append("\n\n" if tag != "br" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(re.sub(r"\s+", " ", data))


def _strip_html(text: str) -> str:
    parser = _TextOnly()
    parser.feed(text)
    return "".join(parser.parts).strip()


def _read_zip(name: str, data: bytes) -> list[Table]:
    tables: list[Table] = []
    problems: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = [
            m
            for m in archive.infolist()
            if not m.is_dir() and "__MACOSX" not in m.filename and not PurePosixPath(m.filename).name.startswith(".")
        ]
        if len(members) > MAX_ZIP_FILES or sum(m.file_size for m in members) > MAX_UNZIPPED:
            raise ReadError(f"{name}: the ZIP is too large (limit {MAX_ZIP_FILES} files, 200 MB unpacked).")
        for member in members:
            inner = PurePosixPath(member.filename).name
            if inner.lower().endswith(".zip"):
                problems.append(f"{inner}: ZIP files inside a ZIP are skipped.")
                continue
            try:
                with archive.open(member) as handle:  # never trust the size written in the archive
                    content = handle.read(MAX_UNZIPPED + 1)
                if len(content) > MAX_UNZIPPED:
                    raise ReadError(f"{inner}: too large.")
                tables.extend(read_file(inner, content))
            except ReadError as exc:
                problems.append(str(exc))
    if not tables:
        raise ReadError(f"{name}: nothing usable inside. " + " ".join(problems[:3]))
    tables[0].notes.extend(problems)
    return tables
