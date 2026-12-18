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


# --------------------------------------------------------------------------------------------------
# Disguised-copy fixture (reusable by detector tests)
# --------------------------------------------------------------------------------------------------
import string
from dataclasses import dataclass

import numpy as np
import pandas as pd

DISGUISE_SHIFT_WEEKS = 5
DISGUISE_SEED = 20261218


@dataclass(frozen=True)
class DisguisedCopy:
    """A disguised organiser folder plus the mappings needed to reverse it."""

    data_dir: Path
    feedback_id_map: dict[str, str]  # original -> disguised
    store_id_map: dict[str, str]
    shift_weeks: int

    @property
    def shift(self) -> pd.Timedelta:
        return pd.Timedelta(weeks=self.shift_weeks)

    @property
    def feedback_id_unmap(self) -> dict[str, str]:
        return {v: k for k, v in self.feedback_id_map.items()}

    @property
    def store_id_unmap(self) -> dict[str, str]:
        return {v: k for k, v in self.store_id_map.items()}


def _random_ids(originals, prefix: str, length: int, rng: np.random.Generator) -> dict[str, str]:
    alphabet = np.array(list(string.ascii_uppercase + string.digits))
    taken = set(originals)
    out: dict[str, str] = {}
    for o in originals:
        while True:
            new = prefix + "".join(rng.choice(alphabet, size=length))
            if new not in taken:
                break
        taken.add(new)
        out[o] = new
    return out


def _shift_text_dates(values: pd.Series, fmt: str, shift: pd.Timedelta) -> pd.Series:
    def one(v: str) -> str:
        if not v:
            return v
        return ";".join((pd.Timestamp(x) + shift).strftime(fmt) for x in v.split(";"))

    return values.map(one)


def build_disguised_copy(
    src: Path, dst: Path, shift_weeks: int = DISGUISE_SHIFT_WEEKS, seed: int = DISGUISE_SEED
) -> DisguisedCopy:
    """Remap feedback/store ids consistently, shift every date by whole weeks, keep names and joins."""
    rng = np.random.default_rng(seed)
    dst.mkdir(parents=True, exist_ok=True)
    shift = pd.Timedelta(weeks=shift_weeks)

    def read(name):
        return pd.read_csv(src / name, dtype=str, keep_default_na=False)

    fb, labels, stores = read("feedback.csv"), read("feedback_labels_train.csv"), read("store_master.csv")
    fid_map = _random_ids(fb["feedback_id"].tolist(), "FB-", 8, rng)
    sid_map = _random_ids(stores["store_id"].tolist(), "ST-", 5, rng)

    fb["feedback_id"] = fb["feedback_id"].map(fid_map)
    fb["store_id"] = fb["store_id"].map(lambda s: sid_map[s] if s else s)
    fb["created_at"] = _shift_text_dates(fb["created_at"], "%Y-%m-%dT%H:%M:%S", shift)
    fb = fb.sample(frac=1.0, random_state=seed)  # row order must not matter either
    fb.to_csv(dst / "feedback.csv", index=False)

    labels["feedback_id"] = labels["feedback_id"].map(fid_map)
    labels.to_csv(dst / "feedback_labels_train.csv", index=False)

    stores["store_id"] = stores["store_id"].map(sid_map)
    stores["opened_date"] = _shift_text_dates(stores["opened_date"], "%Y-%m-%d", shift)
    stores.to_csv(dst / "store_master.csv", index=False)

    cal = read("week_calendar.csv")
    for col in ("week_start", "week_end"):
        cal[col] = _shift_text_dates(cal[col], "%Y-%m-%d", shift)
    cal.to_csv(dst / "week_calendar.csv", index=False)

    read("issue_taxonomy.csv").to_csv(dst / "issue_taxonomy.csv", index=False)

    if (src / "emerging_incidents_train.csv").is_file():
        inc = read("emerging_incidents_train.csv")
        inc["store_ids"] = inc["store_ids"].map(lambda v: ";".join(sid_map[s] for s in v.split(";") if s))
        for col in ("store_first_week_starts", "onset_week_start", "naive_detect_week_start", "last_week_start"):
            inc[col] = _shift_text_dates(inc[col], "%Y-%m-%d", shift)
        inc.to_csv(dst / "emerging_incidents_train.csv", index=False)

    return DisguisedCopy(dst, fid_map, sid_map, shift_weeks)


@pytest.fixture(scope="session")
def disguised_copy(r5_data_dir, tmp_path_factory) -> DisguisedCopy:
    return build_disguised_copy(r5_data_dir, tmp_path_factory.mktemp("disguised") / "pack_renamed")
