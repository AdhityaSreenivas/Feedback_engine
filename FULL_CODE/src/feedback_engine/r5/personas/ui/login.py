"""The shared sign-in page: the judge account first, the sign-in form, role cards and the demo accounts panel."""

from __future__ import annotations

from ..config import demo_login_enabled
from ..roles import JUDGE, ROLE_ICON, ROLE_LABEL, ROLE_SUMMARY, ROLES
from ..store import PersonaStore
from . import kit as K

TOKEN_KEY = "_pe_token"
NOTICES = {
    "expired": "Your session ended, please sign in again.",
    "signed_out": "",
    "logged_out": "You are signed out.",
}


def _st():
    import streamlit as st

    return st


def _choose_role(role: str) -> None:
    st = _st()
    st.session_state["_pe_role"] = None if st.session_state.get("_pe_role") == role else role


def _fill(username: str) -> None:
    _st().session_state["pe_username"] = username


def _demo_sign_in(store: PersonaStore, username: str) -> None:
    st = _st()
    res = store.sign_in_demo(username)
    if res.user:
        st.session_state[TOKEN_KEY] = res.token
        st.session_state.pop("_pe_error", None)
    else:
        st.session_state["_pe_error"] = res.reason


def _judge_card(store: PersonaStore, one_click: bool) -> None:
    st = _st()
    judge = next((u for u in store.demo_users() if u.role == JUDGE), None)
    with st.container(border=True, key="pe_judge_card"):
        st.markdown(
            f"<div class='pe-judge-title'>{K.icon('identification-badge')} For judges: one account with every feature</div>"
            "<div class='pe-rolecard-sum'>Every page, the guided twelve-step walk-through, and a preview of each role with "
            "its real pages, scope and HR rule. Demo data only.</div>",
            unsafe_allow_html=True,
        )
        if judge is None:
            K.state("empty", "The judge account is created when ENABLE_DEMO_LOGIN is on, or by the seed script.")
        elif one_click:
            st.button("Sign in as the judge", key="pe_demo_judge", type="primary", on_click=_demo_sign_in,
                      args=(store, judge.username), icon=":material/login:")  # fmt: skip
        else:
            st.button(f"Use {judge.username}", key="pe_fill_judge", on_click=_fill, args=(judge.username,))


def _signin_form(store: PersonaStore) -> None:
    st = _st()
    with st.container(border=True, key="pe_signin_card"):
        K.block("Sign in", "Username and password.", "lock-key")
        with st.form("pe_signin", border=False):
            username = st.text_input("Username", key="pe_username", autocomplete="username")
            password = st.text_input("Password", type="password", key="pe_password", autocomplete="current-password")
            submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
        if submitted:
            res = store.sign_in(username, password)
            if res.user:
                st.session_state[TOKEN_KEY] = res.token
                st.session_state.pop("_pe_error", None)
                st.rerun()
            st.session_state["_pe_error"] = res.reason
        if st.session_state.get("_pe_error"):
            K.state("error", st.session_state["_pe_error"])


def render_login(store: PersonaStore, notice: str = "") -> None:
    st = _st()
    one_click = demo_login_enabled()
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.markdown(
            "<div class='pe-hero'><div class='pe-eyebrow'>" + K.icon("sign-in") + "Feedback Engine · RT-05</div>"
            '<h1 class="pe-title pe-hero-title">Sign in to Feedback Engine</h1>'
            "<div class='pe-purpose'>Store and customer feedback, classified, routed to the team that owns it and "
            "escalated when it is a safety risk. Each role sees its own scope, and every action is logged.</div></div>",
            unsafe_allow_html=True,
        )
        if NOTICES.get(notice):
            K.state("info", NOTICES[notice])
        _judge_card(store, one_click)
    with right:
        _signin_form(store)

    K.block(
        "Or choose a role",
        "Picking a role filters the demo accounts below; it grants nothing by itself.",
        "identification-badge",
    )
    chosen = st.session_state.get("_pe_role")
    for row in (ROLES[:3], ROLES[3:]):
        cols = st.columns(3, gap="small")
        for col, role in zip(cols, row, strict=True):
            on = chosen == role
            with col, st.container(border=True, key=f"pe_rc_{role}{'_on' if on else ''}"):
                st.markdown(
                    f"<div class='pe-rolecard-name'>{K.icon(ROLE_ICON[role])}{K.esc(ROLE_LABEL[role])}</div>"
                    f"<div class='pe-rolecard-sum'>{K.esc(ROLE_SUMMARY[role])}</div>",
                    unsafe_allow_html=True,
                )
                st.button("Selected" if on else "Select", key=f"pe_role_{role}", on_click=_choose_role, args=(role,),
                          help=f"Show the {ROLE_LABEL[role]} demo accounts", type="primary" if on else "secondary")  # fmt: skip

    K.block(
        "Demo accounts",
        "Demo data only. "
        + ("One click signs you in." if one_click else "Click to fill the username; the password is set locally."),
        "users",
    )
    demos = [u for u in store.demo_users() if u.role != JUDGE and (not chosen or u.role == chosen)]
    if not demos:
        K.state(
            "empty", "No demo accounts yet. Run FULL_CODE/scripts/r5/seed_demo_users.py, or turn on ENABLE_DEMO_LOGIN."
        )
    cols = st.columns(2, gap="small")
    for i, u in enumerate(demos):
        with cols[i % 2], st.container(border=True, key=f"pe_da_{i}"):
            a, b = st.columns([3, 1], vertical_alignment="center")
            a.markdown(
                f"<div class='pe-acct'>{K.icon(ROLE_ICON[u.role])} <b>{K.esc(u.designation)}</b>"
                f"<div class='pe-mono'>{K.esc(u.username)} · {K.esc(u.scope_text)}</div></div>",
                unsafe_allow_html=True,
            )
            if one_click:
                b.button("Sign in", key=f"pe_demo_{u.username}", on_click=_demo_sign_in, args=(store, u.username),
                         help=f"Sign in as the demo {u.designation}", width="stretch")  # fmt: skip
            else:
                b.button("Use", key=f"pe_fill_{u.username}", on_click=_fill, args=(u.username,), width="stretch",
                         help=f"Fill the username {u.username}")  # fmt: skip

    st.markdown(
        '<div class="pe-foot">Feedback shown here is unverified customer and staff feedback until a person reviews it. '
        "RT-05 data is synthetic (organiser-generated). Demo accounts are for demonstration only.</div>",
        unsafe_allow_html=True,
    )
