"""Weekly causal emerging-issue detector for RT-05 (see core.py)."""

from .config import DetectorConfig
from .core import FLAG_COLS, WeekResult, run_period, run_week

__all__ = ["DetectorConfig", "FLAG_COLS", "WeekResult", "run_period", "run_week"]
