"""Settings files for on-site changes without code edits.

``FULL_CODE/configs/r5/detector.json`` holds every :class:`~feedback_engine.r5.detector.DetectorConfig` value and
``FULL_CODE/configs/r5/product.json`` every :class:`~feedback_engine.r5.product.config.ProductConfig` value. Both
are plain JSON (standard library only), read by ``detect.py``, the dashboard and ``make_briefs.py``. A missing
file means the defaults; an unknown key or a value of the wrong type is an error, so a typo cannot be ignored.
These are settings, not data: the detector still reads every data file only from the ``--feedback`` folder.
"""

from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path
from typing import TypeVar

CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs" / "r5"
DETECTOR_CONFIG_PATH = CONFIG_DIR / "detector.json"
PRODUCT_CONFIG_PATH = CONFIG_DIR / "product.json"

T = TypeVar("T")


class SettingsError(ValueError):
    """Raised when a settings file has an unknown key or a value of the wrong type."""


def load_settings(cls: type[T], path: str | Path) -> T:
    """Defaults of the dataclass ``cls`` overridden by the JSON object in ``path`` (defaults if it is missing)."""
    path = Path(path)
    base = cls()
    if not path.is_file():
        return base
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SettingsError(f"{path}: expected a JSON object")
    data = {k: v for k, v in data.items() if not k.startswith("_")}  # "_comment" keys are notes for people
    known = {f.name: f for f in fields(cls)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise SettingsError(f"{path}: unknown setting(s) {unknown}; known: {sorted(known)}")
    for k, v in data.items():
        default = getattr(base, k)
        ok = isinstance(v, type(default)) or (isinstance(default, float) and isinstance(v, int))
        if isinstance(default, bool) != isinstance(v, bool):
            ok = False
        if not ok:
            raise SettingsError(f"{path}: {k} must be {type(default).__name__}, got {v!r}")
        if isinstance(default, float):
            data[k] = float(v)
    return replace(base, **data)


def detector_settings(path: str | Path = DETECTOR_CONFIG_PATH):
    """The detector configuration in force: ``configs/r5/detector.json`` over the defaults."""
    from .detector.config import DetectorConfig

    return load_settings(DetectorConfig, path)


def product_settings(path: str | Path = PRODUCT_CONFIG_PATH):
    """The brief and queue configuration in force: ``configs/r5/product.json`` over the defaults."""
    from .product.config import ProductConfig

    return load_settings(ProductConfig, path)
