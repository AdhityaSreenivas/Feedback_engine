"""The access layer. Every frame or view a persona page receives is scoped here first, by role:

executive, admin and the judge account: everything; regional manager: own region; store manager: own store;
function owner: issues whose owner function is theirs; call-centre supervisor: call-centre tickets only.

HR-sensitive issue types (``personas.json``) keep their full text only for the HR function owner, executives and
admins; every other role still counts them, but sees ``HR_WITHHELD`` instead of the text and no quotes. Names and
phone numbers are masked (``pii.mask_pii``) in every text a persona page shows.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pandas as pd

from ..product.pii import mask_pii
from .config import PersonaConfig, persona_settings
from .roles import (
    ADMIN,
    CALL_CENTRE,
    CALL_CHANNEL,
    EXECUTIVE,
    FUNCTION_OWNER,
    JUDGE,
    REGIONAL_MANAGER,
    STORE_MANAGER,
    User,
)

HR_WITHHELD = "HR-sensitive: visible to HR, executives and admins"
UNVERIFIED = "Unverified feedback"


def sees_everything(user: User) -> bool:
    return user.role in (EXECUTIVE, ADMIN, JUDGE)


def sees_hr_text(user: User, cfg: PersonaConfig | None = None) -> bool:
    cfg = cfg or persona_settings()
    return sees_everything(user) or (user.role == FUNCTION_OWNER and user.function == cfg.hr_owner_function)


def _hr_codes(cfg: PersonaConfig) -> set[str]:
    return {str(c).strip().upper() for c in cfg.hr_sensitive_issue_types}


def is_hr_sensitive(issue_type_id: str, cfg: PersonaConfig | None = None) -> bool:
    return str(issue_type_id).strip().upper() in _hr_codes(cfg or persona_settings())


def _store_col(df: pd.DataFrame) -> str | None:
    for col in ("attributed_store_id", "store_id"):
        if col in df.columns:
            return col
    return None


def row_mask(df: pd.DataFrame, user: User, store_names: dict[str, str] | None = None) -> pd.Series:
    """Rows of ``df`` that ``user`` may see. A frame without the column a scope needs yields no rows."""
    if sees_everything(user):
        return pd.Series(True, index=df.index)
    none = pd.Series(False, index=df.index)
    if user.role == REGIONAL_MANAGER:
        return df["region"].eq(user.region) if "region" in df.columns else none
    if user.role == STORE_MANAGER:
        col = _store_col(df)
        if col:
            return df[col].eq(user.store_id)
        if "store_name" in df.columns and store_names and user.store_id in store_names:
            return df["store_name"].eq(store_names[user.store_id])
        return none
    if user.role == FUNCTION_OWNER:
        return df["owner"].eq(user.function) if "owner" in df.columns else none
    if user.role == CALL_CENTRE:
        return df["channel"].eq(CALL_CHANNEL) if "channel" in df.columns else none
    return none


def redact(df: pd.DataFrame, user: User, cfg: PersonaConfig | None = None) -> pd.DataFrame:
    """Mask PII in text columns and withhold HR-sensitive text from roles that may only count it."""
    cfg = cfg or persona_settings()
    out = df.copy()
    text_cols = [c for c in ("text", "quote") if c in out.columns]
    for col in text_cols:
        out[col] = out[col].astype(str).map(mask_pii)
    if text_cols and "issue_type_id" in out.columns and not sees_hr_text(user, cfg):
        hr = out["issue_type_id"].astype(str).str.upper().isin(_hr_codes(cfg))
        for col in text_cols:
            out.loc[hr, col] = HR_WITHHELD
    return out


def scope_frame(
    df: pd.DataFrame, user: User, cfg: PersonaConfig | None = None, store_names: dict[str, str] | None = None
) -> pd.DataFrame:
    """Rows ``user`` may see, with PII masked and HR-sensitive text withheld where required."""
    if df is None or df.empty:
        return df
    return redact(df[row_mask(df, user, store_names)], user, cfg)


def scope_flags(
    flags: pd.DataFrame, user: User, store_region: dict[str, str], owners: dict[str, str] | None = None
) -> pd.DataFrame:
    """Emerging flags ``user`` may see. Flags are store-level across channels, so call-centre sees none."""
    if flags is None or flags.empty or sees_everything(user):
        return flags
    f = flags
    if user.role == REGIONAL_MANAGER:
        reg = f["region"] if "region" in f.columns else f["store_id"].map(store_region)
        return f[reg.eq(user.region)]
    if user.role == STORE_MANAGER:
        return f[f["store_id"].eq(user.store_id)]
    if user.role == FUNCTION_OWNER:
        if "owner" in f.columns:
            return f[f["owner"].eq(user.function)]
        if owners and "issue_type_id" in f.columns:  # submission flags carry no owner: take it from the taxonomy
            return f[f["issue_type_id"].astype(str).str.strip().str.upper().map(owners).eq(user.function)]
    return f.iloc[0:0]


def _scope_region_view(rv: Any, user: User, cfg: PersonaConfig) -> Any:
    """A regional brief with HR-sensitive quotes removed (counts kept) and P1 texts redacted."""
    if sees_hr_text(user, cfg):
        return replace(rv, p1=redact(rv.p1, user, cfg))
    issues = [replace(x, quotes=[]) if is_hr_sensitive(x.issue_type_id, cfg) else x for x in rv.top_issues]
    return replace(rv, top_issues=issues, p1=redact(rv.p1, user, cfg))


def scope_view(view: Any, user: User, cfg: PersonaConfig | None = None) -> Any:
    """The weekly view-model limited to ``user``'s scope (regional managers: their region only)."""
    cfg = cfg or persona_settings()
    if sees_everything(user):
        return view
    regions = {
        name: _scope_region_view(rv, user, cfg)
        for name, rv in view.regions.items()
        if user.role != REGIONAL_MANAGER or name == user.region
    }
    if user.role != REGIONAL_MANAGER:
        regions = {}

    def by_region(df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty or "region" not in df.columns:
            return df.iloc[0:0] if isinstance(df, pd.DataFrame) else df
        return redact(df[df["region"].eq(user.region)], user, cfg)

    return replace(
        view,
        regions=regions,
        chain_level=view.chain_level.iloc[0:0],
        flags=by_region(view.flags),
        safety_queue=by_region(view.safety_queue),
        possible_safety=by_region(view.possible_safety),
        team_queues={k: by_region(v) for k, v in view.team_queues.items()},
        store_network=by_region(view.store_network),
        records=by_region(view.records),
        association=None,
    )


@dataclass
class ScopedContext:
    """Stands in for the dashboard's ``AppContext`` so existing pages render only the user's scope."""

    base: Any
    user: User
    cfg: PersonaConfig

    @property
    def bundle(self):
        return self.base.bundle

    @property
    def weeks(self) -> list[str]:
        return self.base.weeks

    @property
    def precision(self) -> str:
        return self.base.precision

    @property
    def ex1_week(self):
        return self.base.ex1_week

    @property
    def store_names(self) -> dict[str, str]:
        s = self.base.bundle.stores
        return dict(zip(s["store_id"], s["store_name"], strict=False))

    @property
    def store_region(self) -> dict[str, str]:
        s = self.base.bundle.stores
        return dict(zip(s["store_id"], s["region"], strict=False))

    def records(self) -> pd.DataFrame:
        if "_records" not in self.__dict__:  # once per page run: scoping masks every visible text
            self.__dict__["_records"] = scope_frame(self.base.records(), self.user, self.cfg, self.store_names)
        return self.__dict__["_records"]

    @property
    def predictions(self) -> pd.DataFrame:
        ids = set(self.records()["feedback_id"])
        p = self.base.predictions
        return p[p["feedback_id"].isin(ids)]

    @property
    def flags(self) -> pd.DataFrame:
        t = self.base.bundle.taxonomy
        owners = dict(zip(t["issue_type_id"].str.strip().str.upper(), t["owner_function"].str.strip(), strict=False))
        return scope_flags(self.base.flags, self.user, self.store_region, owners)

    def view(self, week: str):
        return scope_view(self.base.view(week), self.user, self.cfg)


def scoped_context(ctx: Any, user: User, cfg: PersonaConfig | None = None) -> Any:
    """``ctx`` itself for roles that see everything, else a ``ScopedContext``."""
    return ctx if sees_everything(user) else ScopedContext(ctx, user, cfg or persona_settings())
