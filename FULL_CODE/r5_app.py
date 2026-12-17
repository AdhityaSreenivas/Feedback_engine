"""Launcher for the RT-05 dashboard:  .venv/bin/streamlit run FULL_CODE/r5_app.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from feedback_engine.r5.product.app import main  # noqa: E402

main()
