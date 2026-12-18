"""Feedback Engine dashboard for RT-05 (Voice of Store), in Streamlit. Every operations page reads the same
weekly view-model as the PDFs.

Run from the repository root:  .venv/bin/streamlit run FULL_CODE/r5_app.py
Data: the organiser files in ./data (or set R5_DATA_DIR); submission files in ./submission.
Local workspace for custom datasets and human reviews: ./.r5_workspace (or set R5_WORKSPACE_DIR; git-ignored).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .ui.context import read_json, wider_p1
from .view_model import SYNTHETIC_NOTICE

ASSETS = Path(__file__).resolve().parents[4] / "assets"  # FULL_CODE/assets: logo and mark


def wider_p1_help() -> str:
    """Tooltip of the wider-P1 toggle, with the trade-off measured on the development folds."""
    v = read_json("judge_demo/safety.json").get("variants", {})
    parts = []
    for fold, name in (("dev_a", "dev A"), ("dev_b", "dev B")):
        cur, wide = v.get(fold, {}).get("current_rule", {}), v.get(fold, {}).get("a_any_high_severity_to_P1", {})
        if cur and wide:
            parts.append(
                f"{name}: recall of true high/critical {cur['recall_of_true_high_or_critical']:.0%} to "
                f"{wide['recall_of_true_high_or_critical']:.0%}, "
                f"precision {cur['precision_vs_true_high_or_critical']:.0%} "
                f"to {wide['precision_vs_true_high_or_critical']:.0%}, queue {cur['queue']} to {wide['queue']}"
            )
    measured = ("Measured on development folds: " + "; ".join(parts) + ".") if parts else ""
    return (
        "Off (default): P1 = high-floor types at high severity, or any critical. On: every record predicted high "
        "severity also goes to P1. Dashboard only; the submission files, detect.py and the default briefs never "
        f"change. {measured}"
    )


@dataclass(frozen=True)
class PageDef:
    """A dashboard page: key, title, icon and sidebar group."""

    key: str
    title: str
    icon: str
    group: str


def page_defs() -> list[PageDef]:
    """Every page in sidebar order."""
    return [
        PageDef("home", "Home", ":material/home:", "Start"),
        PageDef("demo", "Judge demo", ":material/slideshow:", "Start"),
        PageDef("overview", "Operational overview", ":material/monitoring:", "Start"),
        PageDef("brief", "Regional brief", ":material/description:", "Operations"),
        PageDef("emerging", "Emerging issues", ":material/trending_up:", "Operations"),
        PageDef("safety", "Safety review queue", ":material/health_and_safety:", "Operations"),
        PageDef("teams", "Team action queues", ":material/groups:", "Operations"),
        PageDef("incidents", "Incident explorer", ":material/hub:", "Operations"),
        PageDef("stores", "Store network", ":material/storefront:", "Operations"),
        PageDef("classify", "Classify a record", ":material/label:", "Model"),
        PageDef("model", "Model & evaluation lab", ":material/science:", "Model"),
        PageDef("credibility", "Model credibility", ":material/verified:", "Model"),
        PageDef("replay", "As-of replay", ":material/history:", "Model"),
        PageDef("taxonomy", "Issue taxonomy", ":material/menu_book:", "Model"),
        PageDef("lab", "Custom dataset lab", ":material/upload_file:", "Data"),
        PageDef("requirements", "Requirement coverage", ":material/checklist:", "Assurance"),
    ]


def renderers() -> dict[str, Callable]:
    """Page key -> function(ctx, week)."""
    from .ui import demo, pages_home, pages_lab, pages_model, pages_ops, pages_taxonomy

    return {
        "home": lambda c, w: pages_home.render_home(c, lambda: demo.start(c)),
        "demo": lambda c, w: demo.render_guide(c),
        "overview": lambda c, w: pages_home.render_overview(c),
        "brief": pages_ops.render_brief,
        "emerging": pages_ops.render_emerging,
        "safety": pages_ops.render_safety,
        "teams": pages_ops.render_teams,
        "incidents": pages_ops.render_incidents,
        "stores": pages_ops.render_stores,
        "classify": lambda c, w: pages_model.render_classify(c),
        "model": lambda c, w: pages_model.render_model_lab(c),
        "credibility": lambda c, w: pages_model.render_credibility(c),
        "replay": pages_model.render_replay,
        "taxonomy": lambda c, w: pages_taxonomy.render_taxonomy(c),
        "lab": lambda c, w: pages_lab.render_lab(c),
        "requirements": lambda c, w: pages_model.render_requirements(c),
    }


def _context():
    import streamlit as st

    from .ui.context import load_context

    try:
        return load_context()
    except Exception as exc:  # missing or malformed organiser data: a readable message, not a stack trace
        st.error(f"Could not load the organiser data: {exc}. Put the six CSVs in ./data or set R5_DATA_DIR.")
        st.stop()


def render_page(key: str) -> None:
    """Render one page by key with the demo bar (used by the router and by the page tests)."""
    import streamlit as st

    from .ui import demo

    ctx = _context()
    week = st.session_state.get("week")
    if week not in ctx.weeks:
        week = ctx.weeks[-1]
    demo.bar(ctx)
    renderers()[key](ctx, week)


def main() -> None:
    """Streamlit entry point: grouped navigation, global week selector, judge demo mode."""
    from ..hosting import prepare_data
    from ..personas.config import personas_enabled

    prepare_data()  # hosted only (R5_DATA_URL set): fetch the private organiser data once; otherwise nothing
    if personas_enabled():  # role-based sign-in (ENABLE_PERSONAS); off by default, and then nothing below changes
        from ..personas.ui.shell import main as personas_main

        return personas_main()
    import streamlit as st

    from .ui import demo
    from .ui import theme as T

    assets = ASSETS
    st.set_page_config(
        page_title="Feedback Engine - RT-05",
        page_icon=str(assets / "logo_mark.svg"),
        layout="wide",
    )
    T.inject_css()
    defs = page_defs()
    pages = {
        d.key: st.Page(
            lambda k=d.key: render_page(k), title=d.title, icon=d.icon, url_path=d.key, default=d.key == "home"
        )
        for d in defs
    }
    groups: dict[str, list] = {}
    for d in defs:
        groups.setdefault(d.group, []).append(pages[d.key])
    st.logo(str(assets / "logo.svg"), size="large", icon_image=str(assets / "logo_mark.svg"))
    nav = st.navigation(groups, position="sidebar", expanded=True)
    goto = st.session_state.pop("_goto", None)
    if goto in pages and goto != (nav.url_path or "home"):
        st.switch_page(pages[goto])
    ctx = _context()
    with st.sidebar:
        st.divider()
        if st.session_state.get("week") not in ctx.weeks:
            st.session_state["week"] = ctx.weeks[-1]
        st.selectbox("Week (Monday)", ctx.weeks, key="week", help="Used by the weekly operations pages and the replay.")
        st.session_state.setdefault("p1_wide", wider_p1())
        st.toggle("Wider P1 rule (optional)", key="p1_wide", help=wider_p1_help())
        if st.session_state["p1_wide"]:
            st.caption("Wider P1 is on: every predicted high-severity record is in P1 (dashboard only).")
        if st.session_state.get("demo_step") is None:
            st.button("Start judge demo", on_click=demo.start, args=(ctx,), width="stretch", type="primary")
        else:
            st.caption(f"Judge demo running · step {st.session_state['demo_step'] + 1}")
            st.button("Exit demo", on_click=demo.stop, width="stretch")
        st.caption(SYNTHETIC_NOTICE)
    nav.run()
