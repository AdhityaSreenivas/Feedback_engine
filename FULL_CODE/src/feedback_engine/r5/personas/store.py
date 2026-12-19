"""Storage for sign-in and persona actions: SQLite in the git-ignored workspace (``personas.sqlite``) by default,
or the shared PostgreSQL database when ``DATABASE_URL`` is set (hosting; see :mod:`feedback_engine.r5.db`).

Migrations are additive only (new tables or nullable columns) and each is recorded in ``schema_migrations``.
Rollback for every migration: delete ``<workspace>/personas.sqlite`` (nothing else reads it), or drop the
table it created. The existing review database (``review.sqlite``) is never altered by this module.
"""

from __future__ import annotations

import json
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..db import Database, is_unique_violation, read_df
from ..lab.workspace import workspace_root
from . import auth
from .config import PersonaConfig, demo_login_enabled, persona_settings
from .roles import FUNCTION_OWNER, JUDGE, STORE_MANAGER, User, can, validate_scope

# (version, description, SQL). Append new migrations; never edit or remove a published one.
MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "users and sessions",
        """
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            designation TEXT NOT NULL,
            role TEXT NOT NULL,
            region TEXT, store_id TEXT, function TEXT,
            password_hash TEXT NOT NULL, password_salt TEXT NOT NULL,
            is_demo INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            onboarded_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_sha256 TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            created_at REAL NOT NULL, last_seen REAL NOT NULL, expires_at REAL NOT NULL,
            ended_at REAL
        );
        """,
    ),
    (
        2,
        "audit log",
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL, at_epoch REAL NOT NULL,
            username TEXT, role TEXT,
            event TEXT NOT NULL, target TEXT, details TEXT
        );
        CREATE INDEX IF NOT EXISTS ix_audit_user ON audit_log(username, event, at_epoch);
        """,
    ),
    (
        3,
        "work items and reroute requests",
        """
        CREATE TABLE IF NOT EXISTS work_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_key TEXT NOT NULL,
            status TEXT NOT NULL, assignee TEXT, note TEXT,
            username TEXT NOT NULL, role TEXT NOT NULL, at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_work_key ON work_items(item_key, id);
        CREATE TABLE IF NOT EXISTS reroute_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feedback_id TEXT NOT NULL, current_issue_type_id TEXT, proposed_issue_type_id TEXT NOT NULL,
            reason TEXT NOT NULL, requested_by TEXT NOT NULL, requested_at TEXT NOT NULL,
            decision TEXT, decided_by TEXT, decided_at TEXT, decision_note TEXT
        );
        """,
    ),
    (
        4,
        "audit log is append-only",
        """
        CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
        """,
    ),
]

# The same migration in PostgreSQL syntax, where SQLite's form does not run.
PG_MIGRATIONS: dict[int, str] = {
    4: """
        CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'the audit log is append-only'; END; $$ LANGUAGE plpgsql;
        CREATE OR REPLACE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
    """,
}

AUDIT_EVENTS = (
    "login",
    "login_demo",
    "login_failed",
    "login_locked",
    "logout",
    "session_expired",
    "no_permission",
    "status_change",
    "label_correction",
    "reroute_request",
    "reroute_decision",
    "duplicate_link",
    "rule_change",
    "user_created",
    "role_change",
    "user_deactivated",
    "user_reactivated",
    "onboarding_done",
    "view_as",
)


def default_db_path() -> Path:
    return workspace_root() / "personas.sqlite"


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class SignInResult:
    user: User | None
    token: str = ""
    reason: str = ""  # why sign-in failed, phrased for the person (never says whether the username exists)


class PersonaStore:
    """Users, sessions, work items, reroute requests and the audit log."""

    def __init__(self, path: Path | None = None, cfg: PersonaConfig | None = None, clock=time.time) -> None:
        # An explicit path is a SQLite file; otherwise DATABASE_URL (shared PostgreSQL) or the workspace file.
        self.db = Database.resolve(path, default_db_path)
        self.path = self.db.sqlite_path
        self.cfg = cfg or persona_settings()
        self.clock = clock
        # Issue type -> owner function (from issue_taxonomy.csv) and feedback id -> current issue type. The app
        # sets both from the loaded data; with either unset a function owner cannot write (fail closed).
        self.owners: dict[str, str] = {}
        self.issue_of: dict[str, str] = {}
        self.migrate()

    def set_scope_data(self, owners: dict[str, str], issue_of: dict[str, str] | None = None) -> None:
        """Give the store what it needs to check a function owner's writes against the taxonomy."""
        self.owners = {str(k).strip().upper(): str(v).strip() for k, v in owners.items()}
        if issue_of is not None:
            self.issue_of = {str(k): str(v).strip().upper() for k, v in issue_of.items()}

    def _owns(self, user: User, issue_type_id: str) -> bool:
        return bool(user.function) and self.owners.get(str(issue_type_id).strip().upper()) == user.function

    def _refuse(self, user: User, target: str, message: str) -> None:
        self.audit("no_permission", user, target=target)
        raise PermissionError(message)

    def _conn(self):
        return self.db.connect()

    def _require(self, user: User | None, *actions: str, target: str = "") -> None:
        """Server-side action check (the pages also hide what a role cannot do): refuse and log otherwise."""
        if user is None or not any(can(user, a) for a in actions):
            self.audit("no_permission", user, target=target or "/".join(actions))
            raise PermissionError("your role cannot do this")

    # migrations
    def migrate(self) -> list[int]:
        """Apply any migration not yet recorded; return the versions applied now."""
        applied: list[int] = []
        with closing(self._conn()) as c, c:
            self.db.migration_lock(c, 5_100_001)  # one process migrates at a time; the others then see it done
            c.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, description TEXT,"
                " applied_at TEXT NOT NULL)"
            )
            done = {r[0] for r in c.execute("SELECT version FROM schema_migrations")}
            for version, desc, sql in MIGRATIONS:
                if version in done:
                    continue
                c.executescript(PG_MIGRATIONS.get(version, sql) if self.db.is_postgres else sql)
                c.execute("INSERT INTO schema_migrations VALUES (?,?,?)", (version, desc, _now()))
                applied.append(version)
        return applied

    def migrations(self) -> pd.DataFrame:
        with closing(self._conn()) as c:
            return read_df(c, "SELECT * FROM schema_migrations ORDER BY version")

    # audit
    def audit(self, event: str, user: User | None = None, *, username: str = "", target: str = "", **details) -> None:
        """Append one audit event (never updated or deleted)."""
        if event not in AUDIT_EVENTS:
            raise ValueError(f"unknown audit event {event!r}")
        with closing(self._conn()) as c, c:
            c.execute(
                "INSERT INTO audit_log (at, at_epoch, username, role, event, target, details) VALUES (?,?,?,?,?,?,?)",
                (
                    _now(),
                    self.clock(),
                    user.username if user else username,
                    user.role if user else "",
                    event,
                    target,
                    json.dumps(details, sort_keys=True, default=str) if details else "",
                ),
            )

    def audit_log(self, limit: int = 500) -> pd.DataFrame:
        with closing(self._conn()) as c:
            return read_df(
                c, "SELECT at, username, role, event, target, details FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            )

    # users
    def create_user(
        self,
        username: str,
        password: str,
        *,
        designation: str,
        role: str,
        region: str = "",
        store_id: str = "",
        function: str = "",
        is_demo: bool = False,
        by: User | None = None,
    ) -> User:
        if by is not None:  # permission first, so a refused caller learns nothing about the input
            self._require(by, "manage_users", target=username.strip().lower())
        username = username.strip().lower()
        if not username or not username.replace(".", "").replace("-", "").replace("_", "").isalnum():
            raise ValueError("username: letters, digits, dots, dashes and underscores only")
        if len(password) < self.cfg.min_password_chars:
            raise ValueError(f"password: at least {self.cfg.min_password_chars} characters")
        problem = validate_scope(role, region, store_id, function)
        if problem:
            raise ValueError(problem)
        if role == JUDGE and not is_demo:
            raise ValueError("the judge role exists only as a demo account")
        h, s = auth.hash_password(password)
        now = _now()
        try:
            with closing(self._conn()) as c, c:
                if c.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                    raise ValueError(f"username {username!r} is taken")
                c.execute(
                    "INSERT INTO users (username, designation, role, region, store_id, function, password_hash,"
                    " password_salt, is_demo, active, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,1,?,?)",
                    (username, designation, role, region, store_id, function, h, s, int(is_demo), now, now),
                )
        except Exception as err:  # two admins creating the same name at once: the second gets a clear message
            if is_unique_violation(err):
                raise ValueError(f"username {username!r} is taken") from None
            raise
        user = User(username, designation, role, region, store_id, function, is_demo)
        self.audit("user_created", by, target=username, role=role, scope=user.scope_text, demo=is_demo)
        return user

    def _row_user(self, r) -> User:
        return User(
            r["username"],
            r["designation"],
            r["role"],
            r["region"] or "",
            r["store_id"] or "",
            r["function"] or "",
            bool(r["is_demo"]),
        )

    def get_user(self, username: str, *, active_only: bool = True) -> User | None:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),)).fetchone()
        if r is None or (active_only and not r["active"]):
            return None
        return self._row_user(r)

    def users(self) -> pd.DataFrame:
        with closing(self._conn()) as c:
            return read_df(
                c,
                "SELECT username, designation, role, region, store_id, function, is_demo, active, onboarded_at,"
                " created_at, updated_at FROM users ORDER BY role, username",
            )

    def demo_users(self) -> list[User]:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM users WHERE is_demo = 1 AND active = 1 ORDER BY rowid").fetchall()
        return [self._row_user(r) for r in rows]

    def change_role(
        self, username: str, role: str, *, region: str = "", store_id: str = "", function: str = "", by: User
    ) -> None:
        self._require(by, "manage_users", target=username)
        if role == JUDGE:
            raise ValueError("the judge role exists only as a demo account")
        problem = validate_scope(role, region, store_id, function)
        if problem:
            raise ValueError(problem)
        before = self.get_user(username, active_only=False)
        if before is None:
            raise ValueError(f"no user {username!r}")
        with closing(self._conn()) as c, c:
            c.execute(
                "UPDATE users SET role = ?, region = ?, store_id = ?, function = ?, updated_at = ? WHERE username = ?",
                (role, region, store_id, function, _now(), before.username),
            )
        after = self.get_user(username, active_only=False)
        self.audit(
            "role_change", by, target=before.username, before=f"{before.role} ({before.scope_text})",
            after=f"{after.role} ({after.scope_text})" if after else role,
        )  # fmt: skip
        self.end_sessions(before.username)

    def set_active(self, username: str, active: bool, *, by: User) -> None:
        self._require(by, "manage_users", target=username)
        if by.username == username.strip().lower() and not active:
            raise ValueError("you cannot deactivate your own account")
        with closing(self._conn()) as c, c:
            c.execute(
                "UPDATE users SET active = ?, updated_at = ? WHERE username = ?",
                (int(active), _now(), username.strip().lower()),
            )
        self.audit("user_reactivated" if active else "user_deactivated", by, target=username)
        if not active:
            self.end_sessions(username)

    def mark_onboarded(self, user: User) -> None:
        with closing(self._conn()) as c, c:
            c.execute("UPDATE users SET onboarded_at = ? WHERE username = ?", (_now(), user.username))
        self.audit("onboarding_done", user)

    def is_onboarded(self, user: User) -> bool:
        with closing(self._conn()) as c:
            r = c.execute("SELECT onboarded_at FROM users WHERE username = ?", (user.username,)).fetchone()
        return bool(r and r[0])

    # sign-in
    def locked_for(self, username: str) -> float:
        """Seconds left on a lock-out for ``username`` (0 when it may try)."""
        now = self.clock()
        window = now - self.cfg.failed_window_minutes * 60
        with closing(self._conn()) as c:
            rows = c.execute(
                "SELECT at_epoch, event FROM audit_log WHERE username = ? AND at_epoch >= ?"
                " AND event IN ('login_failed', 'login', 'login_demo') ORDER BY at_epoch",
                (username.strip().lower(), window),
            ).fetchall()
        fails: list[float] = []
        for at, event in rows:
            fails = [] if event != "login_failed" else [*fails, at]
        if len(fails) < self.cfg.max_failed_logins:
            return 0.0
        return max(0.0, fails[-1] + self.cfg.lockout_seconds - now)

    def sign_in(self, username: str, password: str) -> SignInResult:
        name = username.strip().lower()
        wait = self.locked_for(name)
        if wait > 0:
            self.audit("login_locked", username=name, seconds_left=round(wait))
            return SignInResult(None, reason=f"Too many attempts. Try again in {int(wait) + 1} seconds.")
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM users WHERE username = ? AND active = 1", (name,)).fetchone()
        if r is None or not auth.verify_password(password, r["password_hash"], r["password_salt"]):
            self.audit("login_failed", username=name)
            return SignInResult(None, reason="That username and password do not match an active account.")
        user = self._row_user(r)
        return SignInResult(user, self._start_session(user, "login"))

    def sign_in_demo(self, username: str) -> SignInResult:
        """One-click sign-in for a seeded demo account, only while ``ENABLE_DEMO_LOGIN`` is on."""
        if not demo_login_enabled():
            self.audit("login_failed", username=username.strip().lower(), reason="demo sign-in is off")
            return SignInResult(None, reason="Demo sign-in is switched off.")
        user = self.get_user(username)
        if user is None or not user.is_demo:
            return SignInResult(None, reason="That demo account is not available.")
        return SignInResult(user, self._start_session(user, "login_demo"))

    def _start_session(self, user: User, event: str) -> str:
        token = auth.new_token()
        now = self.clock()
        with closing(self._conn()) as c, c:
            c.execute(
                "INSERT INTO sessions (token_sha256, username, created_at, last_seen, expires_at) VALUES (?,?,?,?,?)",
                (auth.token_digest(token), user.username, now, now, now + self.cfg.session_hours * 3600),
            )
        self.audit(event, user)
        return token

    def session_user(self, token: str) -> tuple[User | None, str]:
        """The user of a live session and ``""``, or ``(None, reason)`` (expired, idle, ended, deactivated)."""
        if not token:
            return None, "signed_out"
        now = self.clock()
        digest = auth.token_digest(token)
        with closing(self._conn()) as c, c:
            r = c.execute("SELECT * FROM sessions WHERE token_sha256 = ?", (digest,)).fetchone()
            if r is None or r["ended_at"] is not None:
                return None, "signed_out"
            if now > r["expires_at"] or now - r["last_seen"] > self.cfg.idle_minutes * 60:
                c.execute("UPDATE sessions SET ended_at = ? WHERE token_sha256 = ?", (now, digest))
                expired_user = r["username"]
            else:
                c.execute("UPDATE sessions SET last_seen = ? WHERE token_sha256 = ?", (now, digest))
                expired_user = ""
        if expired_user:
            self.audit("session_expired", username=expired_user)
            return None, "expired"
        user = self.get_user(r["username"])
        return (user, "") if user else (None, "signed_out")

    def sign_out(self, token: str, user: User | None) -> None:
        with closing(self._conn()) as c, c:
            c.execute(
                "UPDATE sessions SET ended_at = ? WHERE token_sha256 = ? AND ended_at IS NULL",
                (self.clock(), auth.token_digest(token)),
            )
        self.audit("logout", user)

    def end_sessions(self, username: str) -> None:
        with closing(self._conn()) as c, c:
            c.execute(
                "UPDATE sessions SET ended_at = ? WHERE username = ? AND ended_at IS NULL",
                (self.clock(), username.strip().lower()),
            )

    # work items
    def set_status(
        self, item_key: str, status: str, user: User, *, assignee: str = "", note: str = "", event_target: str = ""
    ) -> None:
        self._require(user, "acknowledge", "assign", "resolve", "change_status", target=item_key)
        if user.role == STORE_MANAGER and item_key.split("|")[1:2] != [user.store_id]:
            self.audit("no_permission", user, target=item_key)
            raise PermissionError("this item is not in your store")
        if user.role == FUNCTION_OWNER:
            parts = item_key.split("|")
            if len(parts) != 3 or not self._owns(user, parts[2]):
                self._refuse(user, item_key, "this issue type is owned by another function")
        if status not in self.cfg.work_statuses:
            raise ValueError(f"status must be one of {self.cfg.work_statuses}")
        if user.role == STORE_MANAGER and status == "resolved" and not note.strip():
            raise ValueError("resolving needs a note")
        if assignee and assignee not in self.cfg.store_designations:
            raise ValueError("assign to a designation from the list")
        prev = self.work_state([item_key]).get(item_key, {})
        with closing(self._conn()) as c, c:
            c.execute(
                "INSERT INTO work_items (item_key, status, assignee, note, username, role, at) VALUES (?,?,?,?,?,?,?)",
                (item_key, status, assignee, note, user.username, user.role, _now()),
            )
        self.audit(
            "status_change", user, target=event_target or item_key, before=prev.get("status", "open"),
            after=status, assignee=assignee, note=note,
        )  # fmt: skip

    def work_state(self, keys: list[str] | None = None) -> dict[str, dict]:
        """Latest status row per work item (``open`` when there is none)."""
        with closing(self._conn()) as c:
            rows = c.execute(
                "SELECT w.* FROM work_items w JOIN (SELECT item_key, MAX(id) AS id FROM work_items GROUP BY item_key)"
                " m ON w.id = m.id"
            ).fetchall()
        out = {r["item_key"]: dict(r) for r in rows}
        return out if keys is None else {k: out[k] for k in keys if k in out}

    def work_history(self, item_key: str) -> pd.DataFrame:
        with closing(self._conn()) as c:
            return read_df(
                c,
                "SELECT at, status, assignee, note, username, role FROM work_items WHERE item_key = ? ORDER BY id",
                (item_key,),
            )

    # reroutes
    def request_reroute(self, feedback_id: str, current: str, proposed: str, reason: str, user: User) -> int:
        self._require(user, "request_reroute", target=feedback_id)
        if user.role == FUNCTION_OWNER:
            actual = self.issue_of.get(str(feedback_id))
            if actual is None:
                self._refuse(user, feedback_id, "unknown feedback record")
            if actual != str(current).strip().upper() or not self._owns(user, actual):
                self._refuse(user, feedback_id, "this record is owned by another function")
        if not reason.strip():
            raise ValueError("give a reason for the reroute")
        if proposed == current:
            raise ValueError("the proposed issue type is the current one")
        with closing(self._conn()) as c, c:
            cur = c.execute(
                "INSERT INTO reroute_requests (feedback_id, current_issue_type_id, proposed_issue_type_id, reason,"
                " requested_by, requested_at) VALUES (?,?,?,?,?,?)",
                (feedback_id, current, proposed, reason.strip(), user.username, _now()),
            )
            rid = int(cur.lastrowid)
        self.audit("reroute_request", user, target=feedback_id, current=current, proposed=proposed, reason=reason)
        return rid

    def reroutes(self, requested_by: str | None = None) -> pd.DataFrame:
        q = "SELECT * FROM reroute_requests"
        params: tuple = ()
        if requested_by:
            q += " WHERE requested_by = ?"
            params = (requested_by,)
        with closing(self._conn()) as c:
            return read_df(c, q + " ORDER BY id DESC", params)

    def decide_reroute(self, request_id: int, decision: str, user: User, note: str = "") -> dict:
        self._require(user, "decide_reroute", target=str(request_id))
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be approved or rejected")
        with closing(self._conn()) as c, c:
            r = c.execute("SELECT * FROM reroute_requests WHERE id = ?", (request_id,)).fetchone()
            if r is None:
                raise ValueError(f"no reroute request {request_id}")
            if r["decision"]:
                raise ValueError("this request is already decided")
            # Conditional update: if another admin decided it a moment ago, nothing changes and this one is refused.
            done = c.execute(
                "UPDATE reroute_requests SET decision = ?, decided_by = ?, decided_at = ?, decision_note = ?"
                " WHERE id = ? AND decision IS NULL",
                (decision, user.username, _now(), note, request_id),
            )
            if done.rowcount != 1:
                raise ValueError("this request is already decided")
        self.audit("reroute_decision", user, target=r["feedback_id"], request=request_id, decision=decision)
        return dict(r)
