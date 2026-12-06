"""Voice-of-Store Engine Level 2 Streamlit operational control-room application."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Optional

from feedback_engine.dashboard.data_loader import (
    DashboardWorkspace,
    load_demo_workspace,
    load_local_or_uploaded_workspace,
)
from feedback_engine.dashboard.view_models import (
    OWNING_TEAMS,
    UNASSIGNED_TEAM_LABEL,
    FilterCriteria,
    apply_filters,
    inspect_routing_integrity,
)
from feedback_engine.security import (
    discover_trusted_model_artifacts,
    resolve_trusted_config_dir,
    sanitize_error_message,
)


def load_latest_summary(outputs_dir: str | Path = "outputs") -> dict | None:
    """Load legacy Level 1 JSON summary if present."""
    p = Path(outputs_dir) / "level1_summary.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _resolve_default_path(relative_path: str) -> str:
    """Resolve repo-relative defaults cleanly without hardcoded developer paths."""
    cwd_cand = Path.cwd() / relative_path
    if cwd_cand.exists():
        return str(cwd_cand)
    pkg_root_cand = Path(__file__).resolve().parents[3] / relative_path
    if pkg_root_cand.exists():
        return str(pkg_root_cand)
    return relative_path


def run_app() -> None:
    """Render the full Streamlit Voice-of-Store operational dashboard."""
    try:
        import streamlit as st
    except ImportError as exc:
        raise SystemExit(
            "Streamlit is an optional UI dependency (`pip install -e '.[level2]'`). "
            "Level 1 CLI outputs and PDF briefs run without Streamlit."
        ) from exc

    from pydantic import ValidationError
    from feedback_engine.dashboard.views import (
        NAV_PAGES,
        inject_control_room_styles,
        render_issue_evidence_drilldown,
        render_regional_overview,
        render_regional_pdf_export,
        render_safety_policy_centre,
        render_store_issue_trends,
        render_team_work_queues,
        render_top_banners,
        render_weekly_action_brief,
    )
    from feedback_engine.models import ModelNotTrainedError

    st.set_page_config(
        page_title="Feedback Engine (RT-05) — Voice-of-Store Operations",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_control_room_styles()

    @st.cache_data(show_spinner="Running deterministic Level 1 SYNTHETIC_DEV_ONLY demo pipeline...")
    def _cached_demo_workspace(config_dir: str) -> DashboardWorkspace:
        return load_demo_workspace(config_dir=config_dir, enrich_demo=True)

    st.sidebar.title("Voice-of-Store")
    data_mode = st.sidebar.radio(
        "Operational Data Mode",
        options=["Demo Mode (SYNTHETIC_DEV_ONLY)", "Uploaded / Local Data Mode"],
        index=0,
    )

    workspace: Optional[DashboardWorkspace] = None
    default_cfg_dir = _resolve_default_path("configs")

    if data_mode.startswith("Demo Mode"):
        try:
            workspace = _cached_demo_workspace(default_cfg_dir)
        except Exception as exc:
            st.error(f"Unable to initialize Demo Mode workspace: {exc}")
            st.stop()
    else:
        st.sidebar.markdown("---")
        st.sidebar.subheader("Local / Uploaded Inputs")
        input_method = st.sidebar.radio(
            "Input Source",
            options=["Upload Files (CSV/Parquet/NDJSON)", "Local Filesystem Paths"],
            index=0,
        )
        trusted_cfg_dir = resolve_trusted_config_dir(default_cfg_dir, enforce_trusted_root=True)
        st.sidebar.caption(f"Approved Config Root: `{trusted_cfg_dir.name}/`")

        trusted_models = discover_trusted_model_artifacts()
        model_options = [str(p) for p in trusted_models]
        if model_options:
            selected_model_path = st.sidebar.selectbox(
                "Trusted Level 1 Model (.joblib)",
                options=model_options,
                format_func=lambda p: Path(p).name,
                help="Models are discovered strictly inside trusted local asset directories (`data/processed`, `outputs`, or server env `FEEDBACK_ENGINE_TRUSTED_MODEL_DIR`). Uploaded `.joblib`/`.pkl` artifacts are rejected.",
            )
        else:
            selected_model_path = ""
            st.sidebar.warning(
                "No trusted `.joblib` model found in `data/processed/`. Run `python scripts/run_level1.py` "
                "or set `FEEDBACK_ENGINE_TRUSTED_MODEL_DIR` server-side."
            )

        fb_file = None
        st_file = None
        fb_path_str = ""
        st_path_str = ""
        if input_method.startswith("Upload"):
            fb_file = st.sidebar.file_uploader(
                "Feedback Dataset",
                type=["csv", "parquet", "jsonl", "ndjson"],
                help="Raw feedback records with source_channel, store_id, timestamp, raw_text.",
            )
            st_file = st.sidebar.file_uploader(
                "Store Master",
                type=["csv", "parquet", "jsonl", "ndjson"],
                help="Store metadata with store_id, region, store_size.",
            )
        else:
            fb_path_str = st.sidebar.text_input("Feedback File Path", value="")
            st_path_str = st.sidebar.text_input("Store Master File Path", value="")

        load_clicked = st.sidebar.button("Process & Load Workspace", type="primary", width="stretch")
        if load_clicked:
            try:
                if not selected_model_path:
                    raise ModelNotTrainedError(
                        "No trusted trained Level 1 `.joblib` artifact is available in approved model directories."
                    )
                with st.spinner("Validating inputs and executing frozen Level 1 pipeline..."):
                    if input_method.startswith("Upload"):
                        if fb_file is None or st_file is None:
                            raise ValueError("Please upload both a Feedback Dataset file and a Store Master file.")
                        ws_local = load_local_or_uploaded_workspace(
                            config_dir=trusted_cfg_dir,
                            model_artifact_path=selected_model_path,
                            feedback_bytes=fb_file.getvalue(),
                            feedback_filename=fb_file.name,
                            store_bytes=st_file.getvalue(),
                            store_filename=st_file.name,
                            enforce_trusted_model_root=True,
                            enforce_trusted_config_root=True,
                        )
                    else:
                        ws_local = load_local_or_uploaded_workspace(
                            config_dir=trusted_cfg_dir,
                            model_artifact_path=selected_model_path,
                            feedback_path=fb_path_str,
                            store_master_path=st_path_str,
                            enforce_trusted_model_root=True,
                            enforce_trusted_config_root=True,
                        )
                # Store only in active local user session (never in shared cross-session cache)
                st.session_state["local_workspace"] = ws_local
                st.session_state.pop("local_load_error", None)
            except Exception as exc:
                st.session_state.pop("local_workspace", None)
                st.session_state["local_load_error"] = sanitize_error_message(str(exc))

        if "local_load_error" in st.session_state:
            st.error(f"Workspace Load Failed: {st.session_state['local_load_error']}")
        workspace = st.session_state.get("local_workspace")
        if workspace is None:
            st.info(
                "Uploaded / Local Data Mode is ready. Provide your feedback dataset, store master file, and trained "
                "`.joblib` Level 1 model artifact in the sidebar, then click **Process & Load Workspace**."
            )
            with st.expander("Required Input Schemas & Model Requirements", expanded=True):
                st.markdown(
                    "- **Feedback Dataset (`.csv`, `.parquet`, `.jsonl`, `.ndjson`):** `source_channel`, `store_id`, `timestamp`, `raw_text` (optional provenance: `record_id`, `source_record_id`, `rating`, `reporter_id`, `message_id`, `ingestion_provenance`, `copy_provenance_id`).\n"
                    "- **Store Master (`.csv`, `.parquet`, `.jsonl`, `.ndjson`):** `store_id`, `region`, `store_size` (optional: `store_format`, `city_tier`).\n"
                    "- **Trained Level 1 Model (`.joblib`):** Saved `Level1ClassifierBundle` trained on labelled data (`scripts/run_level1.py` or `train_level1_baseline`)."
                )
            return

    # Sidebar Navigation
    st.sidebar.markdown("---")
    selected_page = st.sidebar.radio("Navigation", options=list(NAV_PAGES), index=0)

    # Sidebar Interactive Filters (derived from loaded workspace)
    st.sidebar.markdown("---")
    st.sidebar.subheader("Operational Filters")
    all_regions = sorted({s.region for s in workspace.stores})
    all_stores = sorted({s.store_id for s in workspace.stores})
    all_issues = sorted(
        {str(item["id"]) for item in workspace.cfg.taxonomy.get("issue_types", [])}
        | {p.pred_issue for p in workspace.predictions}
        | {e.issue_type for e in workspace.escalations}
    )
    all_dispositions = ["HIGH_SAFETY_REVIEW", "OPERATIONAL_ESCALATION", "WATCHLIST", "SUPPRESSED"]
    all_channels = sorted({r.source_channel.value for r in workspace.raw_records})

    min_d = workspace.min_timestamp.date() if workspace.min_timestamp else date.today()
    max_d = workspace.max_timestamp.date() if workspace.max_timestamp else date.today()
    date_selection = st.sidebar.date_input("Date Window", value=(min_d, max_d), min_value=min_d, max_value=max_d)
    if isinstance(date_selection, tuple) and len(date_selection) == 2:
        start_d, end_d = date_selection
    elif isinstance(date_selection, tuple) and len(date_selection) == 1:
        start_d = end_d = date_selection[0]
    else:
        start_d = end_d = date_selection  # single date fallback

    sel_regions = st.sidebar.multiselect("Region", options=all_regions, default=[])
    sel_stores = st.sidebar.multiselect("Store", options=all_stores, default=[])
    team_options = list(OWNING_TEAMS) + ([UNASSIGNED_TEAM_LABEL] if inspect_routing_integrity(workspace) else [])
    sel_teams = st.sidebar.multiselect("Owning Team", options=team_options, default=[])
    sel_issues = st.sidebar.multiselect("Issue Category", options=all_issues, default=[])
    sel_disps = st.sidebar.multiselect("Disposition", options=all_dispositions, default=[])
    sel_channels = st.sidebar.multiselect("Channel", options=all_channels, default=[])
    search_text = st.sidebar.text_input("Search Text / Store / Record ID", value="")

    criteria = FilterCriteria(
        start_date=start_d,
        end_date=end_d,
        regions=tuple(sel_regions),
        store_ids=tuple(sel_stores),
        owning_teams=tuple(sel_teams),
        issue_categories=tuple(sel_issues),
        dispositions=tuple(sel_disps),
        channels=tuple(sel_channels),
        search_query=search_text,
    )
    filtered_view = apply_filters(workspace, criteria)

    render_top_banners(workspace, filtered_view)

    if selected_page == "Regional Overview":
        render_regional_overview(workspace, filtered_view)
    elif selected_page == "Weekly Action Brief":
        render_weekly_action_brief(workspace, filtered_view)
    elif selected_page == "Team Work Queues":
        render_team_work_queues(workspace, filtered_view)
    elif selected_page == "Safety & Policy Review Centre":
        render_safety_policy_centre(workspace, filtered_view)
    elif selected_page == "Issue Investigation & Evidence Drill-Down":
        render_issue_evidence_drilldown(workspace, filtered_view)
    elif selected_page == "Store & Issue Trends":
        render_store_issue_trends(workspace, filtered_view)
    elif selected_page == "Regional PDF Export":
        render_regional_pdf_export(workspace)


if __name__ == "__main__":
    run_app()
