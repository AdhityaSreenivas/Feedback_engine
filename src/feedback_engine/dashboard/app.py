"""Level 1 Streamlit dashboard entrypoint (optional local viewer over outputs)."""

from __future__ import annotations

from pathlib import Path
import json


def load_latest_summary(outputs_dir: str | Path = "outputs") -> dict | None:
    p = Path(outputs_dir) / "level1_summary.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    try:
        import streamlit as st
    except ImportError as exc:
        raise SystemExit(
            "Streamlit is an optional UI dependency (`pip install -e '.[level2]'`). "
            "Level 1 CLI outputs and PDF briefs run without Streamlit."
        ) from exc

    st.set_page_config(page_title="Feedback Engine — Level 1 Brief Viewer", layout="wide")
    st.title("Feedback Engine (RT-05) — Level 1 Regional Summary Viewer")
    summary = load_latest_summary()
    if summary is None:
        st.warning("No outputs/level1_summary.json found yet. Run `python scripts/run_level1.py --mode dev-fixture` first.")
    else:
        st.json(summary)
