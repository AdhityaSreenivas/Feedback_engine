"""Issue taxonomy built only from ``issue_taxonomy.csv``.

Owners, severity floors and the operational/non-operational split are read from the CSV at runtime.
No mapping is duplicated in code or YAML; the only fixed knowledge is the severity scale itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

SEVERITY_ORDER: tuple[str, ...] = ("low", "medium", "high", "critical")
SEVERITY_RANK: dict[str, int] = {s: i for i, s in enumerate(SEVERITY_ORDER)}


class TaxonomyError(ValueError):
    """Raised when issue_taxonomy.csv is missing a column or holds an invalid value."""

    pass


@dataclass(frozen=True)
class Taxonomy:
    """Issue types, owners, severity floors and actionable flags, read only from issue_taxonomy.csv."""

    ids: tuple[str, ...]
    operational_ids: frozenset[str]
    owners: dict[str, str]
    floors: dict[str, str]
    names: dict[str, str]

    @classmethod
    def from_frame(cls, df: pd.DataFrame) -> Taxonomy:
        ids = tuple(df["issue_type_id"].str.strip().str.upper())
        if len(set(ids)) != len(ids):
            raise TaxonomyError("issue_taxonomy.csv: duplicate issue_type_id")
        floors = dict(zip(ids, df["policy_severity_floor"].str.strip().str.lower(), strict=False))
        unknown = {k: v for k, v in floors.items() if v not in SEVERITY_RANK}
        if unknown:
            raise TaxonomyError(f"issue_taxonomy.csv: unknown severity floor(s) {unknown}")
        flags = df["is_actionable_category"].str.strip()
        if not flags.isin(["0", "1"]).all():
            raise TaxonomyError("issue_taxonomy.csv: is_actionable_category must be 0 or 1")
        return cls(
            ids=ids,
            operational_ids=frozenset(i for i, f in zip(ids, flags, strict=False) if f == "1"),
            owners=dict(zip(ids, df["owner_function"].str.strip(), strict=False)),
            floors=floors,
            names=dict(zip(ids, df["issue_type"].str.strip(), strict=False)),
        )

    @classmethod
    def from_csv(cls, path: str | Path) -> Taxonomy:
        return cls.from_frame(pd.read_csv(path, dtype=str, keep_default_na=False))

    def owner(self, issue_id: str) -> str:
        return self.owners[issue_id.upper()]

    def floor(self, issue_id: str) -> str:
        return self.floors[issue_id.upper()]

    def is_operational(self, issue_id: str) -> bool:
        return issue_id.upper() in self.operational_ids

    def floor_set(self, level: str) -> frozenset[str]:
        """Issue types whose policy floor is exactly ``level``."""
        return frozenset(i for i, f in self.floors.items() if f == level)

    @property
    def high_floor_ids(self) -> frozenset[str]:
        """Issue types with a floor of high or above (the single-record safety-review types)."""
        return frozenset(i for i, f in self.floors.items() if SEVERITY_RANK[f] >= SEVERITY_RANK["high"])

    def apply_floor(self, issue_ids, severities) -> np.ndarray:
        """Raise each severity to its issue type's floor; never lowers a severity."""
        ids = pd.Series(list(issue_ids), dtype=str).str.upper()
        sev = pd.Series(list(severities), dtype=str).str.lower()
        if len(ids) != len(sev):
            raise ValueError("issue_ids and severities must have the same length")
        unknown_ids = set(ids) - set(self.ids)
        if unknown_ids:
            raise TaxonomyError(f"unknown issue_type_id(s): {sorted(unknown_ids)[:5]}")
        unknown_sev = set(sev) - set(SEVERITY_RANK)
        if unknown_sev:
            raise TaxonomyError(f"unknown severity value(s): {sorted(unknown_sev)}")
        rank = sev.map(SEVERITY_RANK).to_numpy()
        floor_rank = ids.map(self.floors).map(SEVERITY_RANK).to_numpy()
        return np.array(SEVERITY_ORDER, dtype=object)[np.maximum(rank, floor_rank)]
