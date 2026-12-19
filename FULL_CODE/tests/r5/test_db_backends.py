"""The persona and review stores on both databases: SQLite (local, offline) and PostgreSQL (hosted).

PostgreSQL cases run when ``R5_TEST_DATABASE_URL`` names a throwaway database (every table in it is dropped);
otherwise they skip. They check what hosting needs: data survives a restart (a new store object), many users
writing at once lose nothing, races end cleanly, and sessions stay apart.
"""

from __future__ import annotations

import os
import threading

import pytest

from feedback_engine.r5 import db as dbmod
from feedback_engine.r5.personas.config import PersonaConfig
from feedback_engine.r5.personas.roles import ADMIN, JUDGE, STORE_MANAGER
from feedback_engine.r5.personas.store import PersonaStore
from feedback_engine.r5.product.review_store import ReviewStore

PG_URL = os.environ.get("R5_TEST_DATABASE_URL", "")
TABLES = (
    "users", "sessions", "audit_log", "work_items", "reroute_requests", "schema_migrations",
    "record_reviews", "link_reviews",
)  # fmt: skip
CFG = PersonaConfig(store_designations=["Shift lead"])


def _drop_all(url: str) -> None:
    import psycopg

    with psycopg.connect(url, autocommit=True) as c:
        for t in TABLES:
            c.execute(f"DROP TABLE IF EXISTS {t} CASCADE")


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request, tmp_path, monkeypatch):
    """Returns a factory for new store objects on one database (a new object = an app restart)."""
    if request.param == "postgres":
        if not PG_URL:
            pytest.skip("set R5_TEST_DATABASE_URL to a throwaway PostgreSQL database")
        _drop_all(PG_URL)
        monkeypatch.setenv("DATABASE_URL", PG_URL)
        yield lambda: (PersonaStore(cfg=CFG), ReviewStore())
        _drop_all(PG_URL)
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        yield lambda: (PersonaStore(tmp_path / "p.sqlite", cfg=CFG), ReviewStore(tmp_path / "r.sqlite"))


def _admin(store: PersonaStore):
    """An account allowed every action (the judge demo role)."""
    return store.create_user("admin.one", "a-long-password", designation="All access", role=JUDGE, is_demo=True)


def test_everything_survives_a_restart(backend):
    store, reviews = backend()
    admin = _admin(store)
    sm = store.create_user(
        "sm.one", "another-password", designation="Store Manager", role=STORE_MANAGER, region="R", store_id="S1",
        by=admin,
    )  # fmt: skip
    store.set_status("IT|S1|w", "acknowledged", sm, assignee="Shift lead")
    rid = store.request_reroute("FB-1", "A", "B", "wrong tag", admin)
    reviews.record_decision("FB-1", "confirmed", {"issue_type_id": "A"}, queue="q", reviewer="admin.one")
    token = store.sign_in("sm.one", "another-password").token

    store2, reviews2 = backend()  # the app restarts
    assert store2.get_user("sm.one").store_id == "S1"
    assert store2.work_state(["IT|S1|w"])["IT|S1|w"]["assignee"] == "Shift lead"
    assert int(store2.reroutes()["id"].iloc[0]) == rid
    assert reviews2.latest().iloc[0]["decision"] == "confirmed"
    assert store2.session_user(token)[0].username == "sm.one"  # a signed-in user stays signed in
    assert {"user_created", "status_change", "reroute_request", "login"} <= set(store2.audit_log()["event"])
    assert store2.migrate() == []  # migrations are recorded once


def test_many_users_writing_at_once_lose_nothing(backend):
    store, _ = backend()
    admin = _admin(store)
    errors: list[Exception] = []

    def work(i: int) -> None:
        try:
            s, r = backend()
            for j in range(5):
                s.set_status(f"IT|S{i}|w{j}", "in progress", admin, note=f"{i}-{j}")
                r.record_decision(f"FB-{i}-{j}", "confirmed", {}, queue="q", reviewer=f"u{i}")
        except Exception as err:  # pragma: no cover - reported below
            errors.append(err)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    s, r = backend()
    assert len(s.work_state()) == 40
    assert len(r.latest()) == 40


def test_two_admins_deciding_one_reroute_at_once_one_wins(backend):
    store, _ = backend()
    admin = _admin(store)
    rid = store.request_reroute("FB-9", "A", "B", "why", admin)
    results: list[str] = []

    def decide(decision: str) -> None:
        s, _ = backend()
        try:
            s.decide_reroute(rid, decision, admin)
            results.append("ok")
        except ValueError:
            results.append("refused")

    threads = [threading.Thread(target=decide, args=(d,)) for d in ("approved", "rejected") * 3]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1 and results.count("refused") == 5


def test_same_username_created_twice_at_once_gives_a_clear_error(backend):
    store, _ = backend()
    admin = _admin(store)
    outcome: list[str] = []

    def make() -> None:
        s, _ = backend()
        try:
            s.create_user("new.user", "password-123", designation="X", role=ADMIN, by=admin)
            outcome.append("made")
        except ValueError as err:
            outcome.append("taken" if "taken" in str(err) else str(err))

    threads = [threading.Thread(target=make) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcome.count("made") == 1 and outcome.count("taken") == 3


def test_sessions_stay_apart_and_sign_out_ends_only_one(backend):
    store, _ = backend()
    _admin(store)
    store.create_user("admin.two", "b-long-password", designation="Admin 2", role=ADMIN)
    a = store.sign_in("admin.one", "a-long-password").token
    b = store.sign_in("admin.two", "b-long-password").token
    a2 = store.sign_in("admin.one", "a-long-password").token
    assert store.session_user(a)[0].username == "admin.one"
    assert store.session_user(b)[0].username == "admin.two"
    store.sign_out(a, None)
    assert store.session_user(a)[0] is None
    assert store.session_user(a2)[0].username == "admin.one"  # another browser of the same user is untouched
    assert store.session_user(b)[0].username == "admin.two"
    assert store.session_user("forged-token")[0] is None


def test_redacted_url_hides_the_password():
    url = "postgresql://user:s3cret@db.example:5432/app?sslmode=require"
    out = dbmod.redacted(url)
    assert "s3cret" not in out and "user:***@db.example:5432/app" in out


def test_explicit_path_always_means_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    s = PersonaStore(tmp_path / "x.sqlite", cfg=CFG)
    assert not s.db.is_postgres and s.path == tmp_path / "x.sqlite"


# ---------------------------------------------------------------------------------------------- private data
def _zip(files: dict[str, bytes]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_private_data_zip_is_checked_and_unpacked_safely(tmp_path):
    import hashlib

    from feedback_engine.r5.hosting import REQUIRED, DataFetchError, unpack

    files = {f"pack/{n}": b"a,b\n1,2\n" for n in REQUIRED}
    files["../../evil.csv"] = b"x"
    files["pack/feedback_labels_train.csv"] = b"id\n"
    blob = _zip(files)
    good = hashlib.sha256(blob).hexdigest()
    with pytest.raises(DataFetchError):
        unpack(blob, "0" * 64, tmp_path / "bad")
    with pytest.raises(DataFetchError):
        unpack(blob, "", tmp_path / "none")
    out = unpack(blob, good, tmp_path / "ok")
    assert set(out) == set(REQUIRED) | {"feedback_labels_train.csv"}
    assert not (tmp_path / "evil.csv").exists() and not any((tmp_path / "ok").glob("evil*"))
    partial = _zip({"feedback.csv": b"x"})
    with pytest.raises(DataFetchError, match="lacks"):
        unpack(partial, hashlib.sha256(partial).hexdigest(), tmp_path / "partial")


def test_no_data_url_means_nothing_changes(monkeypatch):
    from feedback_engine.r5.hosting import prepare_data

    monkeypatch.delenv("R5_DATA_URL", raising=False)
    assert prepare_data() is None


def test_data_url_must_be_https(monkeypatch, tmp_path):
    from feedback_engine.r5.hosting import DataFetchError, prepare_data

    monkeypatch.setenv("R5_DATA_URL", "http://example.invalid/data.zip")
    monkeypatch.setenv("R5_DATA_DIR", str(tmp_path / "d"))
    with pytest.raises(DataFetchError, match="https"):
        prepare_data()


def test_audit_log_refuses_update_and_delete_on_both_databases(backend):
    store, _ = backend()
    store.audit("login", None, target="x")
    with store.db.connect() as c:
        with pytest.raises(Exception, match="append-only"):
            c.execute("UPDATE audit_log SET event = 'x'")
    with store.db.connect() as c:
        with pytest.raises(Exception, match="append-only"):
            c.execute("DELETE FROM audit_log")
    assert "login" in set(store.audit_log()["event"])
