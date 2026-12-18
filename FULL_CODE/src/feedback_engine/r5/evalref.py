"""Read-only access to the organiser's reference ``evaluate.py`` (for experiments and tests only).

The detector and the prediction writer never depend on this module at runtime.
"""

from __future__ import annotations

import importlib.util
import sys
from functools import lru_cache
from pathlib import Path
from types import ModuleType

REFERENCE_EVALUATE = Path(__file__).resolve().parents[3] / "reference" / "r5_pack" / "evaluate.py"


@lru_cache(maxsize=1)
def load_reference_evaluator(path: str | None = None) -> ModuleType:
    """Import the organiser's untouched evaluate.py read-only, as a module."""
    p = Path(path) if path else REFERENCE_EVALUATE
    if not p.is_file():
        raise FileNotFoundError(f"reference evaluate.py not found at {p}")
    name = "_r5_reference_evaluate"
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod
