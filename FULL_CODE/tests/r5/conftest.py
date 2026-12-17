"""Shared fixtures for RT-05 tests.

The organiser data lives (ignored) in the repository-root ``data/`` folder; override with R5_DATA_DIR.
Tests that need it skip cleanly when it is absent (e.g. a fresh clone without the pack).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

R5_FILES = (
    "feedback.csv",
    "feedback_labels_train.csv",
    "store_master.csv",
    "issue_taxonomy.csv",
    "week_calendar.csv",
)

FULL_CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = FULL_CODE_ROOT.parent / "data"
REFERENCE_EVALUATE = FULL_CODE_ROOT / "reference" / "r5_pack" / "evaluate.py"


def _data_dir() -> Path:
    return Path(os.environ.get("R5_DATA_DIR", DEFAULT_DATA_DIR))


@pytest.fixture(scope="session")
def r5_data_dir() -> Path:
    d = _data_dir()
    if not all((d / f).is_file() for f in R5_FILES):
        pytest.skip(f"organiser data not found in {d} (set R5_DATA_DIR)")
    return d
