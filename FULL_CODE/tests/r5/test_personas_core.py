"""Role-based sign-in: hashing, sessions, lock-out, audit, additive migrations, demo seed and the access layer."""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from feedback_engine.r5.personas import auth, config, policy, roles, seed
from feedback_engine.r5.personas.config import PersonaConfig
from feedback_engine.r5.personas.roles import User
from feedback_engine.r5.personas.store import MIGRATIONS, PersonaStore
from feedback_engine.r5.product.view_model import IssueRow, Quote, RegionView, WeekView

CFG = PersonaConfig(
    hr_sensitive_issue_types=["IT04", "IT05"],
    store_designations=["Shift Supervisor", "Floor Manager"],
)
PW = "correct horse battery"


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    s = PersonaStore(tmp_path / "personas.sqlite", CFG, clock=clock)
    s.set_scope_data(OWNERS, ISSUE_OF)
    return s


# A small taxonomy (issue type -> owner function) and records (feedback id -> predicted issue type), one per function
OWNERS = {"IT08": "Store Ops", "IT12": "Supply Chain", "IT20": "Merchandising", "IT26": "Digital", "IT27": "Digital",
          "IT30": "HR"}  # fmt: skip
ISSUE_OF = {"R1": "IT26", "R2": "IT08", "R3": "IT12", "R4": "IT20", "R5": "IT30"}


K1 = "2026-01-05|S1|IT08"  # a work item key: week|store|issue type
ADMIN = User("admin.analyst", "Admin / Data Analyst", roles.ADMIN)


# hashing
def test_scrypt_hash_verifies_and_never_stores_the_password():
    h, s = auth.hash_password(PW)
    assert PW not in h and len(h) == 64 and len(s) == 32
    assert auth.verify_password(PW, h, s)
    assert not auth.verify_password(PW + "x", h, s)
    assert not auth.verify_password(PW, h, "not-hex")
    assert auth.hash_password(PW)[0] != h  # fresh salt each time


# migrations
def test_migrations_are_additive_recorded_and_idempotent(store, tmp_path):
    assert store.migrations()["version"].tolist() == [m[0] for m in MIGRATIONS]
    assert store.migrate() == []  # nothing left to apply
    for _, _, sql in MIGRATIONS:
        statements = [x.strip().upper() for x in sql.split(";")]  # no statement drops, deletes or renames
        assert not [x for x in statements if x.startswith(("DROP", "DELETE")) or " RENAME " in f" {x} "]
    with sqlite3.connect(tmp_path / "personas.sqlite") as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "sessions", "audit_log", "work_items", "reroute_requests", "schema_migrations"} <= tables
    assert not (tmp_path / "review.sqlite").exists()  # the review database is never touched


# sign-in
def test_sign_in_failure_does_not_reveal_whether_the_username_exists(store):
    store.create_user("fo.hr", PW, designation="Function Owner, HR", role=roles.FUNCTION_OWNER, function="HR")
    ok = store.sign_in("FO.HR", PW)
    assert ok.user and ok.user.username == "fo.hr" and ok.token
    wrong = store.sign_in("fo.hr", "nope nope nope")
    unknown = store.sign_in("nobody", PW)
    assert wrong.user is None and unknown.user is None and wrong.reason == unknown.reason
    events = store.audit_log()["event"].tolist()
    assert events.count("login_failed") == 2 and "login" in events


def test_lockout_after_repeated_failures_then_released(store, clock):
    store.create_user("cc.supervisor", PW, designation="Call-Centre Supervisor", role=roles.CALL_CENTRE)
    for _ in range(CFG.max_failed_logins):
        assert store.sign_in("cc.supervisor", "wrong password!").user is None
    locked = store.sign_in("cc.supervisor", PW)
    assert locked.user is None and "Too many attempts" in locked.reason
    assert "login_locked" in store.audit_log()["event"].tolist()
    clock.t += CFG.lockout_seconds + 1
    assert store.sign_in("cc.supervisor", PW).user is not None


def test_sessions_expire_on_idle_and_absolute_limits(store, clock):
    store.create_user("vp.retail", PW, designation="VP Retail", role=roles.EXECUTIVE)
    tok = store.sign_in("vp.retail", PW).token
    assert store.session_user(tok)[0].username == "vp.retail"
    clock.t += CFG.idle_minutes * 60 + 1
    assert store.session_user(tok) == (None, "expired")
    tok = store.sign_in("vp.retail", PW).token
    for _ in range(int(CFG.session_hours * 60 / 20) + 1):  # active every 20 minutes, past the absolute limit
        clock.t += 20 * 60
        user, why = store.session_user(tok)
    assert user is None and why == "expired"
    assert "session_expired" in store.audit_log()["event"].tolist()


def test_sign_out_deactivation_and_role_change_end_sessions(store):
    store.create_user("sm.x", PW, designation="Store Manager", role=roles.STORE_MANAGER, store_id="S1")
    tok = store.sign_in("sm.x", PW).token
    store.sign_out(tok, store.get_user("sm.x"))
    assert store.session_user(tok) == (None, "signed_out")
    tok = store.sign_in("sm.x", PW).token
    store.change_role("sm.x", roles.REGIONAL_MANAGER, region="East", by=ADMIN)
    assert store.session_user(tok)[0] is None
    tok = store.sign_in("sm.x", PW).token
    store.set_active("sm.x", False, by=ADMIN)
    assert store.session_user(tok)[0] is None and store.sign_in("sm.x", PW).user is None
    with pytest.raises(ValueError):
        store.set_active("admin.analyst", False, by=ADMIN)
    assert {"role_change", "user_deactivated", "logout"} <= set(store.audit_log()["event"])


def test_user_validation(store):
    with pytest.raises(ValueError, match="characters"):
        store.create_user("a.b", "short", designation="x", role=roles.EXECUTIVE)
    with pytest.raises(ValueError, match="store"):
        store.create_user("a.b", PW, designation="x", role=roles.STORE_MANAGER)
    with pytest.raises(ValueError, match="function"):
        store.create_user("a.b", PW, designation="x", role=roles.FUNCTION_OWNER, function="Legal")
    with pytest.raises(ValueError, match="letters"):
        store.create_user("a b;", PW, designation="x", role=roles.EXECUTIVE)
    store.create_user("a.b", PW, designation="x", role=roles.EXECUTIVE)
    with pytest.raises(ValueError, match="taken"):
        store.create_user("A.B", PW, designation="x", role=roles.EXECUTIVE)


# actions
def test_work_items_use_designations_and_are_audited(store):
    sm = User("sm.x", "Store Manager", roles.STORE_MANAGER, store_id="S1")
    store.set_status(K1, "acknowledged", sm)
    store.set_status(K1, "in progress", sm, assignee="Floor Manager")
    store.set_status(K1, "resolved", sm, note="Mopped and signage placed")
    assert store.work_state([K1])[K1]["status"] == "resolved"
    assert store.work_history(K1)["status"].tolist() == ["acknowledged", "in progress", "resolved"]
    with pytest.raises(ValueError, match="designation"):
        store.set_status(K1, "in progress", sm, assignee="Priya Sharma")
    with pytest.raises(ValueError):
        store.set_status(K1, "closed forever", sm)
    log = store.audit_log()
    assert (log["event"] == "status_change").sum() == 3


def test_reroute_request_and_decision(store):
    fo = User("fo.digital", "Function Owner, Digital", roles.FUNCTION_OWNER, function="Digital")
    rid = store.request_reroute("R1", "IT26", "IT27", "payment failed, not an app crash", fo)
    with pytest.raises(ValueError):
        store.request_reroute("R1", "IT26", "IT26", "same", fo)
    store.decide_reroute(rid, "approved", ADMIN, "agreed")
    with pytest.raises(ValueError, match="already"):
        store.decide_reroute(rid, "rejected", ADMIN)
    assert store.reroutes("fo.digital")["decision"].tolist() == ["approved"]
    assert {"reroute_request", "reroute_decision"} <= set(store.audit_log()["event"])


# roles
def test_page_access_by_role():
    sm = User("sm.x", "Store Manager", roles.STORE_MANAGER, store_id="S1")
    assert roles.may_open(sm, "my_store") and not roles.may_open(sm, "brief")
    assert not roles.may_open(sm, "users") and not roles.may_open(None, "my_store")
    ex = User("vp.retail", "VP Retail", roles.EXECUTIVE)
    assert roles.may_open(ex, "brief") and not roles.may_open(ex, "users") and not roles.may_open(ex, "lab")
    assert roles.may_open(ADMIN, "lab", {"lab"}) and roles.may_open(ADMIN, "users")
    assert not roles.may_open(ADMIN, "my_store")  # persona pages of other roles are not admin pages
    assert roles.can(sm, "assign") and not roles.can(sm, "manage_users") and roles.can(ADMIN, "change_rule")
    for role in roles.ROLES:
        assert roles.ROLE_LANDING[role] in roles.ROLE_PAGES[role]


# policy
RECORDS = pd.DataFrame(
    {
        "feedback_id": ["R1", "R2", "R3", "R4", "R5", "R6"],
        "region": ["East", "East", "West", "West", "East", ""],
        "attributed_store_id": ["S1", "S2", "S3", "S3", "S1", ""],
        "owner": ["Store Ops", "HR", "Digital", "HR", "HR", "Digital"],
        "channel": [
            "in_app",
            "call_centre_ticket",
            "online_review",
            "staff_shift_note",
            "in_app",
            "call_centre_ticket",
        ],
        "issue_type_id": ["IT08", "IT04", "IT26", "IT05", "IT02", "IT27"],
        "text": [
            "wet floor near billing, call me on 98765 43210",
            "my name is Ravi and the guard shouted at me",
            "app crashed",
            "salary delayed again",
            "too few staff",
            "money debited, order failed",
        ],
    }
)


def _ids(df):
    return sorted(df["feedback_id"])


def test_each_role_sees_only_its_scope():
    def scoped(u):
        return policy.scope_frame(RECORDS, u, CFG)

    assert _ids(scoped(User("rm", "RM", roles.REGIONAL_MANAGER, region="East"))) == ["R1", "R2", "R5"]
    assert _ids(scoped(User("sm", "SM", roles.STORE_MANAGER, store_id="S1"))) == ["R1", "R5"]
    assert "S2" not in set(scoped(User("sm", "SM", roles.STORE_MANAGER, store_id="S1"))["attributed_store_id"])
    assert _ids(scoped(User("fo", "FO", roles.FUNCTION_OWNER, function="Digital"))) == ["R3", "R6"]
    assert _ids(scoped(User("cc", "CC", roles.CALL_CENTRE))) == ["R2", "R6"]
    assert _ids(scoped(User("vp", "VP", roles.EXECUTIVE))) == _ids(RECORDS)
    assert _ids(scoped(ADMIN)) == _ids(RECORDS)


def test_hr_sensitive_text_is_counted_but_withheld_outside_hr_exec_admin():
    rm = policy.scope_frame(RECORDS, User("rm", "RM", roles.REGIONAL_MANAGER, region="East"), CFG)
    assert rm.set_index("feedback_id").loc["R2", "text"] == policy.HR_WITHHELD
    assert rm.set_index("feedback_id").loc["R5", "text"] == "too few staff"  # HR-owned but not sensitive
    cc = policy.scope_frame(RECORDS, User("cc", "CC", roles.CALL_CENTRE), CFG)
    assert cc.set_index("feedback_id").loc["R2", "text"] == policy.HR_WITHHELD
    hr = policy.scope_frame(RECORDS, User("fo", "FO", roles.FUNCTION_OWNER, function="HR"), CFG)
    assert hr.set_index("feedback_id").loc["R4", "text"] == "salary delayed again"
    for u in (User("vp", "VP", roles.EXECUTIVE), ADMIN):
        t = policy.scope_frame(RECORDS, u, CFG).set_index("feedback_id")["text"]
        assert "guard shouted" in t["R2"] and "Ravi" not in t["R2"]  # visible, name masked


def test_names_and_phone_numbers_are_masked_for_every_role():
    for u in (User("rm", "RM", roles.REGIONAL_MANAGER, region="East"), User("vp", "VP", roles.EXECUTIVE)):
        t = policy.scope_frame(RECORDS, u, CFG).set_index("feedback_id")["text"]
        assert "98765" not in t["R1"] and "[number]" in t["R1"]


def test_flags_scope():
    flags = pd.DataFrame({"store_id": ["S1", "S3"], "region": ["East", "West"], "owner": ["HR", "Digital"]})
    reg = {"S1": "East", "S3": "West"}
    assert policy.scope_flags(flags, User("sm", "SM", roles.STORE_MANAGER, store_id="S3"), reg)[
        "store_id"
    ].tolist() == ["S3"]
    assert policy.scope_flags(flags, User("rm", "RM", roles.REGIONAL_MANAGER, region="East"), reg)[
        "store_id"
    ].tolist() == ["S1"]
    assert policy.scope_flags(flags, User("cc", "CC", roles.CALL_CENTRE), reg).empty
    assert len(policy.scope_flags(flags, ADMIN, reg)) == 2


def _region(name, issue):
    quote = Quote("Q1", "in_app", "d", "store id", "the guard abused me")
    row = IssueRow(1, issue, "x", "HR", 3, 1, 0.1, 0.05, "up", 1.0, {"high": 3}, 0, ["S1"], [quote])
    p1 = pd.DataFrame({"feedback_id": ["P1"], "issue_type_id": [issue], "text": ["the guard abused me"]})
    return RegionView(name, 1, 100.0, 5, 3, [row], pd.DataFrame(), p1)


def test_scoped_view_limits_a_regional_manager_to_their_region_and_withholds_hr_quotes():
    frame = pd.DataFrame({"region": ["East", "West"], "text": ["a", "b"], "issue_type_id": ["IT01", "IT01"]})
    view = WeekView(
        "w", "w", "p", {"East": _region("East", "IT04"), "West": _region("West", "IT04")}, frame, frame, frame,
        frame, {"HR": frame}, frame, frame, {},
    )  # fmt: skip
    rm = User("rm", "RM", roles.REGIONAL_MANAGER, region="East")
    v = policy.scope_view(view, rm, CFG)
    assert list(v.regions) == ["East"]
    issue = v.regions["East"].top_issues[0]
    assert issue.count == 3 and issue.quotes == []  # counted, no text
    assert v.regions["East"].p1["text"].tolist() == [policy.HR_WITHHELD]
    assert v.safety_queue["region"].tolist() == ["East"] and v.team_queues["HR"]["region"].tolist() == ["East"]
    assert policy.scope_view(view, User("vp", "VP", roles.EXECUTIVE), CFG) is view


# seed and flags
STORES = pd.DataFrame(
    {"store_id": ["S9", "S2", "S1"], "store_name": ["Nine", "Two", "One"], "region": ["West", "East", "East"]}
)


def test_demo_accounts_cover_every_role_and_use_designations(store, monkeypatch):
    monkeypatch.setenv("ENABLE_DEMO_LOGIN", "1")
    specs = seed.demo_specs(STORES)
    assert {s.role for s in specs} == set(roles.ALL_ROLES)
    assert {s.function for s in specs if s.role == roles.FUNCTION_OWNER} == set(roles.FUNCTIONS)
    sm = next(s for s in specs if s.role == roles.STORE_MANAGER)
    rm = next(s for s in specs if s.role == roles.REGIONAL_MANAGER)
    assert (rm.region, sm.store_id, sm.region) == ("East", "S1", "East")
    assert seed.ensure_demo_users(store, STORES, PW) == [s.username for s in specs]
    assert seed.ensure_demo_users(store, STORES, PW) == []  # idempotent
    assert all(u.is_demo for u in store.demo_users())
    assert store.sign_in_demo("vp.retail").user.role == roles.EXECUTIVE


def test_demo_accounts_without_a_password_only_work_by_one_click(tmp_path, monkeypatch):
    monkeypatch.delenv("R5_DEMO_PASSWORD", raising=False)
    monkeypatch.setenv("ENABLE_DEMO_LOGIN", "1")
    st = PersonaStore(tmp_path / "p.sqlite", CFG)
    seed.ensure_demo_users(st, STORES)
    assert st.sign_in("vp.retail", "").user is None
    assert st.sign_in_demo("vp.retail").user is not None
    st.create_user("real.user", PW, designation="Analyst", role=roles.ADMIN)
    assert st.sign_in_demo("real.user").user is None  # only demo accounts have one-click sign-in


def test_flags_default_off(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv("ENABLE_PERSONAS", raising=False)
    monkeypatch.delenv("ENABLE_DEMO_LOGIN", raising=False)
    assert not config.personas_enabled() and not config.demo_login_enabled()
    monkeypatch.setenv("ENABLE_PERSONAS", "1")
    assert config.personas_enabled()


def test_env_file_never_overrides_the_environment(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nENABLE_DEMO_LOGIN=1\nR5_X_TEST='abc'\n", encoding="utf-8")
    monkeypatch.setenv("ENABLE_DEMO_LOGIN", "0")
    monkeypatch.delenv("R5_X_TEST", raising=False)
    config.load_env_file(env)
    import os

    assert os.environ["ENABLE_DEMO_LOGIN"] == "0" and os.environ["R5_X_TEST"] == "abc"
    monkeypatch.delenv("R5_X_TEST")


def test_shipped_config_lists_the_hr_sensitive_types_and_designations():
    cfg = config.persona_settings()
    assert cfg.hr_sensitive_issue_types == ["IT04", "IT05"]
    assert cfg.store_designations and all(" " in d or d.isalpha() for d in cfg.store_designations)


def test_judge_account_opens_every_page_and_every_action():
    from feedback_engine.r5.personas.ui.shell import allowed_pages

    judge = roles.User("judge.demo", "Judge demo (all features)", roles.JUDGE)
    pages = set(allowed_pages(judge))
    from feedback_engine.r5.product.app import page_defs

    existing = {d.key for d in page_defs()}
    assert existing <= pages  # all existing pages, Home and Judge demo included
    assert set(roles.PERSONA_PAGES) <= pages
    for others in roles.ACTIONS.values():
        assert others <= roles.ACTIONS[roles.JUDGE]


def test_judge_view_as_takes_the_persona_scope_and_keeps_the_judge_username():
    from feedback_engine.r5.personas.ui.shell import allowed_pages, as_role

    judge = roles.User("judge.demo", "Judge demo (all features)", roles.JUDGE)
    sm = roles.User("sm.s1", "Store Manager, x", roles.STORE_MANAGER, "East", "S1")
    seen = as_role(judge, sm)
    assert seen.username == "judge.demo" and seen.role == roles.STORE_MANAGER and seen.store_id == "S1"
    assert set(allowed_pages(seen)) == set(allowed_pages(sm))
    assert not roles.can(seen, "manage_users")


def test_view_as_is_an_audit_event(store):
    judge = store.create_user(
        "judge.demo", "x" * 12, designation="Judge demo (all features)", role=roles.JUDGE, is_demo=True
    )
    store.audit("view_as", judge, target="sm.s1")
    log = store.audit_log()
    assert ((log["event"] == "view_as") & (log["target"] == "sm.s1") & (log["role"] == roles.JUDGE)).any()


def test_actions_are_refused_on_the_server_outside_the_role_or_scope(store, monkeypatch):
    sm = User("sm.x", "Store Manager", roles.STORE_MANAGER, store_id="S1")
    fo = User("fo.hr", "Function Owner, HR", roles.FUNCTION_OWNER, function="HR")
    vp = User("vp.retail", "VP Retail", roles.EXECUTIVE)
    with pytest.raises(PermissionError):
        store.set_status("2026-01-05|S2|IT08", "acknowledged", sm)  # another store's item
    with pytest.raises(PermissionError):
        store.set_status(K1, "acknowledged", vp)  # executives read only
    with pytest.raises(ValueError):
        store.set_status(K1, "resolved", sm)  # a store manager resolves with a note
    with pytest.raises(PermissionError):
        store.request_reroute("R1", "IT26", "IT27", "wrong tag", sm)
    with pytest.raises(PermissionError):
        store.request_reroute("R1", "IT26", "IT27", "wrong tag", fo)  # a Digital record: not HR's
    rid = store.request_reroute("R5", "IT30", "IT27", "wrong tag", fo)  # HR's own record
    with pytest.raises(PermissionError):
        store.decide_reroute(rid, "approved", fo)  # only admins decide
    with pytest.raises(PermissionError):
        store.create_user("x.y", PW, designation="x", role=roles.ADMIN, by=fo)
    with pytest.raises(PermissionError):
        store.change_role("fo.hr", roles.ADMIN, by=fo)
    with pytest.raises(ValueError):
        store.create_user("j.x", PW, designation="x", role=roles.JUDGE)  # judge only as a demo account
    monkeypatch.setenv("ENABLE_DEMO_LOGIN", "0")
    store.create_user("vp.demo", PW, designation="VP Retail", role=roles.EXECUTIVE, is_demo=True)
    assert store.sign_in_demo("vp.demo").user is None  # one-click is refused on the server when it is off
    assert (store.audit_log()["event"] == "no_permission").sum() >= 6


def test_simultaneous_writers_lose_nothing(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "p.sqlite"
    PersonaStore(path, CFG)

    def work(i: int) -> None:
        st = PersonaStore(path, CFG)  # each "browser session" opens its own connection
        sm = User(f"sm.{i}", "Store Manager", roles.STORE_MANAGER, store_id="S1")
        for n in range(25):
            st.set_status(K1, "acknowledged" if n % 2 else "in progress", sm, note=f"{i}-{n}")

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(work, range(8)))
    st = PersonaStore(path, CFG)
    assert len(st.work_history(K1)) == 200
    assert (st.audit_log(limit=1000)["event"] == "status_change").sum() == 200


@pytest.mark.parametrize("function", roles.FUNCTIONS)
def test_function_owner_writes_only_their_own_issue_types(store, function):
    """5 functions x own/other x set_status/request_reroute: only their own is allowed, refusals are audited."""
    fo = User(f"fo.{function.lower().replace(' ', '')}", f"Function Owner, {function}", roles.FUNCTION_OWNER,
              function=function)  # fmt: skip
    own_fid = next(f for f, t in ISSUE_OF.items() if OWNERS[t] == function)
    other_fid = next(f for f, t in ISSUE_OF.items() if OWNERS[t] != function)
    own, other = ISSUE_OF[own_fid], ISSUE_OF[other_fid]
    store.set_status(f"2026-01-05|S1|{own}", "in progress", fo)
    store.request_reroute(own_fid, own, "IT27" if own != "IT27" else "IT26", "wrong tag", fo)
    before = int((store.audit_log()["event"] == "no_permission").sum())
    with pytest.raises(PermissionError):
        store.set_status(f"2026-01-05|S1|{other}", "in progress", fo)
    with pytest.raises(PermissionError):
        store.request_reroute(other_fid, other, own, "wrong tag", fo)
    with pytest.raises(PermissionError):
        store.request_reroute(own_fid, other, own, "lying about the current type", fo)
    with pytest.raises(PermissionError):
        store.request_reroute("NO-SUCH-RECORD", own, other, "unknown record", fo)
    assert int((store.audit_log()["event"] == "no_permission").sum()) == before + 4


def test_function_owner_cannot_write_before_the_taxonomy_is_loaded(tmp_path, clock):
    s = PersonaStore(tmp_path / "p.sqlite", CFG, clock=clock)  # no scope data: fail closed
    fo = User("fo.digital", "Function Owner, Digital", roles.FUNCTION_OWNER, function="Digital")
    with pytest.raises(PermissionError):
        s.set_status("2026-01-05|S1|IT26", "in progress", fo)


def test_function_owner_sees_flags_of_their_own_issue_types():
    flags = pd.DataFrame({"store_id": ["S1", "S2"], "issue_type_id": ["IT26", "IT08"]})
    fo = User("fo.digital", "Function Owner, Digital", roles.FUNCTION_OWNER, function="Digital")
    out = policy.scope_flags(flags, fo, {"S1": "East", "S2": "West"}, OWNERS)
    assert out["issue_type_id"].tolist() == ["IT26"]
    assert policy.scope_flags(flags, fo, {}, None).empty  # no owner information: nothing, never everything


def test_refused_admin_action_is_checked_before_the_input(store):
    fo = User("fo.hr", "Function Owner, HR", roles.FUNCTION_OWNER, function="HR")
    with pytest.raises(PermissionError):
        store.create_user("bad name!", "x", designation="x", role=roles.ADMIN, by=fo)


def test_audit_log_is_append_only(store):
    import sqlite3

    store.audit("login", ADMIN)
    with sqlite3.connect(store.path) as c:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            c.execute("UPDATE audit_log SET event = 'x'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            c.execute("DELETE FROM audit_log")
    assert "login" in set(store.audit_log()["event"])


def test_view_only_demo_keeps_demo_accounts_from_changing_anything(store, monkeypatch):
    judge = User("judge.demo", "Judge", roles.JUDGE, is_demo=True)
    real_admin = User("admin.real", "Admin", roles.ADMIN)
    monkeypatch.setenv("DEMO_READONLY", "1")
    assert roles.can(judge, "view_audit") and roles.can(judge, "download_brief") and roles.can(judge, "view_as")
    for action in ("acknowledge", "change_status", "request_reroute", "decide_reroute", "manage_users",
                   "correct_label", "link_duplicates"):  # fmt: skip
        assert not roles.can(judge, action), action
    assert roles.can(real_admin, "manage_users")  # real (non-demo) accounts are unaffected
    with pytest.raises(PermissionError):
        store.set_status(K1, "in progress", judge)
    with pytest.raises(PermissionError):
        store.create_user("x.y", PW, designation="x", role=roles.ADMIN, by=judge)
    monkeypatch.setenv("DEMO_READONLY", "0")
    assert roles.can(judge, "manage_users")
