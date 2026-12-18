"""The persona-mode app: sign-in, role-aware navigation, the access check on every page, the onboarding strip.

Every page (persona and existing) is registered so its address resolves, but the navigation itself is hidden and
the sidebar lists only the pages the user may open. Each page runs ``may_open`` again before rendering, so a
typed address shows the no-permission state (and is logged), never the data. Existing pages receive the
policy-scoped context, so they show only the user's scope.
"""

from __future__ import annotations

from functools import partial

from ...product import app as base_app
from ...product.ui import theme as T
from ...product.ui.context import read_json, wider_p1
from ...product.view_model import SYNTHETIC_NOTICE
from ..config import demo_login_enabled, persona_settings
from ..policy import scoped_context
from ..roles import PERSONA_PAGES, ROLE_LABEL, ROLE_LANDING, ROLE_PAGES, User, can, may_open
from ..seed import ensure_demo_users
from ..store import PersonaStore
from . import kit as K
from . import pages as P
from .login import TOKEN_KEY, render_login

# Existing pages that make no sense behind sign-in: the public landing page and the judge walk-through.
NOT_IN_PERSONA_MODE = {"home", "demo"}

ONBOARDING = {
    "Your scope": "This is your scope: {scope}. Everything you see is limited to it, on every page.",
    "Your page": "This is your starting page. The sidebar lists only the pages your role can open.",
    "How you act": "Feedback stays unverified until a person reviews it. Your actions are saved with your username and time.",
}


def _st():
    import streamlit as st

    return st


def _store() -> PersonaStore:
    st = _st()

    @st.cache_resource(show_spinner=False)
    def _open(path: str) -> PersonaStore:
        return PersonaStore()

    from ..store import default_db_path

    return _open(str(default_db_path()))


def _existing() -> dict[str, base_app.PageDef]:
    return {d.key: d for d in base_app.page_defs() if d.key not in NOT_IN_PERSONA_MODE}


def page_title(key: str) -> str:
    if key in PERSONA_PAGES:
        return PERSONA_PAGES[key][0]
    d = _existing().get(key)
    return d.title if d else key


def allowed_pages(user: User) -> list[str]:
    """The page keys ``user`` may open, in sidebar order."""
    keys = [k for k in ROLE_PAGES[user.role] if k != "*"]
    if "*" in ROLE_PAGES[user.role]:
        keys += [k for k in _existing() if k not in keys]
    return keys


def _onboarding(store: PersonaStore, user: User) -> None:
    st = _st()
    if store.is_onboarded(user) or st.session_state.get("_pe_onboard_skip"):
        return
    steps = list(ONBOARDING)
    i = st.session_state.setdefault("_pe_onboard", 0)
    chips = "".join(f'<span class="pe-step{" on" if j == i else ""}">{j + 1}. {k}</span>' for j, k in enumerate(steps))
    with st.container(border=True):
        st.markdown(
            f'<div class="pe-steps">{K.icon("hand-waving")} First sign-in {chips}</div>', unsafe_allow_html=True
        )
        st.markdown(ONBOARDING[steps[i]].format(scope=user.scope_text))
        a, b, _ = st.columns([1, 1, 6])
        last = i == len(steps) - 1
        if a.button("Finish" if last else "Next", key="pe_onb_next", type="primary"):
            if last:
                store.mark_onboarded(user)
            else:
                st.session_state["_pe_onboard"] = i + 1
            st.rerun()
        if b.button("Skip", key="pe_onb_skip"):
            store.mark_onboarded(user)
            st.rerun()


def _log_rule_change(store: PersonaStore, user: User) -> None:
    store.audit("rule_change", user, target="wider P1 rule", on=bool(_st().session_state.get("p1_wide")))


def _sign_out(store: PersonaStore, user: User) -> None:
    st = _st()
    store.sign_out(st.session_state.get(TOKEN_KEY, ""), user)
    for k in (TOKEN_KEY, "_pe_onboard", "_pe_onboard_skip", "_pe_role", "_pe_error", "pe_password", "p1_wide"):
        st.session_state.pop(k, None)
    st.session_state["_pe_notice"] = "logged_out"


def render(key: str, pages: dict) -> None:
    """Render page ``key`` for the signed-in user, or the sign-in page, or the no-permission state."""
    st = _st()
    store = _store()
    user: User | None = st.session_state.get("_pe_user")
    if user is None:
        render_login(store, st.session_state.pop("_pe_notice", ""))
        return
    landing = ROLE_LANDING[user.role]
    if key == "signin":
        st.switch_page(pages[landing])
    existing = _existing()
    if not may_open(user, key, set(existing)):
        store.audit("no_permission", user, target=key)
        P.render_no_permission(user, page_title(key))
        st.page_link(pages[landing], label=f"Go to {page_title(landing)}", icon=":material/arrow_forward:")
        return
    if key == landing:
        _onboarding(store, user)
    ctx = base_app._context()
    week = st.session_state.get("week")
    if week not in ctx.weeks:
        week = ctx.weeks[-1]
    cfg = persona_settings()
    scoped = scoped_context(ctx, user, cfg)
    try:
        if key in PERSONA_PAGES:
            pctx = P.PCtx(user, store, ctx, scoped, week, cfg)
            fn = {
                "exec_overview": P.render_exec_overview,
                "my_store": P.render_my_store,
                "work_queue": P.render_work_queue,
                "reroutes": P.render_reroutes,
                "cc_desk": P.render_cc_desk,
                "duplicates": P.render_duplicates,
                "admin_console": partial(P.render_admin_console, read_json=read_json),
                "users": P.render_users,
                "audit": P.render_audit,
            }[key]
            fn(pctx)
        else:
            base_app.renderers()[key](scoped, week)
    except Exception as exc:  # one page failing must not take the app down; say why in plain words
        K.state("error", f"This page could not load: {exc}. Other pages still work.")


def main() -> None:
    """Streamlit entry point when ``ENABLE_PERSONAS`` is on."""
    st = _st()
    st.set_page_config(
        page_title="Feedback Engine - RT-05", page_icon=str(base_app.ASSETS / "logo_mark.svg"), layout="wide"
    )
    T.inject_css()
    K.inject()
    store = _store()
    ctx = base_app._context()
    if demo_login_enabled() and not st.session_state.get("_pe_seeded"):
        ensure_demo_users(store, ctx.bundle.stores)
        st.session_state["_pe_seeded"] = True

    token = st.session_state.get(TOKEN_KEY, "")
    user, why = store.session_user(token)
    if user is None and token:
        st.session_state.pop(TOKEN_KEY, None)
        st.session_state["_pe_notice"] = why
    st.session_state["_pe_user"] = user

    existing = _existing()
    pages: dict = {}
    landing = ROLE_LANDING[user.role] if user else "signin"
    pages["signin"] = st.Page(
        lambda: render("signin", pages), title="Sign in", url_path="signin", default=landing == "signin"
    )
    for key, (title, _) in PERSONA_PAGES.items():
        pages[key] = st.Page(lambda k=key: render(k, pages), title=title, url_path=key, default=key == landing)
    for key, d in existing.items():
        pages[key] = st.Page(lambda k=key: render(k, pages), title=d.title, url_path=key, default=key == landing)
    st.logo(str(base_app.ASSETS / "logo.svg"), size="large", icon_image=str(base_app.ASSETS / "logo_mark.svg"))
    nav = st.navigation(list(pages.values()), position="hidden")

    if user is not None:
        with st.sidebar:
            st.markdown(
                f"<div class='pe-user'>{K.icon('user-circle')} <b>{K.esc(user.designation)}</b><br>"
                f"<span class='pe-mono'>{K.esc(user.username)} · {K.esc(ROLE_LABEL[user.role])}</span><br>"
                f"<span class='pe-mono'>{K.esc(user.scope_text)}</span>"
                + (f" {K.tag('Demo', '', 'flag')}" if user.is_demo else "")
                + "</div>",
                unsafe_allow_html=True,
            )
            for key in allowed_pages(user):
                st.page_link(pages[key], label=page_title(key))
            st.divider()
            if st.session_state.get("week") not in ctx.weeks:
                st.session_state["week"] = ctx.weeks[-1]
            st.selectbox("Week (Monday)", ctx.weeks, key="week")
            if can(user, "change_rule"):
                st.session_state.setdefault("p1_wide", wider_p1())
                st.toggle("Wider P1 rule (optional)", key="p1_wide", help=base_app.wider_p1_help(),
                          on_change=_log_rule_change, args=(store, user))  # fmt: skip
            st.button("Sign out", on_click=_sign_out, args=(store, user), width="stretch", icon=":material/logout:")
            st.markdown(f"<div class='pe-sidecap'>{K.esc(SYNTHETIC_NOTICE)}</div>", unsafe_allow_html=True)
    nav.run()


__all__ = ["allowed_pages", "main", "render"]
