"""The sign-in page (redesign, DESIGN.md "Sign-in redesign"): a brand panel on the left; on the right one card with
the six roles as a radio-card group, the form, the chosen role's demo account(s) and a slim judge bar.

The chosen role is a hint only: the account's stored role decides the dashboard (``PersonaStore`` and the
shell), and the landing page says so when they differ. Sign-in itself goes through the unchanged
``PersonaStore.sign_in`` and ``sign_in_demo``.
"""

from __future__ import annotations

import base64
import time
from pathlib import Path

from ...product.ui.hero import CSS as HERO_CSS
from ...product.ui.hero import _typewriter
from ..config import demo_login_enabled
from ..roles import (
    ADMIN,
    CALL_CENTRE,
    EXECUTIVE,
    FUNCTION_OWNER,
    FUNCTIONS,
    JUDGE,
    REGIONAL_MANAGER,
    ROLE_ICON,
    ROLE_LABEL,
    ROLES,
    STORE_MANAGER,
)
from ..store import PersonaStore
from . import kit as K
from .lanes import lanes_html

PROMISE = "One sign-in. Six roles, each in its own lane."

TOKEN_KEY = "_pe_token"
CHOSEN_KEY = "_pe_chosen_role"
NOTICE_KEY = "_pe_notice"
GO_HOME_KEY = "_pe_go_home"  # set on every sign-in: the shell opens Home first
NOTICE_SECONDS = 15  # a notice is shown only on the run right after the event, never on a later first load
ROLE_KEY = "pe_lg_role"

# One-line scopes in the role-plus-scope style.
SCOPE = {
    EXECUTIVE: "All five regions",
    REGIONAL_MANAGER: "Your region only",
    STORE_MANAGER: "Your store only",
    FUNCTION_OWNER: "One function, every region",
    CALL_CENTRE: "Call-centre tickets only",
    ADMIN: "All data, users and the audit log",
}
NOTICES = {
    "logged_out": ("info", "You are signed out."),
    "expired": ("info", "Your session ended. Please sign in again."),
}
ASSETS = Path(__file__).resolve().parents[5] / "assets"

# Caps-lock hint: a small listener in the page itself (no data leaves the browser). It shows the hint element
# while Caps Lock is on and focus is in a password field.
CAPS_JS = """
<script>
(function () {
  if (window.__peCaps) return; window.__peCaps = true;
  function upd(e) {
    var hint = document.querySelector('.pe-caps');
    if (!hint || !e.getModifierState) return;
    var on = e.getModifierState('CapsLock') && e.target && e.target.type === 'password';
    hint.classList.toggle('on', !!on);
  }
  document.addEventListener('keydown', upd, true);
  document.addEventListener('keyup', upd, true);
  document.addEventListener('focusout', function () {
    var hint = document.querySelector('.pe-caps'); if (hint) hint.classList.remove('on');
  }, true);
})();
</script>
"""


def _st():
    import streamlit as st

    return st


def _svg_data(name: str) -> str:
    p = K.ICONS / f"{name}.svg"
    return base64.b64encode(p.read_bytes()).decode("ascii") if p.is_file() else ""


def _css() -> str:
    check = _svg_data("check-circle")
    return f"""
<style>
/* No app shell on the sign-in page */
section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"],
[data-testid="stLogo"], [data-testid="stHeaderLogo"] {{ display:none !important; }}
[data-testid="stMainBlockContainer"] {{ max-width:1180px; padding-top:48px !important; }}

/* Brand panel */
.pe-lg-brand {{ padding:40px 0 8px; position:sticky; top:48px; }}
.pe-lg-mark {{ display:flex; align-items:center; gap:10px; font-weight:600; font-size:var(--t16); color:var(--ink); }}
.pe-lg-mark img {{ width:32px; height:32px; }}
.pe-lg-mark span.pe-mono {{ font-family:var(--mono); font-size:var(--t12); color:var(--ink2); font-weight:400; }}
.stMarkdown h1.pe-lg-promise {{ font-size:2.25rem !important; line-height:1.15 !important; letter-spacing:-.025em;
  font-weight:600 !important; color:var(--ink); margin:32px 0 12px !important; padding:0 !important; }}
.pe-lg-sub {{ font-size:var(--t16); color:var(--ink2); line-height:1.55; max-width:44ch; }}
.pe-lg-trust {{ margin-top:24px; display:flex; gap:10px; align-items:flex-start; border-left:3px solid var(--accent);
  padding:4px 0 4px 12px; font-size:var(--t14); color:var(--ink); line-height:1.5; }}
.pe-lg-stage {{ margin-top:32px; }}

/* The card */
.st-key-pe_lg_card {{ background:var(--card); border-radius:8px !important; padding:24px 24px 16px !important; }}
.pe-lg-step {{ font-size:var(--t12); letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); font-weight:600;
  margin:0 0 8px; }}

/* Radio cards: native radio (keyboard, focus, ARIA) restyled; the option wrapper is the card */
.st-key-pe_lg_roles .stElementContainer, .st-key-pe_lg_roles [data-testid="stRadio"] {{ width:100% !important; }}
.st-key-pe_lg_roles [data-testid="stWidgetLabel"] {{ display:none; }}
.st-key-pe_lg_roles [role="radiogroup"] {{ display:grid !important; grid-template-columns:1fr 1fr; grid-auto-rows:1fr; align-items:stretch; gap:8px; width:100%; }}
.st-key-pe_lg_roles [role="radiogroup"] > div {{ position:relative; margin:0 !important; padding:12px 40px 12px 14px;
  border:1px solid var(--line); border-radius:6px; background:var(--card); min-height:64px; height:auto !important; cursor:pointer;
  transition:border-color 150ms var(--ease), transform 120ms var(--ease), background-color 150ms var(--ease); }}
.st-key-pe_lg_roles [role="radiogroup"] > div:hover {{ border-color:var(--line2); }}
.st-key-pe_lg_roles [role="radiogroup"] > div:active {{ transform:scale(.985); }}
.st-key-pe_lg_roles [data-testid="stRadioOption"] {{ position:static; margin:0; padding:0; }}
.st-key-pe_lg_roles [data-testid="stRadioOption"]::before {{ content:""; position:absolute; inset:0; z-index:1; }}
.st-key-pe_lg_roles [data-testid="stRadioOption"] > div > div:first-child {{ display:none; }}
.st-key-pe_lg_roles [data-testid="stRadioOption"] p {{ font-weight:600; font-size:var(--t14); color:var(--ink); margin:0; }}
.st-key-pe_lg_roles [data-testid="stRadioCaption"], .st-key-pe_lg_roles [data-testid="stRadioCaption"] * {{ opacity:1 !important; }}
.st-key-pe_lg_roles [data-testid="stRadioCaption"] {{ padding:2px 0 0; margin:0; }}
.st-key-pe_lg_roles [data-testid="stRadioCaption"] p {{ font-size:var(--t12); color:var(--ink2); margin:0; }}
.st-key-pe_lg_roles [role="radiogroup"] > div:has(input:checked) {{ border-color:var(--accent);
  box-shadow:none; outline:1px solid var(--accent); outline-offset:-2px; background:var(--accent-weak); }}
.st-key-pe_lg_roles [role="radiogroup"] > div::after {{ content:""; position:absolute; top:13px; right:14px; width:18px;
  height:18px; background:var(--accent); -webkit-mask:url("data:image/svg+xml;base64,{check}") center/contain no-repeat;
  mask:url("data:image/svg+xml;base64,{check}") center/contain no-repeat; opacity:0; transform:scale(.6);
  transition:opacity 150ms var(--ease), transform 150ms var(--ease); }}
.st-key-pe_lg_roles [role="radiogroup"] > div:has(input:checked)::after {{ opacity:1; transform:none; }}
.st-key-pe_lg_roles [role="radiogroup"] > div:has(input:checked) [data-testid="stRadioCaption"] p {{ color:var(--ink); }}
.st-key-pe_lg_roles [role="radiogroup"] > div:has(input:focus-visible) {{ outline:2px solid var(--ink); outline-offset:2px; }}

/* Heading that follows the role */
.pe-lg-head {{ margin:24px 0 16px; }}
.pe-lg-head h2 .pe-ico {{ width:20px; height:20px; flex:0 0 20px; margin-right:10px; vertical-align:-4px; color:var(--accent); }}
.pe-lg-head h2 .pe-ico svg {{ width:20px; height:20px; }}
.pe-lg-head h2 {{ font-size:var(--t20) !important; font-weight:600 !important; margin:0 !important; padding:0 !important;
  color:var(--ink); display:flex; gap:8px; align-items:center; }}
.pe-lg-scope {{ font-size:var(--t14); color:var(--ink2); margin-top:4px; }}
.pe-lg-chips {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }}
.pe-lg-chip {{ font-size:var(--t12); border:1px solid var(--line2); border-radius:999px; padding:2px 10px; color:var(--ink);
  display:inline-flex; gap:5px; align-items:center; }}
.pe-lg-chip.hr {{ border-color:var(--accent); }}
.pe-lg-chip .pe-ico svg {{ width:12px; height:12px; }}

/* Form */
.st-key-pe_lg_formbox [data-testid="stForm"] {{ border:0; padding:0; }}
.st-key-pe_lg_formbox button[kind="primaryFormSubmit"] {{ height:44px; font-weight:600; letter-spacing:.01em;
  transition:transform 120ms var(--ease), opacity 150ms var(--ease); }}
.st-key-pe_lg_formbox button[kind="primaryFormSubmit"]:active {{ transform:scale(.98); }}
.stApp[data-test-script-state="running"] .st-key-pe_lg_formbox button[kind="primaryFormSubmit"] {{ pointer-events:none;
  opacity:.75; }}
.stApp[data-test-script-state="running"] .st-key-pe_lg_formbox button[kind="primaryFormSubmit"] p {{ opacity:0; }}
.stApp[data-test-script-state="running"] .st-key-pe_lg_formbox button[kind="primaryFormSubmit"]::after {{
  content:"Signing in"; position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
  font-weight:600; }}
.pe-lg-err {{ font-size:var(--t12); color:var(--accent); margin:-8px 0 8px; }}
.pe-caps {{ font-size:var(--t12); color:var(--ink2); display:flex; gap:6px; align-items:center; height:0; overflow:hidden;
  opacity:0; transform:translateY(-4px); transition:opacity 150ms var(--ease), transform 150ms var(--ease); }}
.pe-caps.on {{ height:auto; opacity:1; transform:none; margin:-4px 0 8px; }}
.pe-lg-forgot {{ font-size:var(--t12); color:var(--ink2); margin:8px 0 0; }}

/* Demo accounts for the chosen role */
.pe-lg-demohead {{ display:flex; justify-content:space-between; align-items:center; margin:20px 0 12px;
  padding-top:16px; border-top:1px solid var(--line); }}
.pe-lg-demohead b {{ font-size:var(--t12); letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); }}
.pe-lg-acct {{ font-size:var(--t14); color:var(--ink); line-height:1.35; }}
.pe-lg-acct .pe-mono {{ font-family:var(--mono); font-size:var(--t12); color:var(--ink2); }}
[class*="st-key-pe_lg_row_"] {{ border:1px solid var(--line); border-radius:6px; padding:10px 10px 10px 14px; margin-bottom:0;
  transition:border-color 150ms var(--ease); }}
[class*="st-key-pe_lg_row_"]:hover {{ border-color:var(--line2); }}
.pe-lg-hint {{ font-size:var(--t14); color:var(--ink2); }}

[class*="st-key-pe_lg_row_"] [data-testid="stHorizontalBlock"], .st-key-pe_lg_judge [data-testid="stHorizontalBlock"] {{
  flex-wrap:nowrap !important; gap:12px; }}
[class*="st-key-pe_lg_row_"] [data-testid="stColumn"], .st-key-pe_lg_judge [data-testid="stColumn"] {{ min-width:0 !important; }}
[class*="st-key-pe_lg_row_"] [data-testid="stColumn"]:last-child {{ flex:0 0 auto !important; width:auto !important; }}
.st-key-pe_lg_judge [data-testid="stColumn"]:last-child {{ flex:0 0 auto !important; width:auto !important; }}
[class*="st-key-pe_lg_demo_"] {{ gap:8px; }}

/* Slim judge bar */
.st-key-pe_lg_judge {{ border-top:1px solid var(--line); margin-top:16px; padding-top:16px; }}
.pe-lg-judge {{ font-size:var(--t14); color:var(--ink2); display:flex; gap:8px; align-items:center; }}
.pe-lg-judge b {{ color:var(--ink); font-weight:600; }}

/* Notices and footer */
.pe-lg-note {{ font-size:var(--t14); border:1px solid var(--line2); border-radius:6px; padding:8px 12px; margin-bottom:16px;
  display:flex; gap:8px; align-items:center; color:var(--ink); }}
.pe-lg-foot {{ font-size:var(--t12); color:var(--ink2); margin-top:32px; text-align:center; }}

/* Motion: transform and opacity only */
@keyframes pe-lg-in {{ from {{ opacity:0; transform:translateY(4px); }} to {{ opacity:1; transform:none; }} }}
@keyframes pe-lg-drop {{ from {{ opacity:0; transform:translateY(-6px); }} to {{ opacity:1; transform:none; }} }}
.pe-lg-head, .pe-lg-brand {{ animation:pe-lg-in 180ms var(--ease) both; }}
[class*="st-key-pe_lg_demo_"], .pe-lg-err, .pe-lg-note {{ animation:pe-lg-drop 200ms var(--ease) both; }}

/* Fit: on a laptop the whole page sits in one screen, centred vertically, with no scroll */
@media (min-width: 901px) {{
  [data-testid="stHeader"] {{ background:transparent; }}
  [data-testid="stMainBlockContainer"] {{ padding:12px 32px !important; }}
  [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{ min-height:calc(100vh - 24px);
    justify-content:center; gap:0; }}
  [data-testid="stHorizontalBlock"]:has(.st-key-pe_lg_card) {{ align-items:center; }}
  .pe-lg-brand {{ padding:0; position:static; }}
  .stMarkdown h1.pe-lg-promise {{ font-size:clamp(1.75rem, 4.2vh, 2.25rem) !important; margin:clamp(12px, 3vh, 28px) 0 10px !important; }}
  .pe-lg-sub {{ font-size:var(--t14); }}
  .pe-lg-trust {{ margin-top:clamp(10px, 2vh, 20px); }}
  .pe-lg-stage {{ margin-top:clamp(10px, 2.4vh, 24px); }}
  .pe-lg-stage svg {{ max-height:max(150px, calc(100vh - 430px)); width:100%; }}
  .pe-lg-stage .fe-note {{ margin-top:4px; }}
  .st-key-pe_lg_card {{ padding:18px 22px 14px !important; }}
  .st-key-pe_lg_card [data-testid="stVerticalBlock"] {{ gap:8px; }}
  .st-key-pe_lg_card [data-testid="stForm"] [data-testid="stVerticalBlock"] {{ gap:10px; }}
  .pe-lg-step {{ margin:0 0 2px; }}
  .st-key-pe_lg_roles [role="radiogroup"] > div {{ padding:7px 34px 7px 12px; min-height:0; }}
  .st-key-pe_lg_roles [data-testid="stRadioOption"] p {{ line-height:1.3; }}
  .st-key-pe_lg_roles [data-testid="stRadioCaption"] {{ padding-top:0; }}
  .st-key-pe_lg_roles [data-testid="stRadioCaption"] p {{ line-height:1.3; }}
  .st-key-pe_lg_roles [role="radiogroup"] > div::after {{ top:10px; right:12px; }}
  .pe-lg-head {{ margin:8px 0 8px; }}
  .pe-lg-head h2 {{ font-size:var(--t16) !important; }}
  .pe-lg-chips {{ margin-top:6px; gap:4px; }}
  .st-key-pe_lg_formbox button[kind="primaryFormSubmit"] {{ height:40px; min-height:40px; }}
  .pe-lg-forgot {{ margin:0; }}
  .pe-lg-demohead {{ margin:4px 0 6px; padding-top:10px; }}
  [class*="st-key-pe_lg_demo_"] {{ gap:6px; }}
  [class*="st-key-pe_lg_demo_"].pe-compact, [class*="st-key-pe_lg_demo_"]:has(.pe-lg-acct.compact) {{ display:grid !important;
    grid-template-columns:1fr 1fr; gap:6px; }}
  [class*="st-key-pe_lg_demo_"]:has(.pe-lg-acct.compact) > div:first-child {{ grid-column:1 / -1; }}
  [class*="st-key-pe_lg_row_"]:has(.pe-lg-acct.compact) {{ padding:5px 6px 5px 10px; }}
  [class*="st-key-pe_lg_row_"] {{ padding:7px 10px 7px 14px; }}
  [class*="st-key-pe_lg_row_"] .stMarkdown, [class*="st-key-pe_lg_row_"] [data-testid="stMarkdownContainer"] {{ margin:0 !important; }}
  .pe-lg-acct.compact {{ line-height:1.25; padding:1px 0; }}
  .pe-lg-acct.compact b {{ display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .pe-lg-acct.compact .pe-mono {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .pe-lg-judge {{ margin:0; line-height:1.3; }}
  .pe-lg-err {{ margin:4px 0 0; }}
  [class*="st-key-pe_lg_row_"] button {{ min-height:30px; padding:2px 10px; }}
  .st-key-pe_lg_judge {{ margin-top:6px; padding-top:10px; }}
  .pe-lg-foot {{ margin-top:10px; text-align:left; max-width:none; }}
}}
@media (max-width: 900px) {{
  [data-testid="stMainBlockContainer"] {{ padding-top:24px !important; }}
  .stMarkdown h1.pe-lg-promise {{ font-size:1.6rem !important; margin:16px 0 8px !important; }}
  .pe-lg-stage {{ margin-top:16px; }}
  .pe-lg-trust {{ margin-top:12px; }}
  .pe-lg-brand {{ padding-top:0; position:static; }}
}}
@media (max-width: 640px) {{ .pe-lg-stage {{ display:none; }} }}
@media (max-width: 520px) {{
  .st-key-pe_lg_roles [role="radiogroup"] {{ grid-template-columns:1fr; }}
  .st-key-pe_lg_card {{ padding:16px !important; }}
}}
@media (prefers-reduced-motion: reduce) {{
  .pe-lg-head, .pe-lg-brand, [class*="st-key-pe_lg_"], .pe-lg-err, .pe-lg-note, .pe-caps,
  .st-key-pe_lg_roles [role="radiogroup"] > div, .st-key-pe_lg_roles [role="radiogroup"] > div::after,
  .st-key-pe_lg_formbox button {{ animation:none !important; transition:none !important; }}
}}
</style>
"""


# ------------------------------------------------------------------------------------------------ actions
def _signed_in(token: str, chosen: str | None) -> None:
    st = _st()
    st.session_state[TOKEN_KEY] = token
    st.session_state[CHOSEN_KEY] = chosen or ""
    st.session_state[GO_HOME_KEY] = True
    for k in ("_pe_error", "_pe_field_errors"):
        st.session_state.pop(k, None)


def _demo_sign_in(store: PersonaStore, username: str, chosen: str | None) -> None:
    st = _st()
    res = store.sign_in_demo(username)
    if res.user:
        _signed_in(res.token, chosen)
    else:
        st.session_state["_pe_error"] = res.reason


def set_notice(kind: str) -> None:
    """Called by the shell on a real sign-out or an expired session: shown once, on the next run only."""
    _st().session_state[NOTICE_KEY] = (kind, time.time())


def _take_notice() -> str:
    raw = _st().session_state.pop(NOTICE_KEY, None)
    if isinstance(raw, tuple) and time.time() - raw[1] <= NOTICE_SECONDS:
        return raw[0]
    return ""


# ------------------------------------------------------------------------------------------------ pieces
def _brand(taxonomy=None) -> None:
    st = _st()
    mark = ASSETS / "logo_mark.svg"
    img = (
        f'<img alt="" src="data:image/svg+xml;base64,{base64.b64encode(mark.read_bytes()).decode()}"/>'
        if mark.is_file()
        else ""
    )
    st.markdown(
        f'<div class="pe-lg-brand"><div class="pe-lg-mark">{img}Feedback Engine <span class="pe-mono">RT-05</span></div>'
        f'<h1 class="pe-lg-promise">{_typewriter(PROMISE)}</h1>'
        '<div class="pe-lg-sub">Every role opens the same week of store feedback, cut to its own scope: a store, '
        "a region, a function or the whole chain.</div>"
        f'<div class="pe-lg-trust">{K.icon("shield-check")}<div>Every action is logged. Each role sees only its scope.</div></div>'
        + f'<div class="pe-lg-stage">{lanes_html()}</div>'
        + "</div>",
        unsafe_allow_html=True,
    )


def _head(role: str | None) -> None:
    st = _st()
    with st.container(key=f"pe_lg_head_{role or 'none'}"):  # a new key per role replays the cross-fade
        if role is None:
            st.markdown(
                '<div class="pe-lg-head"><h2>Sign in</h2>'
                '<div class="pe-lg-scope">Choose a role to see its scope and demo account, or just sign in.</div></div>',
                unsafe_allow_html=True,
            )
            return
        chips = ""
        if role == FUNCTION_OWNER:
            chips = (
                '<div class="pe-lg-chips">'
                + "".join(
                    f'<span class="pe-lg-chip hr">{K.icon("lock-key")}{K.esc(f)} · privacy-restricted</span>'
                    if f == "HR"
                    else f'<span class="pe-lg-chip">{K.esc(f)}</span>'
                    for f in FUNCTIONS
                )
                + "</div>"
            )
        st.markdown(
            f'<div class="pe-lg-head"><h2>{K.icon(ROLE_ICON[role])}Signing in as {K.esc(ROLE_LABEL[role])}</h2>'
            f'<div class="pe-lg-scope">{K.esc(SCOPE[role])}</div>{chips}</div>',
            unsafe_allow_html=True,
        )


def _form(store: PersonaStore, role: str | None) -> None:
    st = _st()
    errs: dict = st.session_state.get("_pe_field_errors", {})
    with st.container(key="pe_lg_formbox"), st.form("pe_lg_form", border=False):
        c_user, c_pass = st.columns(2)  # side by side on a laptop (keeps the page to one screen); stacked on a phone
        with c_user:
            username = st.text_input(
                "Username", key="pe_username", autocomplete="username", placeholder="e.g. sm.st-b1hrp"
            )
            if errs.get("username"):
                st.markdown(
                    f'<div class="pe-lg-err" role="alert">{K.esc(errs["username"])}</div>', unsafe_allow_html=True
                )
        with c_pass:
            password = st.text_input("Password", type="password", key="pe_password", autocomplete="current-password")
            st.markdown(
                f'<div class="pe-caps" aria-live="polite">{K.icon("warning")}Caps Lock is on</div>',
                unsafe_allow_html=True,
            )
            if errs.get("password"):
                st.markdown(
                    f'<div class="pe-lg-err" role="alert">{K.esc(errs["password"])}</div>', unsafe_allow_html=True
                )
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        field_errors = {}
        if not username.strip():
            field_errors["username"] = "Enter your username."
        if not password:
            field_errors["password"] = "Enter your password."
        st.session_state["_pe_field_errors"] = field_errors
        st.session_state.pop("_pe_error", None)
        if not field_errors:
            res = store.sign_in(username, password)
            if res.user:
                _signed_in(res.token, role)
                st.rerun()
            st.session_state["_pe_error"] = res.reason
        st.rerun()
    if st.session_state.get("_pe_error"):
        with st.container(key="pe_lg_error"):
            K.state("error", st.session_state["_pe_error"])
    st.markdown(
        '<div class="pe-lg-forgot">Forgot your password? Ask an admin to set a new one.</div>', unsafe_allow_html=True
    )
    st.html(CAPS_JS, unsafe_allow_javascript=True)


def _demo(store: PersonaStore, role: str | None, one_click: bool) -> None:
    st = _st()
    demos = [u for u in store.demo_users() if u.role != JUDGE]
    if not demos:
        return
    if role is None:
        st.markdown(
            '<div class="pe-lg-demohead"><b>Demo accounts</b></div>'
            '<div class="pe-lg-hint">Choose a role above to see its demo account.</div>',
            unsafe_allow_html=True,
        )
        return
    mine = [u for u in demos if u.role == role]
    with st.container(key=f"pe_lg_demo_{role}"):
        st.markdown(
            f'<div class="pe-lg-demohead"><b>Demo account{"s" if len(mine) != 1 else ""}</b>'
            f"{K.tag('Demo data only', 'warn', 'flag')}</div>",
            unsafe_allow_html=True,
        )
        compact = len(mine) > 2  # several accounts (Function Owner): a two-column grid of short rows
        for u in mine:
            with st.container(key=f"pe_lg_row_{u.username.replace('.', '_')}"):
                a, b = st.columns([3, 1], vertical_alignment="center")
                if compact:
                    name = u.designation.split(", ", 1)[-1]
                    a.markdown(
                        f'<div class="pe-lg-acct compact" title="{K.esc(u.designation)} · {K.esc(u.scope_text)}">'
                        f'<b>{K.esc(name)}</b><div class="pe-mono">{K.esc(u.username)}</div></div>',
                        unsafe_allow_html=True,
                    )
                else:
                    a.markdown(
                        f'<div class="pe-lg-acct"><b>{K.esc(u.designation)}</b><div class="pe-mono">{K.esc(u.username)} · '
                        f"{K.esc(u.scope_text)}</div></div>",
                        unsafe_allow_html=True,
                    )
                if one_click:
                    b.button("Sign in", key=f"pe_demo_{u.username}", on_click=_demo_sign_in, width="stretch",
                             args=(store, u.username, role))  # fmt: skip
                else:
                    b.button("Use", key=f"pe_fill_{u.username}", on_click=_fill, args=(u.username,), width="stretch")


def _fill(username: str) -> None:
    _st().session_state["pe_username"] = username


def _judge_bar(store: PersonaStore, one_click: bool) -> None:
    st = _st()
    judge = next((u for u in store.demo_users() if u.role == JUDGE), None)
    if judge is None:
        return
    with st.container(key="pe_lg_judge"):
        a, b = st.columns([3, 2], vertical_alignment="center")
        a.markdown(
            f'<div class="pe-lg-judge">{K.icon("identification-badge")}<span><b>Judging?</b> One account sees every page.</span></div>',
            unsafe_allow_html=True,
        )
        if one_click:
            b.button("Sign in as the judge", key="pe_demo_judge", on_click=_demo_sign_in, args=(store, judge.username, None),
                     width="stretch", icon=":material/arrow_forward:")  # fmt: skip
        else:
            b.button(
                f"Use {judge.username}", key="pe_fill_judge", on_click=_fill, args=(judge.username,), width="stretch"
            )


# ------------------------------------------------------------------------------------------------ page
def render_login(store: PersonaStore, notice: str = "", taxonomy=None) -> None:
    """The sign-in page. ``notice`` is accepted for compatibility; notices now come from ``set_notice``."""
    st = _st()
    st.markdown(_css() + HERO_CSS, unsafe_allow_html=True)
    one_click = demo_login_enabled()
    notice = _take_notice() or (notice if notice in NOTICES and notice != "logged_out" else "")
    left, _, right = st.columns([5, 1, 6], vertical_alignment="top")
    with left:
        _brand(taxonomy)
        st.markdown(
            '<div class="pe-lg-foot">Feedback shown here is unverified customer and staff feedback until a person reviews it. '
            "RT-05 data is synthetic (organiser-generated). Demo accounts are for demonstration only.</div>",
            unsafe_allow_html=True,
        )
    with right, st.container(border=True, key="pe_lg_card"):
        if notice in NOTICES:
            st.markdown(f'<div class="pe-lg-note" role="status">{K.icon("info")}{K.esc(NOTICES[notice][1])}</div>',
                        unsafe_allow_html=True)  # fmt: skip
        st.markdown('<div class="pe-lg-step">Choose your role</div>', unsafe_allow_html=True)
        with st.container(key="pe_lg_roles"):
            role = st.radio(
                "Choose your role",
                ROLES,
                index=None,
                key=ROLE_KEY,
                format_func=ROLE_LABEL.get,
                captions=[SCOPE[r] for r in ROLES],
            )
        _head(role)
        _form(store, role)
        _demo(store, role, one_click)
        _judge_bar(store, one_click)


def mismatch_line(chosen: str, actual: str, username: str) -> str:
    """The plain-words note on the landing page when the chosen card and the account's role differ."""
    return (
        f"You chose {ROLE_LABEL.get(chosen, chosen)}; {username} is a {ROLE_LABEL.get(actual, actual)} account, "
        f"so this is the {ROLE_LABEL.get(actual, actual)} view."
    )
