"""The shared sign-in page: role cards, the sign-in form and the demo accounts panel for judges."""

from __future__ import annotations

from ..config import demo_login_enabled
from ..roles import ROLE_ICON, ROLE_LABEL, ROLE_SUMMARY, ROLES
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
    else:
        st.session_state["_pe_error"] = res.reason


def render_login(store: PersonaStore, notice: str = "") -> None:
    st = _st()
    st.markdown(
        '<div class="pe-head"><div><div class="pe-eyebrow">' + K.icon("sign-in") + "Feedback Engine</div>"
        '<h1 class="pe-title">Sign in to Feedback Engine</h1>'
        '<div class="pe-purpose">Store and customer feedback, classified, routed to the team that owns it and '
        "escalated when it is a safety risk. Each role sees its own scope.</div></div></div>",
        unsafe_allow_html=True,
    )
    if NOTICES.get(notice):
        K.state("info", NOTICES[notice])

    K.block(
        "Choose your role",
        "Picking a role filters the demo accounts; it grants nothing by itself.",
        "identification-badge",
    )
    chosen = st.session_state.get("_pe_role")
    for row in (ROLES[:3], ROLES[3:]):
        cols = st.columns(3)
        for col, role in zip(cols, row, strict=True):
            with col:
                on = " on" if chosen == role else ""
                st.markdown(
                    f'<div class="pe-rolecard{on}"><div class="pe-rolecard-name">{K.icon(ROLE_ICON[role])}'
                    f"{K.esc(ROLE_LABEL[role])}</div><div class='pe-rolecard-sum'>{K.esc(ROLE_SUMMARY[role])}</div></div>",
                    unsafe_allow_html=True,
                )
                st.button(
                    "Selected" if on else "Select",
                    key=f"pe_role_{role}",
                    on_click=_choose_role,
                    args=(role,),
                    help=f"Show the {ROLE_LABEL[role]} demo accounts",
                    width="stretch",
                )

    left, right = st.columns([2, 3], gap="large")
    with left:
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

    with right:
        one_click = demo_login_enabled()
        K.block(
            "Demo accounts",
            "Demo data only. "
            + ("One click signs you in." if one_click else "Click to fill the username; the password is set locally."),
            "users",
        )
        demos = [u for u in store.demo_users() if not chosen or u.role == chosen]
        if not demos:
            K.state(
                "empty",
                "No demo accounts yet. Run FULL_CODE/scripts/r5/seed_demo_users.py, or turn on ENABLE_DEMO_LOGIN.",
            )
        for u in demos:
            a, b = st.columns([3, 2], vertical_alignment="center")
            a.markdown(
                f"<div class='pe-user'>{K.icon(ROLE_ICON[u.role])} <b>{K.esc(u.designation)}</b><br>"
                f"<span class='pe-mono'>{K.esc(u.username)} · {K.esc(u.scope_text)}</span> {K.tag('Demo', '', 'flag')}</div>",
                unsafe_allow_html=True,
            )
            if one_click:
                b.button(
                    "Sign in",
                    key=f"pe_demo_{u.username}",
                    on_click=_demo_sign_in,
                    args=(store, u.username),
                    help=f"Sign in as the demo {u.designation}",
                    width="stretch",
                )
            else:
                b.button(
                    "Use this username",
                    key=f"pe_fill_{u.username}",
                    on_click=_fill,
                    args=(u.username,),
                    width="stretch",
                )

    st.markdown(
        '<div class="pe-foot">Feedback shown here is unverified customer and staff feedback until a person reviews it. '
        "RT-05 data is synthetic (organiser-generated).</div>",
        unsafe_allow_html=True,
    )
