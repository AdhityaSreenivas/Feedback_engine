"""Persona settings (``configs/r5/personas.json`` over these defaults) and the feature flags."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from ..settings import CONFIG_DIR, load_settings

PERSONAS_CONFIG_PATH = CONFIG_DIR / "personas.json"
ENV_FILE = CONFIG_DIR.parents[1] / ".env"  # FULL_CODE/.env (git-ignored); see FULL_CODE/.env.example
_TRUE = {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class PersonaConfig:
    """Session lengths, sign-in lock-out, HR-sensitive issue types and store designations."""

    session_hours: float = 8.0  # absolute session length
    idle_minutes: float = 30.0  # a session ends after this long without activity
    max_failed_logins: int = 5  # failed attempts for one username within ``failed_window_minutes`` ...
    failed_window_minutes: float = 10.0
    lockout_seconds: float = 60.0  # ... lock that username for this long after the last failure
    min_password_chars: int = 10
    hr_owner_function: str = "HR"
    hr_sensitive_issue_types: list = field(default_factory=list)  # filled from personas.json
    store_designations: list = field(default_factory=list)  # who a store manager can assign work to
    work_statuses: list = field(default_factory=lambda: ["open", "acknowledged", "in progress", "resolved"])


def persona_settings(path: str | Path = PERSONAS_CONFIG_PATH) -> PersonaConfig:
    """The persona configuration in force."""
    return load_settings(PersonaConfig, path)


def load_env_file(path: Path | None = None) -> None:
    """Read ``KEY=value`` lines from the local, git-ignored ``.env`` without overriding the real environment."""
    path = path or ENV_FILE
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE


def personas_enabled() -> bool:
    """``ENABLE_PERSONAS``: sign-in and persona dashboards. Off by default; off means the app is unchanged."""
    load_env_file()
    return _flag("ENABLE_PERSONAS")


def demo_readonly() -> bool:
    """``DEMO_READONLY``: demo accounts may look at everything their role sees but change nothing (public demos)."""
    return _flag("DEMO_READONLY")


def demo_login_enabled() -> bool:
    """``ENABLE_DEMO_LOGIN``: one-click sign-in for the seeded demo accounts (local demos only)."""
    load_env_file()
    return _flag("ENABLE_DEMO_LOGIN")
