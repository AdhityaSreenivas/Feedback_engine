"""Web server: the JSON API and the app's pages."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, classify, mapping, readers
from .schedule import build_plan
from .store import STATUS_LABELS, Invalid, NotFound, Store, connect, now

WEB = Path(__file__).parent / "web"
MAX_UPLOAD = 50 * 1024 * 1024
STAGED_FOR = 3600


class Mapped(BaseModel):
    table: str
    include: bool = True
    mapping: dict[str, str] = Field(default_factory=dict)
    channel: str = ""
    location: str = ""


class ImportRequest(BaseModel):
    tables: list[Mapped]


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)
    one_entry: bool = False


class Entry(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    rating: float | None = Field(default=None, ge=0, le=5)
    location: str = Field(default="", max_length=120)
    channel: str = Field(default="API", max_length=60)
    author: str = Field(default="", max_length=120)
    id: str = Field(default="", max_length=120)
    date: str = ""


class TaskChange(BaseModel):
    status: str | None = None
    priority: int | None = None
    team: str | None = None
    assignee: str | None = None
    due_at: str | None = None
    planned_for: str | None = None
    note: str | None = Field(default=None, max_length=2000)


class NewTask(BaseModel):
    category: str | None = None
    priority: int = 3


class Password(BaseModel):
    password: str


class Staging:
    """Parsed uploads waiting for the user to confirm the columns. Kept in memory for an hour."""

    def __init__(self) -> None:
        self.items: dict[str, tuple[float, readers.Table]] = {}
        self.lock = threading.Lock()

    def add(self, table: readers.Table) -> str:
        with self.lock:
            cutoff = time.time() - STAGED_FOR
            self.items = {k: v for k, v in self.items.items() if v[0] > cutoff}
            while self.items and sum(len(t.rows) for _, t in self.items.values()) + len(table.rows) > 400_000:
                self.items.pop(min(self.items, key=lambda k: self.items[k][0]))
            key = secrets.token_urlsafe(12)
            self.items[key] = (time.time(), table)
            return key

    def get(self, key: str) -> readers.Table:
        with self.lock:
            if key not in self.items:
                raise Invalid("This upload has expired. Choose the file again.")
            return self.items[key][1]

    def drop(self, key: str) -> None:
        with self.lock:
            self.items.pop(key, None)


def create_app(database_url: str | None = None, password: str | None = None) -> FastAPI:
    password = password if password is not None else os.environ.get("APP_PASSWORD", "")
    if os.environ.get("RENDER") and not password:
        raise RuntimeError("Set APP_PASSWORD: this app holds customer feedback and must not be open to the internet.")
    store = Store(connect(database_url))
    staging = Staging()
    # The cookie is derived from the password, so changing the password signs everyone out.
    token = hmac.new(password.encode(), b"feedback-engine-session-v1", hashlib.sha256).hexdigest() if password else ""
    failures: list[float] = []

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        store.engine.dispose()

    app = FastAPI(title="Feedback Engine", version=__version__, lifespan=lifespan)
    app.state.store = store

    def signed_in(request: Request) -> bool:
        if not password:
            return True
        header = request.headers.get("authorization", "")
        if header.startswith("Bearer ") and hmac.compare_digest(header[7:].encode(), password.encode()):
            return True
        return hmac.compare_digest(request.cookies.get("fe_session", "").encode(), token.encode())

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        path = request.url.path
        is_open = path in ("/login", "/api/login", "/health") or path.startswith("/static/")
        if not is_open and not signed_in(request):
            if path == "/":
                return RedirectResponse("/login", 303)
            return JSONResponse({"error": "Sign in first."}, 401)
        # Other sites must not be able to post using a visitor's cookie.
        if request.method not in ("GET", "HEAD") and request.headers.get("sec-fetch-site", "same-origin") not in (
            "same-origin",
            "none",
        ):
            return JSONResponse({"error": "Blocked: request came from another site."}, 403)
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD + 1_000_000:
            return JSONResponse({"error": "Too large. The limit is 50 MB per upload."}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if path not in ("/docs", "/redoc"):  # the API reference loads its viewer from a CDN
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
            )
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(NotFound)
    async def _missing(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, 404)

    @app.exception_handler(Invalid)
    @app.exception_handler(readers.ReadError)
    async def _invalid(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, 400)

    def who(request: Request) -> str:
        from urllib.parse import unquote

        return unquote(request.headers.get("x-name", "")).strip()[:80]

    # pages

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(WEB / "index.html")

    @app.get("/login", include_in_schema=False)
    def login_page() -> FileResponse:
        return FileResponse(WEB / "login.html")

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login")
    def login(body: Password, request: Request) -> Response:
        failures[:] = [t for t in failures if t > time.time() - 60]
        if len(failures) >= 10:
            return JSONResponse({"error": "Too many tries. Wait a minute."}, 429)
        if not password or not hmac.compare_digest(body.password.encode(), password.encode()):
            failures.append(time.time())
            return JSONResponse({"error": "That password isn't right."}, 401)
        response = JSONResponse({"ok": True})
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie("fe_session", token, max_age=14 * 86400, httponly=True, samesite="lax", secure=secure)
        return response

    @app.post("/api/logout")
    def logout() -> Response:
        response = JSONResponse({"ok": True})
        response.delete_cookie("fe_session")
        return response

    @app.get("/api/options")
    def options() -> dict[str, Any]:
        return {
            "teams": classify.teams(),
            "categories": {k: v["label"] for k, v in classify.categories().items()},
            "priorities": classify.PRIORITIES,
            "kinds": classify.KINDS,
            "statuses": STATUS_LABELS,
            "fields": mapping.FIELDS,
            "formats": sorted(readers.FORMATS),
            "password": bool(password),
        }

    # import

    def staged(table: readers.Table) -> dict[str, Any]:
        return {
            "table": staging.add(table),
            "name": table.name,
            "rows": len(table.rows),
            "columns": table.columns,
            "sample": [{k: str(v)[:160] for k, v in r.items()} for r in table.rows[:4]],
            "mapping": mapping.guess_mapping(table),
            "notes": table.notes,
        }

    @app.post("/api/import/preview")
    def preview(files: list[UploadFile] = File(...)) -> dict[str, Any]:
        """Read files and suggest what each column holds. Nothing is saved yet."""
        tables, problems, size = [], [], 0
        for file in files:
            data = file.file.read(MAX_UPLOAD + 1)
            size += len(data)
            if size > MAX_UPLOAD:
                problems.append(f"{file.filename}: over the 50 MB limit for one upload.")
                break
            try:
                tables += [staged(t) for t in readers.read_file(file.filename or "file", data)]
            except readers.ReadError as exc:
                problems.append(str(exc))
        return {"tables": tables, "problems": problems}

    @app.post("/api/import/text")
    def preview_text(body: TextRequest) -> dict[str, Any]:
        if body.one_entry:
            table = readers.Table("Pasted text", ["text"], [{"text": body.text.strip()}], "text")
        else:
            table = readers.read_text("Pasted text", body.text)
        if not table.rows:
            raise Invalid("Paste some feedback first.")
        return {"tables": [staged(table)], "problems": []}

    @app.post("/api/import", status_code=202)
    def run_import(body: ImportRequest, request: Request) -> dict[str, Any]:
        """Save previewed tables. Work continues in the background; poll /api/imports/{id}."""
        zone = store.get_settings()["timezone"]
        jobs = []
        chosen = [t for t in body.tables if t.include]
        if not chosen:
            raise Invalid("Choose at least one table to import.")
        for item in chosen:
            table = staging.get(item.table)
            wanted = {k: v for k, v in item.mapping.items() if v and k in mapping.FIELDS}
            if any(v not in table.columns for v in wanted.values()):
                raise Invalid(f"{table.name}: a chosen column does not exist.")
            if "text" not in wanted and "subject" not in wanted:
                raise Invalid(f"{table.name}: choose the column that holds the feedback text.")
            defaults = {"channel": item.channel.strip(), "location": item.location.strip()}
            jobs.append((item.table, table.name, mapping.to_entries(table, wanted, defaults, zone)))
        started = [(store.start_import(name, len(entries), who(request)), entries) for _, name, entries in jobs]
        for key, _, _ in jobs:
            staging.drop(key)

        def work() -> None:
            for import_id, entries in started:
                store.run_import(import_id, entries)

        threading.Thread(target=work, daemon=True).start()
        return {"imports": [i for i, _ in started]}

    @app.get("/api/imports")
    def list_imports() -> list[dict[str, Any]]:
        return store.list_imports()

    @app.get("/api/imports/{import_id}")
    def get_import(import_id: int) -> dict[str, Any]:
        return store.get_import(import_id)

    # feedback

    @app.post("/api/feedback", status_code=201)
    def add_feedback(body: Entry | list[Entry], request: Request) -> dict[str, Any]:
        """Send feedback straight from a form, app or script: one entry or a list of up to 1,000."""
        items = body if isinstance(body, list) else [body]
        if not 1 <= len(items) <= 1000:
            raise Invalid("Send between 1 and 1,000 entries at a time.")
        zone = store.get_settings()["timezone"]
        entries = []
        for item in items:
            reported = mapping.parse_date(item.date, zone) if item.date else None
            if item.date and reported is None:
                raise Invalid(f"Could not read the date {item.date!r}. Use 2027-01-31 or 2027-01-31T14:30:00+05:30.")
            entries.append({**item.model_dump(exclude={"id", "date"}), "external_id": item.id, "reported_at": reported})
        name = "Added by hand" if items[0].channel == "Added by hand" else "API"
        return store.run_import(store.start_import(name, len(entries), who(request)), entries)

    @app.get("/api/feedback")
    def list_feedback(kind: str = "", search: str = "", limit: int = 50, offset: int = 0) -> dict[str, Any]:
        return store.list_feedback(kind, search.strip(), max(1, min(limit, 200)), max(0, offset))

    @app.post("/api/feedback/{feedback_id}/task", status_code=201)
    def make_task(feedback_id: int, body: NewTask, request: Request) -> dict[str, Any]:
        return store.task_from_feedback(feedback_id, body.category, body.priority, who(request))

    # tasks

    @app.get("/api/tasks")
    def list_tasks(
        status: str = "open", team: str = "", priority: int = 0, search: str = "", limit: int = 100, offset: int = 0
    ) -> dict[str, Any]:
        return store.list_tasks(status, team, priority, search.strip(), max(1, min(limit, 500)), max(0, offset))

    @app.get("/api/tasks.csv")
    def export(status: str = "", team: str = "") -> Response:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            ["Task", "Priority", "Status", "Title", "Category", "Team", "Location", "Assigned to", "Reports", "Due",
             "Created", "Closed", "Outcome"]
        )  # fmt: skip
        offset = 0
        while True:
            page = store.list_tasks(status, team, limit=500, offset=offset)["tasks"]
            for t in page:
                row = [
                    t["id"], classify.PRIORITIES[t["priority"]], STATUS_LABELS[t["status"]], t["title"],
                    t["category_label"], t["team"], t["location"], t["assignee"], t["reports"], t["due_at"],
                    t["created_at"], t["resolved_at"], t["resolution"],
                ]  # fmt: skip
                writer.writerow([_safe_cell(x) for x in row])
            offset += len(page)
            if len(page) < 500:
                break
        headers = {"Content-Disposition": 'attachment; filename="tasks.csv"'}
        return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: int) -> dict[str, Any]:
        return store.get_task(task_id)

    @app.patch("/api/tasks/{task_id}")
    def update_task(task_id: int, body: TaskChange, request: Request) -> dict[str, Any]:
        return store.update_task(task_id, body.model_dump(exclude_unset=True), who(request))

    @app.get("/api/plan")
    def plan(team: str = "") -> dict[str, Any]:
        tasks = [t for t in store.open_for_plan() if not team or t["team"] == team]
        return build_plan(tasks, store.get_settings(), now())

    @app.get("/api/summary")
    def summary() -> dict[str, Any]:
        return store.summary()

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return store.get_settings()

    @app.put("/api/settings")
    def save_settings(body: dict[str, Any]) -> dict[str, Any]:
        return store.save_settings(body)

    @app.delete("/api/data")
    def clear(confirm: str = "") -> dict[str, bool]:
        if confirm != "DELETE":
            raise Invalid("Type DELETE to confirm.")
        store.clear()
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app


def _safe_cell(value: Any) -> Any:
    """Stop spreadsheet apps from running text that starts like a formula."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
