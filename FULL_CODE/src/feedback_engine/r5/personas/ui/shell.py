"""The persona-mode app: sign-in, role-aware navigation, the access check on every page, the onboarding strip,
and the judge account's "view as" preview.

Every page (persona and existing) is registered so its address resolves, but the navigation itself is hidden and
the sidebar lists only the pages the user may open. Each page runs ``may_open`` again before rendering, so a
typed address shows the no-permission state (and is logged), never the data. Existing pages receive the
policy-scoped context, so they show only the user's scope.

The judge account (demo only) opens every page. When it previews a role ("view as"), the effective user takes
that role and scope, so the pages, the data and the HR rule are exactly that role's; actions stay recorded under
the judge's username.
"""

from __future__ import annotations

from functools import partial

from ...product import app as base_app
from ...product.ui import demo as judge_demo
from ...product.ui import theme as T
from ...product.ui.context import read_json, wider_p1
from ...product.view_model import SYNTHETIC_NOTICE
from ..config import demo_login_enabled, demo_readonly, persona_settings
from ..policy import scoped_context
from ..roles import (
    CALL_CENTRE,
    FUNCTION_OWNER,
    JUDGE,
    PERSONA_PAGES,
    ROLE_ICON,
    ROLE_LABEL,
    ROLE_LANDING,
    ROLE_PAGES,
    STORE_MANAGER,
    User,
    can,
    may_open,
)
from ..seed import ensure_demo_users
from ..store import PersonaStore
from . import kit as K
from . import pages as P
from .home import render_persona_home
from .login_v2 import CHOSEN_KEY, GO_HOME_KEY, TOKEN_KEY, mismatch_line, render_login, set_notice

# Existing pages that make no sense behind sign-in for a working role: the public landing page and the judge
# walk-through. The judge account keeps both.
NOT_IN_PERSONA_MODE = {"home", "demo"}  # "home" is still opened for every role below, scoped (HOME)
HOME = "home"  # every sign-in lands here first
VIEW_AS_KEY = "_pe_view_as"

ONBOARDING = {
    "Your scope": "This is your scope: {scope}. Everything you see is limited to it, on every page.",
    "Your page": "This is your starting page. The sidebar lists only the pages your role can open.",
    "How you act": "Feedback stays unverified until a person reviews it. Your actions are saved with your username and time.",
}
# For the judge's all-access view: whose scope a scoped persona page shows.
PAGE_PERSONA_ROLE = {
    "my_store": STORE_MANAGER,
    "work_queue": FUNCTION_OWNER,
    "cc_desk": CALL_CENTRE,
    "duplicates": CALL_CENTRE,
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


def _existing(user: User | None = None) -> dict[str, base_app.PageDef]:
    judge = user is not None and user.role == JUDGE
    return {d.key: d for d in base_app.page_defs() if judge or d.key not in NOT_IN_PERSONA_MODE}


def page_title(key: str) -> str:
    if key in PERSONA_PAGES:
        return PERSONA_PAGES[key][0]
    d = {x.key: x for x in base_app.page_defs()}.get(key)
    return d.title if d else key


def allowed_pages(user: User) -> list[str]:
    """The page keys ``user`` may open, in sidebar order."""
    keys = [k for k in ROLE_PAGES[user.role] if k != "*"]
    if "*" in ROLE_PAGES[user.role]:
        keys += [k for k in _existing(user) if k not in keys]
    return [HOME, *[k for k in keys if k != HOME]]


def _may_open(user: User, key: str) -> bool:
    return key == HOME or may_open(user, key, set(_existing(user)))


# judge view-as
def as_role(judge: User, persona: User) -> User:
    """The judge seen through ``persona``'s role and scope (actions still carry the judge's username)."""
    return User(
        judge.username,
        f"Judge viewing as {persona.designation}",
        persona.role,
        persona.region,
        persona.store_id,
        persona.function,
        True,
    )


def _personas(store: PersonaStore) -> list[User]:
    return [u for u in store.demo_users() if u.role != JUDGE]


def _page_user(store: PersonaStore, user: User, key: str) -> User:
    """In the judge's all-access view, a scoped persona page shows the first demo persona of that role."""
    if user.role != JUDGE or key not in PAGE_PERSONA_ROLE:
        return user
    persona = next((u for u in _personas(store) if u.role == PAGE_PERSONA_ROLE[key]), None)
    return as_role(user, persona) if persona else user


def _set_view_as(store: PersonaStore, judge: User, username: str) -> None:
    st = _st()
    st.session_state[VIEW_AS_KEY] = username
    store.audit("view_as", judge, target=username or "all access")
    persona = store.get_user(username) if username else None
    st.session_state["_goto"] = ROLE_LANDING[persona.role] if persona else "judge_hub"


def _view_as_changed(store: PersonaStore, judge: User) -> None:
    st = _st()
    _set_view_as(store, judge, st.session_state.get("pe_view_as_pick") or "")


# helpers
def _onboarding(store: PersonaStore, user: User) -> None:
    st = _st()
    if store.is_onboarded(user) or st.session_state.get("_pe_onboard_skip"):
        return
    steps = list(ONBOARDING)
    i = st.session_state.setdefault("_pe_onboard", 0)
    chips = "".join(f'<span class="pe-step{" on" if j == i else ""}">{j + 1}. {k}</span>' for j, k in enumerate(steps))
    with st.container(border=True, key="pe_onboarding"):
        st.markdown(
            f'<div class="pe-steps">{K.icon("hand-waving")} <b>First sign-in</b> {chips}</div>', unsafe_allow_html=True
        )
        st.markdown(
            f"<div class='pe-onb-text'>{K.esc(ONBOARDING[steps[i]].format(scope=user.scope_text))}</div>",
            unsafe_allow_html=True,
        )
        a, b, _ = st.columns([1, 1, 6])
        last = i == len(steps) - 1
        if a.button("Finish" if last else "Next", key="pe_onb_next", type="primary", width="stretch"):
            if last:
                store.mark_onboarded(user)
            else:
                st.session_state["_pe_onboard"] = i + 1
            st.rerun()
        if b.button("Skip", key="pe_onb_skip", width="stretch"):
            store.mark_onboarded(user)
            st.rerun()


def _log_rule_change(store: PersonaStore, user: User) -> None:
    store.audit("rule_change", user, target="wider P1 rule", on=bool(_st().session_state.get("p1_wide")))


def _sign_out(store: PersonaStore, user: User) -> None:
    st = _st()
    store.sign_out(st.session_state.get(TOKEN_KEY, ""), user)
    for k in (TOKEN_KEY, "_pe_onboard", "_pe_onboard_skip", "_pe_role", "_pe_error", "pe_password", "p1_wide", "pe_lg_role", "_pe_field_errors",
              VIEW_AS_KEY, "pe_view_as_pick", "demo_step"):  # fmt: skip
        st.session_state.pop(k, None)
    set_notice("logged_out")


def _preview_banner(store: PersonaStore, real: User, user: User) -> None:
    st = _st()
    if real.role != JUDGE or not st.session_state.get(VIEW_AS_KEY):
        return
    a, b = st.columns([5, 1], vertical_alignment="center")
    a.markdown(
        f"<div class='pe-preview'>{K.icon('eye-slash')} <b>Preview:</b> {K.esc(ROLE_LABEL[user.role])} · "
        f"{K.esc(user.scope_text)}. Pages, data and the HR rule are exactly what this role sees.</div>",
        unsafe_allow_html=True,
    )
    b.button(
        "Back to all access", key="pe_preview_exit", on_click=_set_view_as, args=(store, real, ""), width="stretch"
    )


# one page
def render(key: str, pages: dict) -> None:
    """Render page ``key`` for the signed-in user, or the sign-in page, or the no-permission state."""
    st = _st()
    store = _store()
    user: User | None = st.session_state.get("_pe_user")
    real: User | None = st.session_state.get("_pe_real", user)
    if user is None:
        render_login(store)
        return
    landing = ROLE_LANDING[user.role]
    if key in ("signin", "login") or (st.session_state.pop(GO_HOME_KEY, False) and key != HOME):
        st.switch_page(pages[HOME])  # every sign-in opens Home first
    _preview_banner(store, real, user)
    chosen = st.session_state.pop(CHOSEN_KEY, "")
    if chosen and chosen != user.role and real is not None and real.role != JUDGE:
        K.state("info", mismatch_line(chosen, user.role, user.username))
    if not _may_open(user, key):
        store.audit("no_permission", user, target=key)
        P.render_no_permission(user, page_title(key))
        if landing in pages:
            st.page_link(pages[landing], label=f"Go to {page_title(landing)}", icon=":material/arrow_forward:")
        return
    ctx = base_app._context()
    if real and real.role == JUDGE:
        judge_demo.bar(ctx)  # the guided walk-through bar, when the judge has started it
    if key == landing and not (real and real.role == JUDGE):  # the judge account gets the hub, not the strip
        _onboarding(store, user)
    week = st.session_state.get("week")
    if week not in ctx.weeks:
        week = ctx.weeks[-1]
    cfg = persona_settings()
    if not store.owners:  # what the store checks a function owner's writes against (taxonomy and predictions)
        t = ctx.bundle.taxonomy
        store.set_scope_data(
            dict(zip(t["issue_type_id"], t["owner_function"], strict=False)),
            dict(zip(ctx.predictions["feedback_id"], ctx.predictions["issue_type_id"], strict=False)),
        )
    page_user = _page_user(store, user, key)
    scoped = scoped_context(ctx, page_user, cfg)
    try:
        if key == HOME and user.role != JUDGE:  # the judge's all-access view keeps the full Home page
            links = [(k, page_title(k)) for k in allowed_pages(user) if k != HOME]
            render_persona_home(P.PCtx(page_user, store, ctx, scoped, week, cfg), links, _go)
        elif key in PERSONA_PAGES:
            pctx = P.PCtx(page_user, store, ctx, scoped, week, cfg)
            fn = {
                "judge_hub": partial(P.render_judge_hub, personas=_personas(store),
                                     on_view_as=partial(_set_view_as, store, user),
                                     on_start_demo=partial(judge_demo.start, ctx), pages=pages),
                "exec_overview": P.render_exec_overview,
                "my_store": P.render_my_store,
                "work_queue": P.render_work_queue,
                "reroutes": P.render_reroutes,
                "cc_desk": P.render_cc_desk,
                "duplicates": P.render_duplicates,
                "admin_console": partial(P.render_admin_console, read_json=read_json),
                "users": P.render_users,
                "audit": P.render_audit,
            }[key]  # fmt: skip
            if page_user is not user:
                K.state(
                    "info",
                    f"All-access view: this page shows the demo {page_user.designation.removeprefix('Judge viewing as ')} scope ({page_user.scope_text}). Use View as to preview any role exactly.",
                )
            fn(pctx)
        else:
            base_app.renderers()[key](scoped, week)
    except Exception as exc:  # one page failing must not take the app down; say why in plain words
        K.state("error", f"This page could not load: {exc}. Other pages still work.")


def _go(key: str) -> None:
    _st().session_state["_goto"] = key


# sidebar
def _nav_group(title: str) -> None:
    _st().markdown(f"<div class='pe-navhead'>{K.esc(title)}</div>", unsafe_allow_html=True)


def _sidebar(store: PersonaStore, ctx, real: User, user: User, pages: dict) -> None:
    st = _st()
    with st.sidebar:
        meta = (
            real.scope_text
            if real.designation == ROLE_LABEL[real.role]
            else f"{ROLE_LABEL[real.role]} · {real.scope_text}"
        )
        st.markdown(
            f"<div class='pe-user'><div class='pe-user-top'>{K.icon(ROLE_ICON[real.role])} <b>{K.esc(real.designation)}</b></div>"
            f"<div class='pe-mono'>{K.esc(real.username)}</div><div class='pe-mono'>{K.esc(meta)}</div>"
            + (f"<div class='pe-user-tags'>{K.tag('Demo account', '', 'flag')}</div>" if real.is_demo else "")
            + "</div>",
            unsafe_allow_html=True,
        )
        if real.role == JUDGE:
            personas = _personas(store)
            options = ["", *[u.username for u in personas]]
            labels = {
                "": "All access (judge)",
                **{u.username: u.designation for u in personas},
            }
            current = st.session_state.get(VIEW_AS_KEY, "")
            st.session_state["pe_view_as_pick"] = current if current in options else ""
            st.selectbox("View as", options, format_func=labels.get, key="pe_view_as_pick",
                         on_change=_view_as_changed, args=(store, real),
                         help="Preview any role with its real pages, scope and HR rule, without signing out.")  # fmt: skip
        keys = allowed_pages(user)
        _nav_group("Start")
        st.page_link(pages[HOME], label="Home")
        persona_keys = [k for k in keys if k in PERSONA_PAGES]
        other = [k for k in keys if k not in PERSONA_PAGES and k != HOME]
        _nav_group("Your pages" if user.role != JUDGE else "Judge")
        for k in persona_keys:
            st.page_link(pages[k], label=page_title(k))
        if other:
            _nav_group("Dashboard")
            for k in other:
                st.page_link(pages[k], label=page_title(k))
        st.divider()
        if st.session_state.get("week") not in ctx.weeks:
            st.session_state["week"] = ctx.weeks[-1]
        st.selectbox("Week (Monday)", ctx.weeks, key="week")
        if can(user, "change_rule"):
            st.session_state.setdefault("p1_wide", wider_p1())
            st.toggle("Wider P1 rule (optional)", key="p1_wide", help=base_app.wider_p1_help(),
                      on_change=_log_rule_change, args=(store, user))  # fmt: skip
        st.button("Sign out", on_click=_sign_out, args=(store, real), width="stretch", icon=":material/logout:")
        if real is not None and real.is_demo and demo_readonly():
            st.caption("View-only demo: saving, assigning and user changes are switched off.")
        st.markdown(f"<div class='pe-sidecap'>{K.esc(SYNTHETIC_NOTICE)}</div>", unsafe_allow_html=True)


# entry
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
    real, why = store.session_user(token)
    if real is None and token:
        st.session_state.pop(TOKEN_KEY, None)
        if why == "expired":
            set_notice("expired")
    user = real
    if real is not None and real.role == JUDGE and st.session_state.get(VIEW_AS_KEY):
        persona = store.get_user(st.session_state[VIEW_AS_KEY])
        if persona is not None and persona.is_demo and persona.role != JUDGE:
            user = as_role(real, persona)
        else:
            st.session_state.pop(VIEW_AS_KEY, None)
    st.session_state["_pe_user"] = user
    st.session_state["_pe_real"] = real

    pages: dict = {}
    landing = HOME if user else "signin"
    pages["signin"] = st.Page(
        lambda: render("signin", pages), title="Sign in", url_path="signin", default=landing == "signin"
    )
    for key, (title, _) in PERSONA_PAGES.items():
        pages[key] = st.Page(lambda k=key: render(k, pages), title=title, url_path=key, default=key == landing)
    for d in base_app.page_defs():
        pages[d.key] = st.Page(
            lambda k=d.key: render(k, pages), title=d.title, url_path=d.key, default=d.key == landing
        )
    pages["login"] = st.Page(lambda: render("login", pages), title="Sign in", url_path="login")  # alias of /signin
    if user is not None:  # no logo, so no sidebar shell, on the sign-in page
        st.logo(str(base_app.ASSETS / "logo.svg"), size="large", icon_image=str(base_app.ASSETS / "logo_mark.svg"))
    nav = st.navigation(list(pages.values()), position="hidden")
    goto = st.session_state.pop("_goto", None)  # set by the judge walk-through and by "view as"
    if user is not None and goto in pages and goto != (nav.url_path or landing):
        st.switch_page(pages[goto])
    if user is not None:
        _sidebar(store, ctx, real, user, pages)
    nav.run()


__all__ = ["allowed_pages", "as_role", "main", "render"]
