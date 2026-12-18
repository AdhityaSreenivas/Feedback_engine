#!/usr/bin/env python3
"""RT-05 Phase 0: data integrity audit of the organiser pack (read-only).

Usage: python scripts/r5/phase0_data_audit.py --data <folder with the six organiser CSVs> --out <report.json>

Reads only the folder given. Writes one JSON report. Asserts the Phase 0 acceptance checks and exits 1 if any fail.
No IDs or dates are hard-coded: week boundaries come from week_calendar.csv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

FILES = [
    "feedback.csv",
    "feedback_labels_train.csv",
    "store_master.csv",
    "issue_taxonomy.csv",
    "week_calendar.csv",
    "emerging_incidents_train.csv",
]
SEV_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = Path(a.data)

    def rd(n):
        return pd.read_csv(d / n, dtype=str, keep_default_na=False)

    fb, lb, sm, tx, wc, inc = (rd(n) for n in FILES)

    wc["ws"] = pd.to_datetime(wc["week_start"])
    period_start = wc["ws"].min()
    ts = pd.to_datetime(fb["created_at"], format="%Y-%m-%dT%H:%M:%S", errors="coerce")
    fb["week_index"] = (ts.dt.normalize() - period_start).dt.days // 7 + 1
    sm["locality"] = sm["store_name"].str.split(" ", n=2).str[2].str.lower()
    low = fb["text"].str.lower()
    blank = fb["store_id"] == ""
    n_loc = pd.Series(0, index=fb.index)
    loc_store = pd.Series("", index=fb.index)
    for sid, loc in zip(sm["store_id"], sm["locality"], strict=False):
        hit = blank & low.str.contains(re.escape(loc), regex=True)
        n_loc += hit.astype(int)
        loc_store[hit] = sid
    routable_store = ~blank | (n_loc > 0)

    j = lb.merge(fb, on="feedback_id", how="left")
    floor = dict(zip(tx["issue_type_id"], tx["policy_severity_floor"], strict=False))
    is_it = j["issue_type_id"].str.startswith("IT")
    digital = j["issue_type_id"].isin([f"IT{i}" for i in range(23, 30)])
    jr = routable_store.reindex(fb.index)
    j = j.merge(pd.DataFrame({"feedback_id": fb["feedback_id"], "routable_store": jr}), on="feedback_id", how="left")
    routable = j["routable_store"] | digital

    locs = sm["locality"].tolist()
    report = {
        "files_sha256": {n: sha256(d / n) for n in FILES},
        "feedback": {
            "rows": len(fb),
            "unique_ids": int(fb["feedback_id"].nunique()),
            "bad_timestamps": int(ts.isna().sum()),
            "min_created_at": str(ts.min()),
            "max_created_at": str(ts.max()),
            "blank_store_id": int(blank.sum()),
            "unknown_nonblank_store_id": int((~blank & ~fb["store_id"].isin(set(sm["store_id"]))).sum()),
            "blank_rating": int((fb["rating"] == "").sum()),
            "channels": fb["channel"].value_counts().to_dict(),
            "blank_store_share_by_channel": fb.assign(b=blank).groupby("channel")["b"].mean().round(4).to_dict(),
            "rows_per_week": {int(k): int(v) for k, v in fb["week_index"].value_counts().sort_index().items()},
            "rows_in_repeated_text_groups": int(fb["text"].duplicated(keep=False).sum()),
            "distinct_texts": int(fb["text"].nunique()),
            "blank_store_rows_naming_exactly_one_locality": int((blank & (n_loc == 1)).sum()),
            "blank_store_rows_naming_multiple_localities": int((blank & (n_loc > 1)).sum()),
        },
        "store_master": {
            "rows": len(sm),
            "regions": sm["region"].value_counts().to_dict(),
            "formats": sm["format"].value_counts().to_dict(),
            "duplicate_localities": sm["locality"][sm["locality"].duplicated()].tolist(),
            "nested_locality_pairs": [[x, y] for x in locs for y in locs if x != y and x in y],
        },
        "week_calendar": {
            "rows": len(wc),
            "all_mondays": bool((wc["ws"].dt.weekday == 0).all()),
            "train_weeks": int((wc["labelled_period"] == "train").sum()),
            "test_weeks": int((wc["labelled_period"] == "test").sum()),
        },
        "labels": {
            "rows": len(lb),
            "unique_ids": int(lb["feedback_id"].nunique()),
            "unjoined": int(j["channel"].isna().sum()),
            "week_min": int(j["week_index"].min()),
            "week_max": int(j["week_index"].max()),
            "classes_present": int(lb["issue_type_id"].nunique()),
            "taxonomy_classes_missing": sorted(set(tx["issue_type_id"]) - set(lb["issue_type_id"])),
            "issue_counts": lb["issue_type_id"].value_counts().sort_index().to_dict(),
            "severity_counts": lb["severity"].value_counts().to_dict(),
            "actionable_counts": lb["actionable"].value_counts().to_dict(),
            "labels_below_policy_floor": int(
                (j["severity"].map(SEV_ORDER) < j["issue_type_id"].map(floor).map(SEV_ORDER)).sum()
            ),
            "non_issue_marked_actionable": int((~is_it & (j["actionable"] == "1")).sum()),
            "non_routable_operational_marked_actionable": int((is_it & ~routable & (j["actionable"] == "1")).sum()),
            "non_routable_operational_total": int((is_it & ~routable).sum()),
            "routable_operational_actionable_rate": round(
                float((j.loc[is_it & routable, "actionable"] == "1").mean()), 4
            ),
        },
        "taxonomy": {
            "rows": len(tx),
            "high_floor_types": sorted(tx.loc[tx["policy_severity_floor"] == "high", "issue_type_id"]),
            "medium_floor_types": sorted(tx.loc[tx["policy_severity_floor"] == "medium", "issue_type_id"]),
        },
        "emerging_incidents_train_rows": len(inc),
    }
    f, lab = report["feedback"], report["labels"]
    checks = {
        "feedback_ids_unique": f["unique_ids"] == f["rows"],
        "timestamps_valid": f["bad_timestamps"] == 0,
        "store_ids_valid": f["unknown_nonblank_store_id"] == 0,
        "labels_join": lab["unjoined"] == 0 and lab["unique_ids"] == lab["rows"],
        "labels_in_train_weeks": lab["week_max"] <= report["week_calendar"]["train_weeks"],
        "all_taxonomy_classes_in_labels": not lab["taxonomy_classes_missing"],
        "calendar_mondays": report["week_calendar"]["all_mondays"],
        "no_label_below_floor": lab["labels_below_policy_floor"] == 0,
    }
    report["acceptance_checks"] = checks
    Path(a.out).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
