"""Seed the demo accounts for role-based sign-in (DEMO DATA ONLY).

Usage (from the repository root):
    R5_DEMO_PASSWORD=... .venv/bin/python FULL_CODE/scripts/r5/seed_demo_users.py
or put R5_DEMO_PASSWORD in FULL_CODE/.env (git-ignored; see FULL_CODE/.env.example).

Existing accounts are left as they are. Prints usernames only, never a password.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.personas.config import load_env_file, persona_settings
from feedback_engine.r5.personas.seed import demo_specs, ensure_demo_users
from feedback_engine.r5.personas.store import PersonaStore


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", default=None, help="organiser data folder (default: R5_DATA_DIR or ./data)")
    args = ap.parse_args(argv)
    load_env_file()
    repo = Path(__file__).resolve().parents[3]
    data = Path(args.data_dir or os.environ.get("R5_DATA_DIR", repo / "data"))
    password = os.environ.get("R5_DEMO_PASSWORD", "")
    cfg = persona_settings()
    if password and len(password) < cfg.min_password_chars:
        print(f"R5_DEMO_PASSWORD must have at least {cfg.min_password_chars} characters.", file=sys.stderr)
        return 2
    bundle = load_bundle(data / "feedback.csv")
    store = PersonaStore()
    created = ensure_demo_users(store, bundle.stores, password)
    print(f"Demo accounts (demo data only) in {store.path}:")
    for spec in demo_specs(bundle.stores):
        mark = "created" if spec.username in created else "exists"
        print(f"  {spec.username:<22} {spec.designation:<40} {mark}")
    if not password:
        print("No R5_DEMO_PASSWORD set: new accounts got random passwords; use one-click demo sign-in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
