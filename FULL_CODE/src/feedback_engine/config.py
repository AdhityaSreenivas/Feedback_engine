"""YAML configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class EngineConfig:
    """Loaded YAML configuration bundle for all pipeline stages."""

    root_dir: Path
    taxonomy: dict[str, Any]
    department_routing: dict[str, Any]
    safety_lexicons: dict[str, Any]
    exposure: dict[str, Any]
    model: dict[str, Any]
    stats: dict[str, Any]
    eval: dict[str, Any]


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Configuration file must parse to a YAML mapping: {path}")
    return data


def load_configs(config_dir: str | Path = "configs") -> EngineConfig:
    """Load all pipeline YAML files from `config_dir`."""
    cdir = Path(config_dir).resolve()
    root_dir = cdir.parent
    return EngineConfig(
        root_dir=root_dir,
        taxonomy=_load_yaml(cdir / "taxonomy.yaml"),
        department_routing=_load_yaml(cdir / "department_routing.yaml"),
        safety_lexicons=_load_yaml(cdir / "safety_lexicons.yaml"),
        exposure=_load_yaml(cdir / "exposure.yaml"),
        model=_load_yaml(cdir / "model.yaml"),
        stats=_load_yaml(cdir / "stats.yaml"),
        eval=_load_yaml(cdir / "eval.yaml"),
    )
