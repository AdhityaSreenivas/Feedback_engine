"""Validation report for a custom dataset bundle. It reads the files and never changes them.

Every check returns Passed, Warning or Failed with a plain-language detail. The report says which lab modes
the bundle supports: predict-only needs a valid feedback file plus the three reference files; train-and-evaluate
also needs valid labels covering at least two labelled weeks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

from ..io import CALENDAR_FILE, CREATED_AT_FORMAT, LABELS_FILE, STORES_FILE, TAXONOMY_FILE
from ..taxonomy import SEVERITY_ORDER
from .config import LabConfig
from .ingest import FEEDBACK_FILE, KNOWN_FILES

PASS, WARN, FAIL = "Passed", "Warning", "Failed"
OFFICIAL_CHANNELS = ("in_app", "online_review", "call_centre_ticket", "staff_shift_note")


@dataclass
class Check:
    """One validation check."""

    area: str
    check: str
    status: str
    detail: str


@dataclass
class ValidationReport:
    """All checks plus summary counts and the modes the bundle supports."""

    checks: list[Check] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    label_distribution: dict = field(default_factory=dict)
    can_predict: bool = False
    can_train: bool = False

    def add(self, area: str, check: str, status: str, detail: str) -> None:
        self.checks.append(Check(area, check, status, detail))

    @property
    def overall(self) -> str:
        s = {c.status for c in self.checks}
        return FAIL if FAIL in s else WARN if WARN in s else PASS

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame([asdict(c) for c in self.checks], columns=["area", "check", "status", "detail"])

    def to_dict(self) -> dict:
        return {
            "overall": self.overall,
            "can_predict": self.can_predict,
            "can_train": self.can_train,
            "stats": self.stats,
            "label_distribution": self.label_distribution,
            "checks": [asdict(c) for c in self.checks],
        }

    def to_markdown(self) -> str:
        lines = [
            "# Dataset validation report",
            "",
            f"Overall: **{self.overall}**. Predict-only: {'yes' if self.can_predict else 'no'}. "
            f"Train & evaluate: {'yes' if self.can_train else 'no'}.",
            "",
            "| Area | Check | Status | Detail |",
            "|---|---|---|---|",
        ]
        for c in self.checks:
            lines.append(f"| {c.area} | {c.check} | {c.status} | {c.detail.replace('|', '/')} |")
        lines += ["", "## Summary", ""] + [f"- {k}: {v}" for k, v in self.stats.items()]
        return "\n".join(lines) + "\n"


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _columns(rep: ValidationReport, name: str, df: pd.DataFrame) -> bool:
    missing = [c for c in KNOWN_FILES[name] if c not in df.columns]
    if missing:
        rep.add(name, "Required columns", FAIL, f"missing {missing}; found {list(df.columns)}")
        return False
    rep.add(name, "Required columns", PASS, f"all {len(KNOWN_FILES[name])} present")
    return True


def _blanks(rep: ValidationReport, name: str, df: pd.DataFrame, cols: list[str], level: str = FAIL) -> None:
    bad = {c: int((df[c].str.strip() == "").sum()) for c in cols if (df[c].str.strip() == "").any()}
    if bad:
        rep.add(name, "Missing values", level, f"blank values: {bad}")
    else:
        rep.add(name, "Missing values", PASS, f"no blanks in {cols}")


def validate_bundle(data_dir: Path, cfg: LabConfig | None = None) -> ValidationReport:
    """Check every file in ``data_dir`` against the RT-05 data contract and data-quality rules."""
    cfg = cfg or LabConfig()
    rep = ValidationReport()
    present = {n: (data_dir / n).is_file() for n in KNOWN_FILES}
    for n, ok in present.items():
        if ok:
            rep.add("bundle", f"{n} present", PASS, "found")
        elif n == LABELS_FILE:
            rep.add("bundle", f"{n} present", WARN, "no labels: only predict-only is possible")
        else:
            rep.add("bundle", f"{n} present", FAIL, "required (upload it or borrow the official file)")

    frames: dict[str, pd.DataFrame] = {}
    ok_cols: dict[str, bool] = {}
    for n, ok in present.items():
        if not ok:
            continue
        try:
            frames[n] = _read(data_dir / n)
        except Exception as exc:  # unreadable CSV: report, never crash
            rep.add(n, "Readable CSV", FAIL, str(exc)[:200])
            continue
        ok_cols[n] = _columns(rep, n, frames[n])

    stores_ok = taxonomy_ok = calendar_ok = feedback_ok = labels_ok = False
    store_ids: set[str] = set()
    issue_ids: set[str] = set()

    if ok_cols.get(STORES_FILE):
        st = frames[STORES_FILE]
        _blanks(rep, STORES_FILE, st, ["store_id", "store_name", "region"])
        dup = st["store_id"].str.upper().duplicated().sum()
        rep.add(STORES_FILE, "Unique store_id", FAIL if dup else PASS, f"{dup} duplicates")
        bad_num = [
            c for c in ("size_sqft", "avg_weekly_footfall") if pd.to_numeric(st[c], errors="coerce").isna().any()
        ]
        rep.add(
            STORES_FILE, "Numeric columns", FAIL if bad_num else PASS, f"non-numeric in {bad_num}" if bad_num else "ok"
        )
        stores_ok = not dup and not bad_num
        store_ids = set(st["store_id"].str.upper())
        rep.stats["stores"] = len(st)
        rep.stats["regions"] = int(st["region"].nunique())

    if ok_cols.get(TAXONOMY_FILE):
        tx = frames[TAXONOMY_FILE]
        _blanks(rep, TAXONOMY_FILE, tx, ["issue_type_id", "owner_function", "policy_severity_floor"])
        dup = tx["issue_type_id"].str.upper().duplicated().sum()
        floors = set(tx["policy_severity_floor"].str.strip().str.lower())
        bad_floor = sorted(floors - set(SEVERITY_ORDER))
        rep.add(TAXONOMY_FILE, "Unique issue_type_id", FAIL if dup else PASS, f"{dup} duplicates")
        rep.add(
            TAXONOMY_FILE,
            "Severity floors",
            FAIL if bad_floor else PASS,
            f"unknown floor values {bad_floor}" if bad_floor else f"all in {list(SEVERITY_ORDER)}",
        )
        taxonomy_ok = not dup and not bad_floor
        issue_ids = set(tx["issue_type_id"].str.strip().str.upper())
        rep.stats["issue_types"] = len(issue_ids)

    if ok_cols.get(CALENDAR_FILE):
        cal = frames[CALENDAR_FILE]
        ws = pd.to_datetime(cal["week_start"], format="%Y-%m-%d", errors="coerce")
        bad = int(ws.isna().sum())
        non_monday = int((ws.dt.day_of_week != 0).sum()) - bad
        rep.add(CALENDAR_FILE, "week_start dates", FAIL if bad else PASS, f"{bad} unparseable")
        rep.add(
            CALENDAR_FILE, "Weeks start on Monday", FAIL if non_monday > 0 else PASS, f"{max(non_monday, 0)} not Monday"
        )
        idx_ok = pd.to_numeric(cal["week_index"], errors="coerce").notna().all()
        rep.add(CALENDAR_FILE, "Numeric week_index", PASS if idx_ok else FAIL, "ok" if idx_ok else "non-numeric")
        calendar_ok = not bad and non_monday <= 0 and idx_ok
        rep.stats["calendar_weeks"] = len(cal)
        rep.stats["calendar_labelled_weeks"] = int((cal["labelled_period"].str.strip().str.lower() == "train").sum())

    if ok_cols.get(FEEDBACK_FILE):
        fb = frames[FEEDBACK_FILE]
        _blanks(rep, FEEDBACK_FILE, fb, ["feedback_id", "channel", "created_at", "text"])
        dup = int(fb["feedback_id"].duplicated().sum())
        rep.add(FEEDBACK_FILE, "Unique feedback_id", FAIL if dup else PASS, f"{dup} duplicates")
        ts = pd.to_datetime(fb["created_at"], format=CREATED_AT_FORMAT, errors="coerce")
        bad_ts = int(ts.isna().sum())
        rep.add(
            FEEDBACK_FILE,
            "created_at format",
            FAIL if bad_ts else PASS,
            f"{bad_ts} values do not match {CREATED_AT_FORMAT}" if bad_ts else f"all match {CREATED_AT_FORMAT}",
        )
        r = fb["rating"].str.strip()
        bad_rating = int((pd.to_numeric(r.where(r != ""), errors="coerce").isna() & (r != "")).sum())
        rep.add(FEEDBACK_FILE, "Numeric rating (or blank)", FAIL if bad_rating else PASS, f"{bad_rating} non-numeric")
        channels = fb["channel"].value_counts().to_dict()
        unknown_ch = sorted(set(channels) - set(OFFICIAL_CHANNELS))
        rep.add(
            FEEDBACK_FILE,
            "Known channels",
            WARN if unknown_ch else PASS,
            f"new channel(s) {unknown_ch}: classified on text alone, no channel-specific handling"
            if unknown_ch
            else "all four official channels",
        )
        if store_ids:
            sid = fb["store_id"].str.upper()
            unknown_st = int(((sid.str.strip() != "") & ~sid.isin(store_ids)).sum())
            rep.add(
                FEEDBACK_FILE,
                "store_id in store master",
                WARN if unknown_st else PASS,
                f"{unknown_st} rows name a store not in {STORES_FILE}" if unknown_st else "all known or blank",
            )
        txt = fb["text"].str.strip()
        short = int((txt.str.len() < cfg.short_text_chars).sum())
        dup_txt = float(txt.duplicated().mean()) if len(txt) else 0.0
        rep.add(
            FEEDBACK_FILE,
            "Text quality",
            WARN if short or dup_txt > 0.2 else PASS,
            f"{short} texts shorter than {cfg.short_text_chars} chars; {dup_txt:.1%} duplicated texts",
        )
        feedback_ok = not dup and not bad_ts and not bad_rating and len(fb) > 0
        rep.stats["feedback_rows"] = len(fb)
        rep.stats["channels"] = channels
        if not ts.isna().all():
            rep.stats["date_range"] = f"{ts.min():%Y-%m-%d} to {ts.max():%Y-%m-%d}"
            rep.stats["weeks_spanned"] = int(ts.dt.to_period("W-SUN").nunique())
        if calendar_ok and not ts.isna().all():
            cal_ws = pd.to_datetime(frames[CALENDAR_FILE]["week_start"])
            outside = int(((ts < cal_ws.min()) | (ts >= cal_ws.max() + pd.Timedelta(days=7))).sum())
            rep.add(
                FEEDBACK_FILE,
                "Dates inside the calendar",
                WARN if outside else PASS,
                f"{outside} rows fall outside {CALENDAR_FILE}" if outside else "all covered",
            )

    if ok_cols.get(LABELS_FILE):
        lab = frames[LABELS_FILE]
        _blanks(rep, LABELS_FILE, lab, list(KNOWN_FILES[LABELS_FILE]))
        dup = int(lab["feedback_id"].duplicated().sum())
        rep.add(LABELS_FILE, "Unique feedback_id", FAIL if dup else PASS, f"{dup} duplicates")
        it = lab["issue_type_id"].str.strip().str.upper()
        unknown_it = sorted(set(it) - issue_ids) if issue_ids else []
        rep.add(
            LABELS_FILE,
            "Issue types in taxonomy",
            FAIL if unknown_it else PASS,
            f"unknown issue types {unknown_it[:10]}" if unknown_it else "all known",
        )
        sev = lab["severity"].str.strip().str.lower()
        bad_sev = sorted(set(sev) - set(SEVERITY_ORDER))
        rep.add(LABELS_FILE, "Severity values", FAIL if bad_sev else PASS, f"unknown {bad_sev}" if bad_sev else "ok")
        bad_act = sorted(set(lab["actionable"].str.strip()) - {"0", "1"})
        rep.add(
            LABELS_FILE, "Actionable is 0/1", FAIL if bad_act else PASS, f"other values {bad_act}" if bad_act else "ok"
        )
        unjoined = int((~lab["feedback_id"].isin(frames[FEEDBACK_FILE]["feedback_id"])).sum()) if feedback_ok else 0
        rep.add(
            LABELS_FILE,
            "Labels join feedback",
            FAIL if unjoined else PASS,
            f"{unjoined} labels have no feedback row" if unjoined else "all join",
        )
        counts = it.value_counts()
        rep.label_distribution = {
            "issue_type_id": counts.to_dict(),
            "severity": sev.value_counts().to_dict(),
            "actionable": lab["actionable"].str.strip().value_counts().to_dict(),
        }
        rare = counts[counts < cfg.rare_class_min]
        missing_cls = sorted(issue_ids - set(counts.index)) if issue_ids else []
        imbalance = float(counts.max() / counts.min()) if len(counts) else 0.0
        rep.add(
            LABELS_FILE,
            "Class coverage",
            WARN if len(rare) or missing_cls else PASS,
            f"{len(rare)} classes with fewer than {cfg.rare_class_min} labels; {len(missing_cls)} taxonomy classes "
            f"have no label (never predicted after training)",
        )
        rep.add(
            LABELS_FILE,
            "Class imbalance",
            WARN if imbalance > 20 else PASS,
            f"largest / smallest class = {imbalance:.1f}",
        )
        crit = int((sev == "critical").sum())
        rep.add(
            LABELS_FILE,
            "Critical examples",
            WARN if crit < cfg.rare_class_min else PASS,
            f"{crit} critical labels" + (" (critical recall cannot be measured reliably)" if crit < 5 else ""),
        )
        labels_ok = not dup and not unknown_it and not bad_sev and not bad_act and not unjoined
        rep.stats["labels"] = len(lab)
        if feedback_ok and not frames[FEEDBACK_FILE].empty:
            fbx = frames[FEEDBACK_FILE].set_index("feedback_id")
            lts = pd.to_datetime(fbx.loc[fbx.index.intersection(lab["feedback_id"]), "created_at"], errors="coerce")
            n_weeks = int(lts.dt.to_period("W-SUN").nunique())
            rep.stats["labelled_weeks"] = n_weeks
            rep.add(
                LABELS_FILE,
                "Labelled weeks for a time split",
                FAIL if n_weeks < 2 else PASS,
                f"labels span {n_weeks} week(s); train-and-evaluate needs at least 2",
            )
            labels_ok = labels_ok and n_weeks >= 2
        if len(lab) < cfg.min_train_labels:
            rep.add(LABELS_FILE, "Enough labels", FAIL, f"{len(lab)} labels; need at least {cfg.min_train_labels}")
            labels_ok = False

    rep.can_predict = feedback_ok and stores_ok and taxonomy_ok and calendar_ok
    rep.can_train = rep.can_predict and labels_ok
    return rep
