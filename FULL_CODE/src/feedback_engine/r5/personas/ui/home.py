"""Home for a signed-in role: the animated hero of the public Home page, with numbers from the role's own scope.

Every sign-in lands here first. The judge in all-access view gets the full Home page instead (the shell decides).
Nothing here widens access: the figures come from ``PCtx.scoped`` (the same scoped data every persona page uses),
no feedback text is shown at all (so HR text cannot appear), and the buttons lead only to pages the role may open.
"""

from __future__ import annotations

import pandas as pd

from ...product.ui import theme as T
from ...product.ui.hero import CSS as HERO_CSS
from ...product.ui.hero import _stage, _typewriter
from ..roles import ROLE_LABEL, ROLE_SUMMARY
from . import kit as K

HEADLINE = "Turn store chatter into a weekly action list."


def _st():
    import streamlit as st

    return st


def scoped_numbers(p) -> dict:
    """This week's headline counts inside the user's scope (counts only, never text)."""
    df = p.week_records()
    flags = p.scoped.flags
    if "as_of_week_start" in flags.columns:
        flags = flags[pd.to_datetime(flags["as_of_week_start"]) == pd.Timestamp(p.week)]
    act = pd.to_numeric(df["actionable"], errors="coerce").fillna(0).eq(1) if len(df) else pd.Series(dtype=bool)
    return {
        "records": len(df),
        "actionable": int(act.sum()),
        "high_or_critical": int(df["high_or_critical"].sum()) if len(df) else 0,
        "p1": int(df["p1"].sum()) if len(df) else 0,
        "flags": len(flags),
    }


def render_persona_home(p, links: list[tuple[str, str]], go) -> None:
    """``links``: (page key, title) the role may open, its start page first. ``go(key)`` switches page."""
    st = _st()
    u = p.user
    n = scoped_numbers(p)
    para = (
        f"Signed in as {u.designation} ({u.scope_text}). {ROLE_SUMMARY[u.role]} "
        "Feedback stays unverified until a person reviews it."
    )
    left = (
        f'<div><div class="vs-eyebrow">Feedback Engine · {K.esc(ROLE_LABEL[u.role])}</div>'
        f"<h1>{_typewriter(HEADLINE)}</h1><p>{T.esc(para)}</p></div>"
    )
    st.markdown("<style>.vs-hero .fe-note { color: var(--ink2); }</style>", unsafe_allow_html=True)  # contrast
    st.markdown(
        HERO_CSS
        + f'<div class="vs-hero"><div class="fe-hero">{left}<div>{_stage(p.base.bundle.taxonomy)}</div></div></div>',
        unsafe_allow_html=True,
    )
    if links:
        cols = st.columns([1.4] + [1.1] * min(len(links) - 1, 3) + [max(0.4, 4.6 - 1.1 * min(len(links) - 1, 3))])
        k0, t0 = links[0]
        cols[0].button(
            f"Open {t0.lower()}" if not t0.startswith("My ") else f"Open {t0[0].lower()}{t0[1:]}",
            key="pe_home_go_0",
            type="primary",
            width="stretch",
            on_click=go,
            args=(k0,),
            icon=":material/arrow_forward:",
        )
        for i, (k, t) in enumerate(links[1:4], 1):
            cols[i].button(t, key=f"pe_home_go_{i}", width="stretch", on_click=go, args=(k,))
    T.section(f"Your week of {pd.Timestamp(p.week):%d %b %Y}", f"Counted inside your scope: {u.scope_text}.")
    T.kpi_row(
        [
            ("Records", T.fmt_int(n["records"]), "in your scope this week"),
            ("Predicted actionable", T.fmt_int(n["actionable"]), "need an owner"),
            ("High / critical", T.fmt_int(n["high_or_critical"]), "predicted severity"),
            ("P1 safety items", T.fmt_int(n["p1"]), "go to a person for review"),
            ("Emerging flags", T.fmt_int(n["flags"]), "detector flags in your scope"),
        ]
    )
    T.section("How it works", "Three steps every week, using only data up to that Sunday.")
    steps = [
        ("Read and classify", "Every record gets an issue type, a severity with the policy floor applied, and an "
         "actionable flag."),
        ("Route and escalate", "The owner team comes from the taxonomy. Safety risks go to a person for review."),
        ("Detect and brief", "Each store's week is compared with what it normally sees. At most three flags a week."),
    ]  # fmt: skip
    for i, (col, (t, d)) in enumerate(zip(st.columns(3), steps, strict=False), 1):
        col.markdown(
            f'<div class="vs-card"><div class="vs-step"><div class="vs-step-n">{i}</div><div><b>{T.esc(t)}</b>'
            f'<div class="vs-meta" style="margin-top:6px;font-size:0.85rem;line-height:1.5">{T.esc(d)}</div>'
            "</div></div></div>",
            unsafe_allow_html=True,
        )
