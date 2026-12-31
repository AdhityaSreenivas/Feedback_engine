"""Database tables and all reads and writes. Works with SQLite (default) and PostgreSQL."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    case,
    create_engine,
    event,
    func,
    or_,
    select,
)  # fmt: skip
from sqlalchemy.engine import Connection, Engine

from . import classify as c
from .settings import DEFAULTS, clean_settings

meta = MetaData()
imports = Table(
    "imports", meta,
    Column("id", Integer, primary_key=True), Column("name", Text), Column("created_at", String(20)),
    Column("who", String(80)), Column("status", String(12)), Column("total", Integer, default=0),
    Column("done", Integer, default=0), Column("added", Integer, default=0), Column("duplicates", Integer, default=0),
    Column("empty", Integer, default=0), Column("tasks", Integer, default=0), Column("error", Text, default=""),
)  # fmt: skip
feedback = Table(
    "feedback", meta,
    Column("id", Integer, primary_key=True), Column("import_id", Integer, index=True), Column("external_id", String(120)),
    Column("text", Text), Column("channel", String(60)), Column("author", String(120)), Column("location", String(120)),
    Column("rating", Float), Column("reported_at", String(20)), Column("created_at", String(20)),
    Column("kind", String(12), index=True), Column("category", String(40)), Column("priority", Integer),
    Column("score", Integer), Column("safety", Boolean), Column("reasons", Text),
    Column("fingerprint", String(64), unique=True), Column("task_id", Integer, index=True),
)  # fmt: skip
tasks = Table(
    "tasks", meta,
    Column("id", Integer, primary_key=True), Column("title", Text), Column("category", String(40)),
    Column("team", String(60), index=True), Column("location", String(120)), Column("location_key", String(120)),
    Column("priority", Integer), Column("priority_locked", Boolean, default=False), Column("score", Integer),
    Column("reasons", Text), Column("safety", Boolean, default=False), Column("status", String(12), index=True),
    Column("assignee", String(80), default=""), Column("due_at", String(20)), Column("planned_for", String(10)),
    Column("created_at", String(20)), Column("updated_at", String(20)), Column("resolved_at", String(20)),
    Column("resolution", Text, default=""), Column("reports", Integer, default=0),
    Column("last_report_at", String(20)), Column("words", Text, default="[]"),
    Index("ix_tasks_group", "category", "location_key", "status"),
)  # fmt: skip
events = Table(
    "events", meta,
    Column("id", Integer, primary_key=True), Column("task_id", Integer, index=True), Column("at", String(20)),
    Column("who", String(80)), Column("kind", String(20)), Column("detail", Text),
)  # fmt: skip
settings = Table("settings", meta, Column("key", String(40), primary_key=True), Column("value", Text))

OPEN = ("new", "in_progress", "waiting")
CLOSED = ("resolved", "dismissed")
STATUS_LABELS = {
    "new": "New", "in_progress": "In progress", "waiting": "Waiting", "resolved": "Resolved", "dismissed": "Dismissed"
}  # fmt: skip


class NotFound(LookupError):
    pass


class Invalid(ValueError):
    """The request can't be carried out. The message is shown to the user."""


def now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def stamp(value: datetime | None) -> str | None:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


def parse(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def connect(url: str | None = None) -> Engine:
    url = url or os.environ.get("DATABASE_URL") or "sqlite:///feedback_engine.sqlite"
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    engine = create_engine(url, pool_pre_ping=True, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _pragmas(connection: Any, _: Any) -> None:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")

    meta.create_all(engine)
    return engine


class Store:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.lock = threading.RLock()  # one writer at a time keeps grouping consistent
        with engine.begin() as db:  # an import cut off by a restart can't finish by itself
            db.execute(
                imports.update()
                .where(imports.c.status == "running")
                .values(status="failed", error="The app restarted. Import the file again; rows already added are skipped.")
            )

    # settings -----------------------------------------------------------------------------------------------------

    def get_settings(self) -> dict[str, Any]:
        with self.engine.connect() as db:
            saved = {k: json.loads(v) for k, v in db.execute(select(settings)).all()}
        return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}

    def save_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        try:
            values = clean_settings({**self.get_settings(), **changes})
        except ValueError as exc:
            raise Invalid(str(exc)) from exc
        with self.lock, self.engine.begin() as db:
            db.execute(settings.delete())
            db.execute(settings.insert(), [{"key": k, "value": json.dumps(v)} for k, v in values.items()])
        return values

    # importing ----------------------------------------------------------------------------------------------------

    def start_import(self, name: str, total: int, who: str = "") -> int:
        with self.lock, self.engine.begin() as db:
            row = {"name": name[:300], "created_at": stamp(now()), "who": who, "status": "running", "total": total}
            return db.execute(imports.insert().values(**row)).inserted_primary_key[0]

    def run_import(self, import_id: int, entries: list[dict[str, Any]], batch: int = 500) -> dict[str, Any]:
        """Classify and save entries in batches. A failed batch keeps what was saved before it."""
        counts = {"done": 0, "added": 0, "duplicates": 0, "empty": 0, "tasks": 0}
        seen: dict[str, int] = {}
        try:
            for start in range(0, len(entries), batch):
                with self.lock, self.engine.begin() as db:
                    part = self._add_batch(db, import_id, entries[start : start + batch], seen)
                    for key, value in part.items():
                        counts[key] += value
                    db.execute(imports.update().where(imports.c.id == import_id).values(**counts))
            final = {"status": "done"}
        except Exception as exc:
            final = {"status": "failed", "error": f"Stopped after {counts['done']} rows ({type(exc).__name__})."}
        with self.lock, self.engine.begin() as db:
            db.execute(imports.update().where(imports.c.id == import_id).values(**final))
        return self.get_import(import_id)

    def _add_batch(self, db: Connection, import_id: int, entries: list[dict], seen: dict[str, int]) -> dict[str, int]:
        config = self.get_settings()
        moment = now()
        counts = {"done": len(entries), "added": 0, "duplicates": 0, "empty": 0, "tasks": 0}
        fresh: dict[str, dict[str, Any]] = {}
        for entry in entries:
            if not entry["text"].strip():
                counts["empty"] += 1
                continue
            mark = _fingerprint(entry, seen)
            if mark in fresh:
                counts["duplicates"] += 1
            else:
                fresh[mark] = entry
        known = set(db.execute(select(feedback.c.fingerprint).where(feedback.c.fingerprint.in_(list(fresh)))).scalars())
        for mark, entry in fresh.items():
            if mark in known:
                counts["duplicates"] += 1
                continue
            result = c.classify(entry["text"], entry.get("rating"))
            row = {
                "import_id": import_id, "external_id": entry.get("external_id", ""), "text": entry["text"],
                "channel": entry.get("channel", ""), "author": entry.get("author", ""),
                "location": entry.get("location", ""), "rating": entry.get("rating"),
                "reported_at": stamp(entry.get("reported_at")) or stamp(moment), "created_at": stamp(moment),
                "kind": result.kind, "category": result.category, "priority": result.priority, "score": result.score,
                "safety": result.safety, "reasons": json.dumps(result.reasons), "fingerprint": mark, "task_id": None,
            }  # fmt: skip
            if result.needs_task:
                row["task_id"], created = self._file_under_task(db, row, bool(entry.get("closed")), moment, config)
                counts["tasks"] += created
            db.execute(feedback.insert().values(**row))
            counts["added"] += 1
        return counts

    def _file_under_task(
        self, db: Connection, row: dict[str, Any], closed: bool, moment: datetime, config: dict[str, Any]
    ) -> tuple[int, int]:
        """Join an existing task about the same thing, reopen a recently resolved one, or create a new task."""
        words = c.tokens(row["text"])
        place = _key(row["location"])
        same = select(tasks).where(tasks.c.category == row["category"], tasks.c.location_key == place)
        if closed:
            candidates = db.execute(same.where(tasks.c.status == "resolved").order_by(tasks.c.id.desc()).limit(200))
        else:
            recent = stamp(moment - timedelta(days=config["reopen_days"]))
            candidates = db.execute(
                same.where(or_(tasks.c.status.in_(OPEN), (tasks.c.status == "resolved") & (tasks.c.resolved_at >= recent)))
                .order_by(tasks.c.id.desc())
                .limit(200)
            )
        best, best_score = None, 0.0
        for task in candidates.mappings():
            score = _similarity(words, set(json.loads(task["words"])))
            if score > best_score:
                best, best_score = task, score
        if best is not None and best_score >= 0.5:
            self._add_report(db, best, row, words, closed, moment, config)
            return best["id"], 0

        info = c.categories()[row["category"]]
        due = moment + timedelta(hours=config["due_hours"][str(row["priority"])])
        values = {
            "title": c.make_title(row["text"]), "category": row["category"], "team": info["team"],
            "location": row["location"], "location_key": place, "priority": row["priority"], "priority_locked": False,
            "score": row["score"], "reasons": row["reasons"], "safety": row["safety"],
            "status": "resolved" if closed else "new", "assignee": "", "due_at": stamp(due), "planned_for": None,
            "created_at": stamp(moment), "updated_at": stamp(moment), "resolved_at": stamp(moment) if closed else None,
            "resolution": "Already closed in the imported file." if closed else "", "reports": 1,
            "last_report_at": row["reported_at"], "words": json.dumps(_kept(words)),
        }  # fmt: skip
        task_id = db.execute(tasks.insert().values(**values)).inserted_primary_key[0]
        _log(db, task_id, "", "created", "Created from feedback", moment)
        return task_id, 1

    def _add_report(
        self, db: Connection, task: Any, row: dict, words: set[str], closed: bool, moment: datetime, config: dict
    ) -> None:
        reports = task["reports"] + 1
        reasons = json.loads(task["reasons"])
        values: dict[str, Any] = {
            "reports": reports,
            "updated_at": stamp(moment),
            "last_report_at": max(task["last_report_at"], row["reported_at"]),
            "safety": bool(task["safety"] or row["safety"]),
            "words": json.dumps(_kept(set(json.loads(task["words"])), words)),
        }
        base = max(_base_score(task["score"], task["reports"]), row["score"])
        if row["score"] > _base_score(task["score"], task["reports"]):
            reasons = json.loads(row["reasons"])
        reasons = [r for r in reasons if not r.endswith("reports of the same thing")]
        bonus = _repeat_bonus(reports)
        score = base if base >= 80 else min(79, base + bonus)  # volume alone can't make something urgent
        if bonus:
            reasons.append(f"{reports} reports of the same thing")
        values.update(score=score, reasons=json.dumps(reasons))
        priority = c.priority_for(score)
        if priority < task["priority"] and not task["priority_locked"] and not closed:
            values["priority"] = priority
            values["due_at"] = min(task["due_at"], stamp(moment + timedelta(hours=config["due_hours"][str(priority)])))
            _log(db, task["id"], "", "priority", f"Raised to {c.PRIORITIES[priority]} by new reports", moment)
        if task["status"] == "resolved" and not closed:
            level = values.get("priority", task["priority"])
            values.update(status="new", resolved_at=None, planned_for=None)
            values["due_at"] = stamp(moment + timedelta(hours=config["due_hours"][str(level)]))
            _log(db, task["id"], "", "reopened", "Reopened: it was reported again after being resolved", moment)
        db.execute(tasks.update().where(tasks.c.id == task["id"]).values(**values))

    def get_import(self, import_id: int) -> dict[str, Any]:
        with self.engine.connect() as db:
            row = db.execute(select(imports).where(imports.c.id == import_id)).mappings().first()
        if row is None:
            raise NotFound("That import does not exist.")
        return dict(row)

    def list_imports(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(select(imports).order_by(imports.c.id.desc()).limit(limit)).mappings()]

    # tasks --------------------------------------------------------------------------------------------------------

    def list_tasks(
        self, status: str = "open", team: str = "", priority: int = 0, search: str = "", limit: int = 100, offset: int = 0
    ) -> dict[str, Any]:
        moment = stamp(now())
        where = []
        if status == "open":
            where.append(tasks.c.status.in_(OPEN))
        elif status == "overdue":
            where += [tasks.c.status.in_(OPEN), tasks.c.due_at < moment]
        elif status == "closed":
            where.append(tasks.c.status.in_(CLOSED))
        elif status in STATUS_LABELS:
            where.append(tasks.c.status == status)
        if team:
            where.append(tasks.c.team == team)
        if priority:
            where.append(tasks.c.priority == priority)
        if search:
            like = "%" + search.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
            number = search.lstrip("#")
            match = [tasks.c[k].ilike(like, escape="\\") for k in ("title", "location", "assignee")]
            if number.isdigit() and len(number) < 10:
                match.append(tasks.c.id == int(number))
            where.append(or_(*match))
        if status in ("closed", *CLOSED):
            order = [tasks.c.resolved_at.desc(), tasks.c.id.desc()]
        else:
            order = [
                case((tasks.c.status.in_(CLOSED), 1), else_=0),
                tasks.c.priority,
                tasks.c.due_at,
                tasks.c.score.desc(),
                tasks.c.id,
            ]
        with self.engine.connect() as db:
            total = db.execute(select(func.count()).select_from(tasks).where(*where)).scalar_one()
            rows = db.execute(select(tasks).where(*where).order_by(*order).limit(limit).offset(offset)).mappings()
            return {"total": total, "tasks": [_task(r, moment) for r in rows]}

    def get_task(self, task_id: int) -> dict[str, Any]:
        with self.engine.connect() as db:
            row = db.execute(select(tasks).where(tasks.c.id == task_id)).mappings().first()
            if row is None:
                raise NotFound("That task does not exist.")
            task = _task(row, stamp(now()))
            reports = db.execute(
                select(feedback).where(feedback.c.task_id == task_id).order_by(feedback.c.reported_at.desc()).limit(100)
            )
            task["feedback"] = [_entry(r) for r in reports.mappings()]
            log = db.execute(select(events).where(events.c.task_id == task_id).order_by(events.c.id.desc()))
            task["history"] = [dict(r) for r in log.mappings()]
        return task

    def update_task(self, task_id: int, changes: dict[str, Any], who: str = "") -> dict[str, Any]:
        config, moment = self.get_settings(), now()
        with self.lock, self.engine.begin() as db:
            task = db.execute(select(tasks).where(tasks.c.id == task_id)).mappings().first()
            if task is None:
                raise NotFound("That task does not exist.")
            values: dict[str, Any] = {}
            note = str(changes.get("note") or "").strip()
            if "status" in changes and changes["status"] != task["status"]:
                status = changes["status"]
                if status not in STATUS_LABELS:
                    raise Invalid("Unknown status.")
                if status in CLOSED and not note:
                    word = "what was done" if status == "resolved" else "why no action is needed"
                    raise Invalid(f"Add a short note saying {word}.")
                values["status"] = status
                values["resolved_at"] = stamp(moment) if status in CLOSED else None
                values["resolution"] = note if status in CLOSED else ""
                _log(db, task_id, who, "status", f"{STATUS_LABELS[status]}{': ' + note if note else ''}", moment)
                note = ""
            if "priority" in changes and changes["priority"] != task["priority"]:
                level = changes["priority"]
                if level not in c.PRIORITIES:
                    raise Invalid("Priority must be 1 to 4.")
                due = parse(task["created_at"]) + timedelta(hours=config["due_hours"][str(level)])
                values.update(priority=level, priority_locked=True, due_at=stamp(max(due, moment)))
                _log(db, task_id, who, "priority", f"Priority set to {c.PRIORITIES[level]}", moment)
            if "team" in changes and changes["team"] != task["team"]:
                if changes["team"] not in c.teams():
                    raise Invalid("Unknown team.")
                values.update(team=changes["team"], planned_for=None)
                _log(db, task_id, who, "team", f"Moved to {changes['team']}", moment)
            if "assignee" in changes and str(changes["assignee"]).strip() != task["assignee"]:
                values["assignee"] = str(changes["assignee"]).strip()[:80]
                _log(db, task_id, who, "assignee", f"Assigned to {values['assignee'] or 'nobody'}", moment)
            if "due_at" in changes and changes["due_at"]:
                try:
                    due = datetime.fromisoformat(str(changes["due_at"]).replace("Z", "+00:00"))
                except ValueError as exc:
                    raise Invalid("That due date isn't valid.") from exc
                if due.tzinfo is None:
                    raise Invalid("The due date needs a time zone.")
                if stamp(due) != task["due_at"]:
                    values["due_at"] = stamp(due)
                    _log(db, task_id, who, "due", f"Due time changed to {stamp(due)}", moment)
            if "planned_for" in changes and (changes["planned_for"] or None) != task["planned_for"]:
                day = changes["planned_for"] or None
                if day:
                    try:
                        datetime.strptime(day, "%Y-%m-%d")
                    except ValueError as exc:
                        raise Invalid("That day isn't valid.") from exc
                values["planned_for"] = day
                _log(db, task_id, who, "planned", f"Planned for {day}" if day else "Back to automatic planning", moment)
            if note:
                _log(db, task_id, who, "note", note[:2000], moment)
            values["updated_at"] = stamp(moment)
            db.execute(tasks.update().where(tasks.c.id == task_id).values(**values))
        return self.get_task(task_id)

    # feedback -----------------------------------------------------------------------------------------------------

    def list_feedback(self, kind: str = "", search: str = "", limit: int = 50, offset: int = 0) -> dict[str, Any]:
        where = []
        if kind:
            where.append(feedback.c.kind == kind)
        if search:
            like = "%" + search.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
            where.append(or_(*(feedback.c[k].ilike(like, escape="\\") for k in ("text", "location", "channel"))))
        with self.engine.connect() as db:
            total = db.execute(select(func.count()).select_from(feedback).where(*where)).scalar_one()
            query = select(feedback).where(*where).order_by(feedback.c.reported_at.desc(), feedback.c.id.desc())
            rows = [_entry(r) for r in db.execute(query.limit(limit).offset(offset)).mappings()]
        for row in rows:
            row["text"] = c.mask(row["text"])
        return {"total": total, "feedback": rows}

    def task_from_feedback(self, feedback_id: int, category: str | None, priority: int, who: str = "") -> dict[str, Any]:
        """Give one report its own task: for unclear entries, or to split a report grouped by mistake."""
        config, moment = self.get_settings(), now()
        with self.lock, self.engine.begin() as db:
            row = db.execute(select(feedback).where(feedback.c.id == feedback_id)).mappings().first()
            if row is None:
                raise NotFound("That feedback does not exist.")
            category = category or row["category"]
            if category not in c.categories() or priority not in c.PRIORITIES:
                raise Invalid("Choose a category and a priority.")
            old = row["task_id"]
            if old:
                count = db.execute(select(func.count()).select_from(feedback).where(feedback.c.task_id == old)).scalar_one()
                if count < 2:
                    raise Invalid("This report already has its own task.")
                db.execute(tasks.update().where(tasks.c.id == old).values(reports=count - 1, updated_at=stamp(moment)))
                _log(db, old, who, "split", "One report was moved to its own task", moment)
            due = moment + timedelta(hours=config["due_hours"][str(priority)])
            values = {
                "title": c.make_title(row["text"]), "category": category, "team": c.categories()[category]["team"],
                "location": row["location"], "location_key": _key(row["location"]), "priority": priority,
                "priority_locked": True, "score": row["score"], "reasons": json.dumps(["Set by a person"]),
                "safety": row["safety"], "status": "new", "due_at": stamp(due), "created_at": stamp(moment),
                "updated_at": stamp(moment), "reports": 1, "last_report_at": row["reported_at"], "assignee": "",
                "resolution": "", "words": json.dumps(_kept(c.tokens(row["text"]))),
            }  # fmt: skip
            task_id = db.execute(tasks.insert().values(**values)).inserted_primary_key[0]
            kind = "problem" if row["kind"] in ("unclear", "praise") else row["kind"]
            db.execute(
                feedback.update()
                .where(feedback.c.id == feedback_id)
                .values(task_id=task_id, kind=kind, category=category, priority=priority)
            )
            _log(db, task_id, who, "created", "Created by hand from feedback", moment)
        return self.get_task(task_id)

    # overview -----------------------------------------------------------------------------------------------------

    def summary(self) -> dict[str, Any]:
        moment = now()
        week, before = stamp(moment - timedelta(days=7)), stamp(moment - timedelta(days=35))
        with self.engine.connect() as db:
            count = lambda *w: db.execute(select(func.count()).select_from(tasks).where(*w)).scalar_one()  # noqa: E731
            is_open = tasks.c.status.in_(OPEN)
            group = lambda col, *w: dict(  # noqa: E731
                (row[0], row[1]) for row in db.execute(select(col, func.count()).where(*w).group_by(col))
            )
            closed = db.execute(
                select(tasks.c.created_at, tasks.c.resolved_at, tasks.c.due_at).where(
                    tasks.c.status == "resolved", tasks.c.resolved_at >= stamp(moment - timedelta(days=30)),
                    tasks.c.resolution != "Already closed in the imported file.",
                )
            ).all()  # fmt: skip
            rising = db.execute(
                select(
                    feedback.c.category, feedback.c.location,
                    func.sum(case((feedback.c.reported_at >= week, 1), else_=0)),
                    func.sum(case((feedback.c.reported_at < week, 1), else_=0)),
                )
                .where(
                    feedback.c.kind == "problem", feedback.c.reported_at >= before,
                    feedback.c.reported_at <= stamp(moment + timedelta(days=1)),
                )
                .group_by(feedback.c.category, feedback.c.location)
            ).all()  # fmt: skip
            hours = sorted((parse(r[1]) - parse(r[0])).total_seconds() / 3600 for r in closed)
            open_by_category = group(tasks.c.category, is_open)
            return {
                "open": count(is_open),
                "overdue": count(is_open, tasks.c.due_at < stamp(moment)),
                "unassigned": count(is_open, tasks.c.assignee == ""),
                "resolved_30_days": len(closed),
                "resolved_on_time": sum(1 for r in closed if r[1] <= r[2]),
                "typical_hours": round(hours[len(hours) // 2], 1) if hours else None,
                "by_priority": {str(k): v for k, v in group(tasks.c.priority, is_open).items()},
                "by_team": group(tasks.c.team, is_open),
                "by_status": group(tasks.c.status),
                "by_category": {c.categories().get(k, {"label": k})["label"]: v for k, v in open_by_category.items()},
                "feedback": db.execute(select(func.count()).select_from(feedback)).scalar_one(),
                "by_kind": group(feedback.c.kind),
                "rising": _rising(rising),
            }

    def open_for_plan(self) -> list[dict[str, Any]]:
        with self.engine.connect() as db:
            order = (tasks.c.priority, tasks.c.due_at, tasks.c.score.desc(), tasks.c.id)
            rows = db.execute(select(tasks).where(tasks.c.status.in_(OPEN)).order_by(*order)).mappings()
            moment = stamp(now())
            return [_task(r, moment) for r in rows]

    def clear(self) -> None:
        with self.lock, self.engine.begin() as db:
            for table in (events, feedback, tasks, imports):
                db.execute(table.delete())


def _log(db: Connection, task_id: int, who: str, kind: str, detail: str, moment: datetime) -> None:
    db.execute(events.insert().values(task_id=task_id, at=stamp(moment), who=who[:80], kind=kind, detail=detail))


def _key(location: str) -> str:
    return " ".join(location.lower().split())


def _fingerprint(entry: dict[str, Any], seen: dict[str, int]) -> str:
    """Identify a report so importing a file twice adds nothing.

    Entries with a reference, person or date are matched on those. Bare identical lines ("Bad service") may be
    different people, so the nth copy in one import only matches the nth copy of an earlier import.
    """
    parts = [
        entry.get("external_id", ""),
        " ".join(entry["text"].lower().split()),
        _key(entry.get("location", "")),
        entry.get("author", "").lower(),
        stamp(entry.get("reported_at")) or "",
    ]
    mark = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
    if not (parts[0] or parts[3] or parts[4]):
        seen[mark] = seen.get(mark, 0) + 1
        if seen[mark] > 1:
            mark = hashlib.sha256(f"{mark}#{seen[mark]}".encode()).hexdigest()
    return mark


def _kept(words: set[str], more: set[str] = frozenset()) -> list[str]:
    """Words saved for matching later reports. Numbered things come first so they are never cut off."""
    first = sorted(words, key=lambda w: ("#" not in w, w))
    return list(dict.fromkeys([*first, *sorted(more, key=lambda w: ("#" not in w, w))]))[:60]


def _similarity(a: set[str], b: set[str]) -> float:
    """Share of the shorter report's words that also appear in the other one."""
    if not a or not b:
        return 1.0 if a == b else 0.0
    if c.names_differ(a, b):
        return 0.0
    a, b = ({w for w in words if "#" not in w} for words in (a, b))
    if not a or not b:
        return 0.0
    shared = len(a & b)
    return shared / min(len(a), len(b)) if shared >= 2 or min(len(a), len(b)) == 1 else 0.0


def _repeat_bonus(reports: int) -> int:
    return 24 if reports >= 25 else 16 if reports >= 10 else 8 if reports >= 3 else 0


def _base_score(score: int, reports: int) -> int:
    return score if score >= 80 else score - _repeat_bonus(reports)


def _rising(rows: list[Any]) -> list[dict[str, Any]]:
    """Problems reported clearly more often this week than in the four weeks before (Poisson, 1 in 100)."""
    from math import exp

    out = []
    for category, location, this_week, earlier in rows:
        this_week, earlier = int(this_week or 0), int(earlier or 0)
        expected = max(earlier / 4, 0.5)
        if this_week < 3 or expected > 500:
            continue
        term = total = exp(-expected)
        for k in range(1, this_week):
            term *= expected / k
            total += term
        if 1 - total < 0.01:
            label = c.categories().get(category, {"label": category})["label"]
            out.append({"category": label, "location": location, "this_week": this_week, "usual": round(earlier / 4, 1)})
    return sorted(out, key=lambda r: r["usual"] - r["this_week"])[:8]


def _task(row: Any, moment: str) -> dict[str, Any]:
    task = {k: v for k, v in dict(row).items() if k not in ("words", "location_key")}
    task["reasons"] = json.loads(task["reasons"] or "[]")
    task["category_label"] = c.categories().get(task["category"], {"label": task["category"]})["label"]
    task["overdue"] = task["status"] in OPEN and task["due_at"] < moment
    return task


def _entry(row: Any) -> dict[str, Any]:
    entry = {k: v for k, v in dict(row).items() if k != "fingerprint"}
    entry["reasons"] = json.loads(entry["reasons"] or "[]")
    entry["category_label"] = c.categories().get(entry["category"], {"label": entry["category"]})["label"]
    return entry
