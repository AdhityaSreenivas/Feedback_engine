"""Demo accounts, one per role (five function owners) plus one judge account with every feature, named by
designation. DEMO DATA ONLY.

Scopes are read from the store master, so nothing here names a real store. The password comes from
``R5_DEMO_PASSWORD`` (a local, git-ignored ``.env``); without it each account gets a random password that is
never shown, and the accounts are usable only through one-click demo sign-in (``ENABLE_DEMO_LOGIN``).
"""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass

import pandas as pd

from .roles import ADMIN, CALL_CENTRE, EXECUTIVE, FUNCTION_OWNER, FUNCTIONS, JUDGE, REGIONAL_MANAGER, STORE_MANAGER
from .store import PersonaStore


@dataclass(frozen=True)
class DemoSpec:
    username: str
    designation: str
    role: str
    region: str = ""
    store_id: str = ""
    function: str = ""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def demo_specs(stores: pd.DataFrame) -> list[DemoSpec]:
    """The demo accounts for this store master: the first region and its first store (sorted) as scopes."""
    s = stores.sort_values(["region", "store_id"])
    region = str(s["region"].iloc[0])
    first = s[s["region"] == region].iloc[0]
    store_id, store_name = str(first["store_id"]), str(first["store_name"])
    specs = [
        DemoSpec("judge.demo", "Judge demo (all features)", JUDGE),
        DemoSpec("vp.retail", "VP Retail", EXECUTIVE),
        DemoSpec(f"rm.{_slug(region)}", f"Regional Manager, {region}", REGIONAL_MANAGER, region=region),
        DemoSpec(
            f"sm.{_slug(store_id)}", f"Store Manager, {store_name}", STORE_MANAGER, region=region, store_id=store_id
        ),
    ]
    specs += [DemoSpec(f"fo.{_slug(f)}", f"Function Owner, {f}", FUNCTION_OWNER, function=f) for f in FUNCTIONS]
    specs += [
        DemoSpec("cc.supervisor", "Call-Centre Supervisor", CALL_CENTRE),
        DemoSpec("admin.analyst", "Admin / Data Analyst", ADMIN),
    ]
    return specs


def ensure_demo_users(store: PersonaStore, stores: pd.DataFrame, password: str | None = None) -> list[str]:
    """Create any demo account that does not exist yet; return the usernames created now."""
    password = password or os.environ.get("R5_DEMO_PASSWORD", "")
    created = []
    for spec in demo_specs(stores):
        if store.get_user(spec.username, active_only=False) is not None:
            continue
        store.create_user(
            spec.username,
            password or secrets.token_urlsafe(24),
            designation=spec.designation,
            role=spec.role,
            region=spec.region,
            store_id=spec.store_id,
            function=spec.function,
            is_demo=True,
        )
        created.append(spec.username)
    return created
