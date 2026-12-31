"""Work out which column holds what, and turn table rows into feedback entries."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from dateutil import parser as dates

from .readers import Table

FIELDS = {
    "text": "Feedback text",
    "subject": "Title or subject",
    "date": "Date",
    "rating": "Rating",
    "location": "Location or branch",
    "channel": "Source",
    "author": "Person",
    "status": "Status",
    "id": "Reference number",
}

_HINTS: dict[str, list[str]] = {
    "text": ["text", "feedback", "comment", "comments", "review", "review text", "review body", "message", "body",
             "description", "complaint", "note", "notes", "staff note", "remarks", "content", "details", "transcript",
             "issue", "what happened", "customer comment", "verbatim", "raw text", "answer", "response"],
    "subject": ["subject", "title", "heading", "review title", "summary", "topic"],
    "date": ["date", "created at", "created", "timestamp", "time", "datetime", "submitted at", "reported at",
             "review date", "received", "date created", "posted at", "at"],
    "rating": ["rating", "stars", "star rating", "score", "nps", "csat", "review rating"],
    "location": ["location", "store", "store id", "store name", "branch", "site", "outlet", "city", "shop", "region",
                 "restaurant", "place", "store code"],
    "channel": ["channel", "source", "platform", "medium", "type", "feedback type", "origin", "source channel"],
    "author": ["author", "customer", "customer name", "name", "user", "username", "reviewer", "from", "employee",
               "staff", "staff name", "sender", "reported by", "email", "agent"],
    "status": ["status", "state", "resolution status", "ticket status", "resolved"],
    "id": ["id", "ticket", "ticket id", "ticket no", "reference", "ref", "review id", "feedback id", "case id",
           "case number", "record id", "number", "key"],
}  # fmt: skip

_CLOSED = {"resolved", "closed", "done", "fixed", "completed", "complete", "yes", "true", "solved"}


def _clean(name: str) -> str:
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name.split(".")[-1])
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def guess_mapping(table: Table) -> dict[str, str]:
    """Best guess of field -> column, from the column names first and the values second."""
    names = {c: _clean(c) for c in table.columns}
    sample = table.rows[:200]
    mapping: dict[str, str] = {}
    for field in ("id", "date", "rating", "status", "location", "channel", "author", "subject", "text"):
        for hint in _HINTS[field]:
            match = next((c for c, n in names.items() if n == hint and c not in mapping.values()), None)
            if match and _fits(field, [r.get(match, "") for r in sample]):
                mapping[field] = match
                break
    # The feedback text matters most: if no name matched, take the column with the longest writing.
    if "text" not in mapping:
        free = [c for c in table.columns if c not in mapping.values()] or [mapping[k] for k in ("subject",) if k in mapping]
        lengths = {c: sum(len(str(r.get(c, ""))) for r in sample) / max(1, len(sample)) for c in free}
        if lengths:
            best = max(lengths, key=lengths.get)
            if lengths[best] >= 8:
                mapping = {k: v for k, v in mapping.items() if v != best}
                mapping["text"] = best
    return mapping


def _fits(field: str, values: list[Any]) -> bool:
    filled = [str(v) for v in values if str(v).strip()]
    if not filled:
        return False
    if field == "rating":
        return sum(1 for v in filled if parse_rating(v) is not None) >= len(filled) * 0.7
    if field == "date":
        return sum(1 for v in filled[:30] if parse_date(v) is not None) >= min(len(filled), 30) * 0.6
    if field == "text":
        return sum(len(v) for v in filled) / len(filled) >= 8
    if field in ("status", "channel"):
        return sum(len(v) for v in filled) / len(filled) <= 40
    return True


def parse_rating(value: Any) -> float | None:
    """Return a rating on a 1 to 5 scale. "8/10" is rescaled; a bare number above 5 is handled per column."""
    text = str(value).strip()
    if text and set(text) <= {"★", "⭐", "☆", "\ufe0f"}:
        return float(text.count("★") + text.count("⭐"))
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(?:/|out of)?\s*(\d+)?(?:\s*stars?)?$", text, re.I)
    if not match:
        return None
    number, top = float(match[1]), float(match[2]) if match[2] else None
    if top and top > 0:
        return round(number / top * 5, 1) if number <= top else None
    return number if number <= 100 else None


def rating_scale(values: list[Any]) -> float:
    """Guess the top of the scale from the largest rating in the column: 5, 10 or 100."""
    top = max((r for v in values if (r := parse_rating(v)) is not None), default=5)
    return 5 if top <= 5 else 10 if top <= 10 else 100


def parse_date(value: Any, zone: str = "Asia/Kolkata", day_first: bool = True) -> datetime | None:
    text = str(value).strip()
    if not text or len(text) < 6 and not text.isdigit():
        return None
    try:
        if re.fullmatch(r"\d{10}(\.\d+)?|\d{13}", text):
            return datetime.fromtimestamp(float(text) / (1000 if len(text) == 13 else 1), UTC)
        if text.isdigit() and len(text) != 8:
            return None
        iso = re.match(r"\d{4}-\d{1,2}-\d{1,2}", text)
        parsed = dates.parse(text, dayfirst=day_first and not iso)
    except (ValueError, OverflowError, OSError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(zone))
    parsed = parsed.astimezone(UTC)
    return parsed if 1990 <= parsed.year <= 2100 else None


def column_day_first(values: list[Any]) -> bool:
    """Day first (31/12) unless the column proves it is month first (12/31)."""
    for value in values:
        match = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", str(value))
        if match and int(match[2]) > 12 and int(match[1]) <= 12:
            return False
    return True


def to_entries(table: Table, mapping: dict[str, str], defaults: dict[str, str], zone: str) -> list[dict[str, Any]]:
    """Apply a mapping. Rows without any text come back with empty text so the caller can count them."""
    get = lambda row, field: str(row.get(mapping[field], "") or "").strip() if mapping.get(field) else ""  # noqa: E731
    scale = rating_scale([r.get(mapping["rating"]) for r in table.rows]) if mapping.get("rating") else 5
    day_first = column_day_first([r.get(mapping["date"]) for r in table.rows]) if mapping.get("date") else True
    entries = []
    for row in table.rows:
        text, subject = get(row, "text"), get(row, "subject")
        if subject and mapping.get("subject") != mapping.get("text") and subject.lower() not in text.lower():
            text = f"{subject}. {text}" if text else subject
        author, place = get(row, "author"), get(row, "location")
        named = re.fullmatch(r"(.+?)\s*\((.+)\)", author) if table.kind == "text" and not place else None
        if named:  # chat names such as "Ravi (Jayanagar)"
            author, place = named[1], named[2]
        rating = parse_rating(get(row, "rating")) if mapping.get("rating") else None
        if rating is not None and scale > 5:
            rating = round(rating / scale * 5, 1)
        reported = parse_date(get(row, "date"), zone, day_first) if mapping.get("date") else None
        entries.append(
            {
                "text": text[:20_000],
                "rating": rating,
                "reported_at": reported,
                "location": (place or defaults.get("location", ""))[:120],
                "channel": (get(row, "channel") or defaults.get("channel", ""))[:60],
                "author": (author or defaults.get("author", ""))[:120],
                "closed": get(row, "status").lower() in _CLOSED,
                "external_id": get(row, "id")[:120],
            }
        )
    return entries
