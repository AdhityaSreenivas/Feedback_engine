"""Guided judge demo: numbered steps that drive the real pages (no canned screens)."""

from __future__ import annotations

from dataclasses import dataclass, field

import streamlit as st

from . import theme as T
from .context import AppContext, read_json
from .flows import DEMO_CSS


@dataclass(frozen=True)
class Step:
    """One demo step: the page to open and the widget state to preset. Talking points live in
    docs/r5/JUDGE_DEMO_GUIDE.md, not on screen."""

    page: str
    title: str
    preset: dict = field(default_factory=dict)


def steps(ctx: AppContext) -> list[Step]:
    """The demo sequence. The EX-1 week and region are read from the scored public run, not typed in."""
    ex1 = ctx.ex1_week or ctx.weeks[-1]
    pubf = read_json("audit/stream.json").get("public_incident_flags", [])
    ex1_store = pubf[0]["store_id"] if pubf else None
    st_ = ctx.bundle.stores.set_index("store_id")
    ex1_region = st_.loc[ex1_store, "region"] if ex1_store in st_.index else sorted(ctx.bundle.stores["region"])[0]
    latest = ctx.weeks[-1]
    return [
        Step("home", "The problem"),
        Step("overview", "The data", {"week": latest}),
        Step("classify", "Classify a record"),
        Step("teams", "Routing to owner teams", {"week": ex1}),
        Step("safety", "Safety escalation (P1)", {"week": ex1}),
        Step("emerging", "Emerging store issue", {"week": ex1}),
        Step("brief", "Regional one-page brief", {"week": ex1, "brief_region": ex1_region}),
        Step("incidents", "Incident linking", {"week": ex1}),
        Step("model", "Evaluation vs baseline"),
        Step("credibility", "Model credibility"),
        Step("lab", "Custom data upload"),
        Step("requirements", "Requirement coverage"),
    ]


def start(ctx: AppContext) -> None:
    """Begin the demo at step 1."""
    go(ctx, 0)


def go(ctx: AppContext, i: int) -> None:
    """Move to step ``i``: apply its presets and request its page (switched at the top of the next run)."""
    s = steps(ctx)
    i = max(0, min(i, len(s) - 1))
    st.session_state["demo_step"] = i
    for k, v in s[i].preset.items():
        st.session_state[k] = v
    st.session_state["_goto"] = s[i].page


def stop() -> None:
    """Leave demo mode (the current page stays open)."""
    st.session_state.pop("demo_step", None)


def reset(ctx: AppContext) -> None:
    """Restart the demo from step 1 with the default week."""
    st.session_state["week"] = ctx.weeks[-1]
    go(ctx, 0)


def _dot(n: int, i: int) -> str:
    """Progress dot: done, current (wider, with a moving sheen) or to come."""
    return "<i class='on now'></i>" if n == i else ("<i class=on></i>" if n < i else "<i></i>")


def bar(ctx: AppContext) -> None:
    """A slim step indicator with navigation, shown at the top of every page while the demo is on."""
    i = st.session_state.get("demo_step")
    if i is None:
        return
    s = steps(ctx)
    c = st.columns([5, 1, 1, 1, 1], vertical_alignment="center")
    c[0].markdown(
        f"<div class='vs-demo-bar'><span class='vs-num'>{i + 1}/{len(s)}</span>"
        f"<span class='vs-demo-title'>{T.esc(s[i].title)}</span>"
        f"<span class='vs-demo-dots'>{''.join(_dot(n, i) for n in range(len(s)))}</span></div>" + DEMO_CSS,
        unsafe_allow_html=True,
    )
    c[1].button("Previous", on_click=go, args=(ctx, i - 1), disabled=i == 0, key="demo_prev", width="stretch")
    c[2].button(
        "Next",
        on_click=go,
        args=(ctx, i + 1),
        disabled=i == len(s) - 1,
        type="primary",
        key="demo_next",
        width="stretch",
    )
    c[3].button("Reset", on_click=reset, args=(ctx,), key="demo_reset", width="stretch")
    c[4].button("Exit", on_click=stop, key="demo_exit", width="stretch")


def render_guide(ctx: AppContext) -> None:
    """The demo overview page: the numbered steps, each with a button to jump to it."""
    T.page_header(
        "Start", "Judge demo", "Twelve steps through the real pages; each opens with the right week and region."
    )
    st.button("Start demo", type="primary", on_click=start, args=(ctx,))
    s = steps(ctx)
    for row in range(0, len(s), 3):
        cols = st.columns(3)
        for col, n in zip(cols, range(row, min(row + 3, len(s))), strict=False):
            with col, st.container(border=True):
                a, b = st.columns([4, 1], vertical_alignment="center")
                a.markdown(
                    f"<span class='vs-num vs-meta'>{n + 1:02d}</span>&nbsp; <b>{T.esc(s[n].title)}</b>",
                    unsafe_allow_html=True,
                )
                b.button("Go", key=f"demo-go-{n}", on_click=go, args=(ctx, n), width="stretch")
