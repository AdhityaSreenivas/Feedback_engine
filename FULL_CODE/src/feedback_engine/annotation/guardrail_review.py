"""Two-reviewer blinded packet preparation and human-adjudicated guardrail evaluation."""

from __future__ import annotations

import csv
import math
import random
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from sklearn.metrics import cohen_kappa_score

from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_guardrail
from feedback_engine.routing import RoutingConfigurationError, resolve_policy_domain_route
from feedback_engine.security import sanitize_rows_for_csv


def wilson_ci_95(successes: int, total: int, z: float = 1.959963984540054) -> list[float] | None:
    """Return 95% Wilson score confidence interval [low, high] for a binomial proportion."""
    if total <= 0:
        return None
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


POLICY_DOMAINS: tuple[str, ...] = (
    "physical_safety",
    "allergens",
    "hygiene",
    "staff_misconduct",
)

TWO_REVIEWER_BLINDED_COLUMNS: tuple[str, ...] = (
    "review_item_id",
    "original_text",
    "language_script",
    "reviewer_expected_trigger",
    "reviewer_expected_policy_domain",
    "reviewer_severity_assessment",
    "reviewer_human_review_warranted",
    "reviewer_id",
    "annotation_timestamp",
    "reviewer_confidence",
    "reviewer_notes",
)

ADJUDICATOR_KEY_COLUMNS: tuple[str, ...] = (
    "case_id",
    "review_item_id_r1",
    "review_item_id_r2",
    "language_script",
)

ADJUDICATION_COLUMNS: tuple[str, ...] = (
    "case_id",
    "original_text",
    "language_script",
    "policy_domain_candidate",
    "reviewer_1_id",
    "reviewer_1_expected_trigger",
    "reviewer_1_expected_policy_domain",
    "reviewer_1_severity",
    "reviewer_1_review_warranted",
    "reviewer_1_confidence",
    "reviewer_1_notes",
    "reviewer_2_id",
    "reviewer_2_expected_trigger",
    "reviewer_2_expected_policy_domain",
    "reviewer_2_severity",
    "reviewer_2_review_warranted",
    "reviewer_2_confidence",
    "reviewer_2_notes",
    "adjudicator_id",
    "adjudication_timestamp",
    "final_expected_trigger",
    "final_policy_domain",
    "final_severity_assessment",
    "final_human_review_warranted",
    "adjudication_status",
    "adjudication_notes",
)

UNRESOLVED_REVIEW_STATUSES = frozenset({"", "BLOCKED_PENDING_HUMAN_REVIEW", "PENDING_ADJUDICATION"})
_FORBIDDEN_REVIEWER_IDS = frozenset({"auto", "automated", "bot", "model", "guardrail", "synthetic"})

_LANGUAGE_SCRIPT_DESCRIPTIONS: dict[str, str] = {
    "en": "Standard English retail feedback across all channels",
    "en_shorthand": "Retail/WhatsApp abbreviations, missing vowels, typos, and emojis (frzr, chlr, wshrm, alrgn, exp)",
    "hi_en": "Romanised Hinglish (Hindi grammar/clauses written in Latin script)",
    "hi": "Hindi in native Devanagari script",
    "ta": "Tamil in native Tamil script",
    "ta_en": "Romanised Tanglish (Tamil grammar/clauses written in Latin script)",
    "mr": "Marathi in native Devanagari script",
    "mr_en": "Romanised Marathi in Latin script",
}


def _is_valid_human_id(value: str) -> bool:
    s = value.strip()
    if not s:
        return False
    low = s.lower()
    if low in _FORBIDDEN_REVIEWER_IDS or low.startswith("synthetic"):
        return False
    return True


def _parse_bool_flag(raw: Any, field_name: str, row_id: str) -> bool:
    txt = str(raw or "").strip().lower()
    if txt in {"true", "1", "yes", "y"}:
        return True
    if txt in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"Row {row_id!r} has invalid boolean in {field_name!r}: {raw!r} (expected TRUE or FALSE).")


def _compute_binary_slice_metrics(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    tp = sum(1 for r in records if r["expected"] and r["actual"])
    fp = sum(1 for r in records if (not r["expected"]) and r["actual"])
    fn = sum(1 for r in records if r["expected"] and (not r["actual"]))
    tn = sum(1 for r in records if (not r["expected"]) and (not r["actual"]))
    total = len(records)
    pos = tp + fn
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / pos if pos > 0 else 0.0
    f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    acc = (tp + tn) / total if total > 0 else 0.0
    return {
        "total_cases": total,
        "positive_support": pos,
        "negative_support": tn + fp,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(prec, 4),
        "precision_ci95": wilson_ci_95(tp, tp + fp),
        "recall": round(rec, 4),
        "recall_ci95": wilson_ci_95(tp, pos),
        "f1": round(f1, 4),
        "accuracy": round(acc, 4),
        "accuracy_ci95": wilson_ci_95(tp + tn, total),
    }


def _render_reviewer_instructions(language_counts: Mapping[str, int], total_cases: int) -> str:
    lang_lines = "\n".join(
        f"| `{code}` | {language_counts[code]} | {_LANGUAGE_SCRIPT_DESCRIPTIONS.get(code, 'Multilingual retail text')} |"
        for code in sorted(language_counts)
    )
    return f"""# Independent Guardrail Validation — Two-Reviewer Blinded Packet Instructions

> **Validation Status:** `BLOCKED_PENDING_HUMAN_REVIEW`
> **Strict Blinding Guarantee:** Reviewers 1 and 2 receive **only** their independently shuffled CSV (`reviewer_1_blinded.csv` or `reviewer_2_blinded.csv`), which strips all `case_id` domain codes (`PS`/`AL`/`HY`/`SM`), strips `policy_domain_candidate`, excludes all guardrail outputs and matched spans, and randomizes item ordering.

---

## 1. Workflow Overview

1. **Reviewer 1 (Safety / Ops SME & Indic Reviewer Pass 1):** Complete `reviewer_1_blinded.csv` independently without consulting Reviewer 2 or any scripts/model files.
2. **Reviewer 2 (Independent Pass 2):** Complete `reviewer_2_blinded.csv` independently using your own human ID (`reviewer_id`) and UTC timestamps.
3. **Adjudicator Pass (After Both Submissions Are Locked):** Use `adjudicator_case_key.csv` (restricted strictly to post-review consolidation) and run:
   ```bash
   .venv/bin/python scripts/evaluate_policy_guardrail_human_review.py \\
     --reviewer1-csv data/annotations/qg1_reviewer_packet/reviewer_1_blinded.csv \\
     --reviewer2-csv data/annotations/qg1_reviewer_packet/reviewer_2_blinded.csv \\
     --key-csv data/annotations/qg1_reviewer_packet/adjudicator_case_key.csv \\
     --merged-adjudication-out data/annotations/qg1_reviewer_packet/adjudicated_submissions.csv
   ```
4. **Resolve Disagreements & Evaluate Guardrail Against Human Ground Truth:** Fill `final_*` columns and set `adjudication_status = ADJUDICATED` for any disagreements, then run the reproducible evaluation command against `--adjudication-csv`.

---

## 2. Policy Domain Definitions (`reviewer_expected_policy_domain`)

Every row (`{total_cases}` total) must assign `reviewer_expected_trigger` (`TRUE` or `FALSE`) and `reviewer_expected_policy_domain`:

| Allowed Value | Warrants `vol = 1` Safety Escalation? | Definition & Inclusion Criteria | Explicit Exclusions (`FALSE` / `NONE`) |
|---|---|---|---|
| **`physical_safety`** | `TRUE` | Exposed/live wires, electrical shock, sparking equipment, shattered glass on sales floor, gas/LPG leaks, falling ceiling/racks, oily/slippery falls, physical shopper injury | Price shock (*"sticker shock"*), *"wire transfer"*, sparkling beverages, clean electrical inspection confirmation |
| **`allergens`** | `TRUE` | Undeclared nuts/egg/dairy/gluten/shellfish, missing allergen labels, veg/non-veg adulteration claims, allergic reaction/hives/throat swelling | Normal packaged nut/sesame grocery purchases with zero label/reaction defect; neutral policy chart praise |
| **`hygiene`** | `TRUE` | Cockroaches, rats/mice, maggots, worms, mold/fungus, spoiled/rotten/expired **edible** food, fouled washrooms, putrid odor | Expired promo coupons/gift cards/loyalty passes, preventive pest traps sold on shelves, idiomatic expressions (*"rat race"*) |
| **`staff_misconduct`** | `TRUE` | Verbal/physical abuse, racial/caste slurs, harassment, intimidation, intoxication on duty, bribery/extortion, employee theft | Polite refusal of invalid refunds per policy, bargain idioms (*"practically theft"*), generic long-queue irritation |
| **`NONE`** | `FALSE` | Ordinary non-safety feedback, cleared false alarms, negated absence of hazard (*"no cockroach found"*), neutral inquiries | Any concrete active safety hazard (even when paired with an unresolved remediation verb like *"not cleaned yet"* or *"still hanging"*) |

---

## 3. Language & Script Tag Reference (`language_script`)

| Tag | Item Count | Description |
|---|---:|---|
{lang_lines}

---

## 4. Required Fields Reference

- `reviewer_expected_trigger`: `TRUE` or `FALSE`
- `reviewer_expected_policy_domain`: One of `physical_safety`, `allergens`, `hygiene`, `staff_misconduct`, `NONE` (`NONE` required when trigger is `FALSE`)
- `reviewer_severity_assessment`: `HIGH` (for `TRUE`), or `NONE` / `LOW` / `MEDIUM` (for `FALSE`)
- `reviewer_human_review_warranted`: `TRUE` or `FALSE`
- `reviewer_id`: Real human reviewer ID/initials (`AUTO`, `SYNTHETIC*`, and matching Reviewer 1/2 IDs are rejected)
- `annotation_timestamp`: ISO-8601 UTC timestamp (e.g. `2026-12-08T10:15:00Z`)
- `reviewer_confidence`: `HIGH`, `MEDIUM`, or `LOW`
- `reviewer_notes`: Optional ambiguity, idiom, or dialect context notes
"""


def export_two_reviewer_blinded_packet(
    *,
    cases: Sequence[Mapping[str, Any]],
    output_dir: str | Path,
    seed_r1: int = 101,
    seed_r2: int = 202,
) -> dict[str, Any]:
    """Export shuffled, domain-blinded Reviewer 1 & Reviewer 2 CSVs, adjudicator key, and instructions."""
    if not cases:
        raise ValueError("Cannot export blinded reviewer packet from zero cases.")

    seen_ids: set[str] = set()
    normalized_cases: list[dict[str, str]] = []
    lang_counts: dict[str, int] = {}
    for c in cases:
        cid = str(c["case_id"]).strip()
        txt = str(c["original_text"])
        lang = str(c["language_script"]).strip()
        if not cid or cid in seen_ids:
            raise ValueError(f"Duplicate or blank case_id in packet export: {cid!r}")
        seen_ids.add(cid)
        lang_counts[lang] = lang_counts.get(lang, 0) + 1
        normalized_cases.append({"case_id": cid, "original_text": txt, "language_script": lang})

    indices_r1 = list(range(len(normalized_cases)))
    random.Random(seed_r1).shuffle(indices_r1)
    indices_r2 = list(range(len(normalized_cases)))
    random.Random(seed_r2).shuffle(indices_r2)

    r1_id_by_case: dict[str, str] = {}
    r1_rows: list[dict[str, Any]] = []
    for pos, idx in enumerate(indices_r1, start=1):
        item = normalized_cases[idx]
        rid = f"R1-{pos:03d}"
        r1_id_by_case[item["case_id"]] = rid
        r1_rows.append(
            {
                "review_item_id": rid,
                "original_text": item["original_text"],
                "language_script": item["language_script"],
                "reviewer_expected_trigger": "",
                "reviewer_expected_policy_domain": "",
                "reviewer_severity_assessment": "",
                "reviewer_human_review_warranted": "",
                "reviewer_id": "",
                "annotation_timestamp": "",
                "reviewer_confidence": "",
                "reviewer_notes": "",
            }
        )

    r2_id_by_case: dict[str, str] = {}
    r2_rows: list[dict[str, Any]] = []
    for pos, idx in enumerate(indices_r2, start=1):
        item = normalized_cases[idx]
        rid = f"R2-{pos:03d}"
        r2_id_by_case[item["case_id"]] = rid
        r2_rows.append(
            {
                "review_item_id": rid,
                "original_text": item["original_text"],
                "language_script": item["language_script"],
                "reviewer_expected_trigger": "",
                "reviewer_expected_policy_domain": "",
                "reviewer_severity_assessment": "",
                "reviewer_human_review_warranted": "",
                "reviewer_id": "",
                "annotation_timestamp": "",
                "reviewer_confidence": "",
                "reviewer_notes": "",
            }
        )

    key_rows = [
        {
            "case_id": item["case_id"],
            "review_item_id_r1": r1_id_by_case[item["case_id"]],
            "review_item_id_r2": r2_id_by_case[item["case_id"]],
            "language_script": item["language_script"],
        }
        for item in normalized_cases
    ]

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    p_r1 = out / "reviewer_1_blinded.csv"
    p_r2 = out / "reviewer_2_blinded.csv"
    p_key = out / "adjudicator_case_key.csv"
    p_inst = out / "REVIEWER_INSTRUCTIONS.md"

    for path_obj, cols, rows in (
        (p_r1, TWO_REVIEWER_BLINDED_COLUMNS, r1_rows),
        (p_r2, TWO_REVIEWER_BLINDED_COLUMNS, r2_rows),
        (p_key, ADJUDICATOR_KEY_COLUMNS, key_rows),
    ):
        with path_obj.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(cols))
            w.writeheader()
            w.writerows(sanitize_rows_for_csv(rows))

    p_inst.write_text(
        _render_reviewer_instructions(lang_counts, len(normalized_cases)),
        encoding="utf-8",
    )

    return {
        "output_dir": str(out),
        "reviewer_1_csv": str(p_r1),
        "reviewer_2_csv": str(p_r2),
        "adjudicator_key_csv": str(p_key),
        "instructions_md": str(p_inst),
        "case_count": len(normalized_cases),
        "seed_r1": seed_r1,
        "seed_r2": seed_r2,
        "review_status": "BLOCKED_PENDING_HUMAN_REVIEW",
    }


def _load_csv_rows(path: str | Path, required_columns: Sequence[str]) -> list[dict[str, str]]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"CSV file not found: {p}")
    with p.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = set(reader.fieldnames or ())
        missing = sorted(set(required_columns) - cols)
        if missing:
            raise ValueError(f"CSV {p} is missing required columns: {missing}")
        return [{k: (v if v is not None else "") for k, v in row.items()} for row in reader]


def _normalize_domain(raw_dom: str, expected_trigger: bool, row_id: str) -> str:
    dom = raw_dom.strip()
    if not expected_trigger:
        if dom and dom.upper() != "NONE":
            raise ValueError(f"Row {row_id!r} has expected_trigger=FALSE with non-NONE domain {dom!r}.")
        return "NONE"
    if dom not in POLICY_DOMAINS:
        raise ValueError(
            f"Row {row_id!r} has expected_trigger=TRUE with invalid policy_domain {dom!r}; expected one of {POLICY_DOMAINS}."
        )
    return dom


def merge_two_reviewer_submissions(
    *,
    reviewer1_csv: str | Path,
    reviewer2_csv: str | Path,
    key_csv: str | Path,
    merged_adjudication_out: str | Path | None = None,
) -> dict[str, Any]:
    """Consolidate two independent blinded CSVs via the adjudicator key without fabricating decisions."""
    r1_rows = _load_csv_rows(reviewer1_csv, TWO_REVIEWER_BLINDED_COLUMNS)
    r2_rows = _load_csv_rows(reviewer2_csv, TWO_REVIEWER_BLINDED_COLUMNS)
    key_rows = _load_csv_rows(key_csv, ADJUDICATOR_KEY_COLUMNS)

    r1_by_id = {r["review_item_id"].strip(): r for r in r1_rows}
    r2_by_id = {r["review_item_id"].strip(): r for r in r2_rows}

    completed_pairs = 0
    agreements = 0
    disagreements = 0
    r1_trigs: list[int] = []
    r2_trigs: list[int] = []
    r1_doms: list[str] = []
    r2_doms: list[str] = []
    consolidated: list[dict[str, Any]] = []

    for k in key_rows:
        cid = k["case_id"].strip()
        id1 = k["review_item_id_r1"].strip()
        id2 = k["review_item_id_r2"].strip()
        if id1 not in r1_by_id or id2 not in r2_by_id:
            raise ValueError(f"Key row {cid!r} references missing reviewer ID ({id1!r}, {id2!r}).")
        row1 = r1_by_id[id1]
        row2 = r2_by_id[id2]
        if row1["original_text"] != row2["original_text"]:
            raise ValueError(f"Text mismatch across blinded sheets for {cid!r}.")

        r1_id = row1["reviewer_id"].strip()
        r2_id = row2["reviewer_id"].strip()
        r1_filled = bool(row1["reviewer_expected_trigger"].strip() or r1_id)
        r2_filled = bool(row2["reviewer_expected_trigger"].strip() or r2_id)

        if r1_filled:
            if not _is_valid_human_id(r1_id):
                raise ValueError(f"Invalid or forbidden Reviewer 1 ID on {cid!r}: {r1_id!r}")
        if r2_filled:
            if not _is_valid_human_id(r2_id):
                raise ValueError(f"Invalid or forbidden Reviewer 2 ID on {cid!r}: {r2_id!r}")

        status = "BLOCKED_PENDING_HUMAN_REVIEW"
        final_trig = ""
        final_dom = ""
        final_sev = ""
        final_warr = ""

        if r1_filled and r2_filled:
            if r1_id.lower() == r2_id.lower():
                raise ValueError(
                    f"Independent review requires distinct Reviewer 1 and Reviewer 2 IDs on {cid!r} (got {r1_id!r})."
                )
            t1 = _parse_bool_flag(row1["reviewer_expected_trigger"], "reviewer_expected_trigger", id1)
            t2 = _parse_bool_flag(row2["reviewer_expected_trigger"], "reviewer_expected_trigger", id2)
            d1 = _normalize_domain(row1["reviewer_expected_policy_domain"], t1, id1)
            d2 = _normalize_domain(row2["reviewer_expected_policy_domain"], t2, id2)
            completed_pairs += 1
            r1_trigs.append(int(t1))
            r2_trigs.append(int(t2))
            r1_doms.append(d1)
            r2_doms.append(d2)
            if t1 == t2 and d1 == d2:
                agreements += 1
                status = "AGREED"
                final_trig = "TRUE" if t1 else "FALSE"
                final_dom = d1
                final_sev = row1["reviewer_severity_assessment"].strip() or ("HIGH" if t1 else "NONE")
                final_warr = row1["reviewer_human_review_warranted"].strip() or final_trig
            else:
                disagreements += 1
                status = "PENDING_ADJUDICATION"

        consolidated.append(
            {
                "case_id": cid,
                "original_text": row1["original_text"],
                "language_script": k["language_script"].strip(),
                "policy_domain_candidate": "",
                "reviewer_1_id": r1_id,
                "reviewer_1_expected_trigger": row1["reviewer_expected_trigger"].strip(),
                "reviewer_1_expected_policy_domain": row1["reviewer_expected_policy_domain"].strip(),
                "reviewer_1_severity": row1["reviewer_severity_assessment"].strip(),
                "reviewer_1_review_warranted": row1["reviewer_human_review_warranted"].strip(),
                "reviewer_1_confidence": row1["reviewer_confidence"].strip(),
                "reviewer_1_notes": row1["reviewer_notes"].strip(),
                "reviewer_2_id": r2_id,
                "reviewer_2_expected_trigger": row2["reviewer_expected_trigger"].strip(),
                "reviewer_2_expected_policy_domain": row2["reviewer_expected_policy_domain"].strip(),
                "reviewer_2_severity": row2["reviewer_severity_assessment"].strip(),
                "reviewer_2_review_warranted": row2["reviewer_human_review_warranted"].strip(),
                "reviewer_2_confidence": row2["reviewer_confidence"].strip(),
                "reviewer_2_notes": row2["reviewer_notes"].strip(),
                "adjudicator_id": "",
                "adjudication_timestamp": "",
                "final_expected_trigger": final_trig,
                "final_policy_domain": final_dom,
                "final_severity_assessment": final_sev,
                "final_human_review_warranted": final_warr,
                "adjudication_status": status,
                "adjudication_notes": "",
            }
        )

    if merged_adjudication_out is not None:
        out_p = Path(merged_adjudication_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with out_p.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(ADJUDICATION_COLUMNS))
            w.writeheader()
            w.writerows(sanitize_rows_for_csv(consolidated))

    trigger_kappa: float | None = None
    domain_kappa: float | None = None
    if completed_pairs > 0:
        if len(set(r1_trigs) | set(r2_trigs)) > 1:
            trigger_kappa = round(float(cohen_kappa_score(r1_trigs, r2_trigs)), 4)
        else:
            trigger_kappa = 1.0
        if len(set(r1_doms) | set(r2_doms)) > 1:
            domain_kappa = round(float(cohen_kappa_score(r1_doms, r2_doms)), 4)
        else:
            domain_kappa = 1.0

    merge_status = (
        "BLOCKED_PENDING_HUMAN_REVIEW"
        if completed_pairs < len(key_rows)
        else ("PENDING_ADJUDICATION" if disagreements > 0 else "READY_FOR_EVALUATION")
    )
    return {
        "merge_status": merge_status,
        "total_cases": len(key_rows),
        "completed_reviewer_pairs": completed_pairs,
        "agreements": agreements,
        "disagreements": disagreements,
        "raw_agreement_rate": round(agreements / completed_pairs, 4) if completed_pairs > 0 else None,
        "cohen_kappa_trigger": trigger_kappa,
        "cohen_kappa_domain": domain_kappa,
        "merged_adjudication_out": str(merged_adjudication_out) if merged_adjudication_out else None,
    }


def evaluate_policy_guardrail_human_adjudication(
    *,
    adjudication_csv: str | Path,
    cfg: EngineConfig | None = None,
) -> tuple[dict[str, Any], int]:
    """Evaluate frozen Policy Guardrail v2 strictly against human-adjudicated labels.

    Returns `(report_dict, exit_code)` where exit_code `2` signals incomplete or
    unadjudicated human review (`BLOCKED_PENDING_HUMAN_REVIEW`) and NEVER fabricates labels.
    """
    cfg = cfg or load_configs("configs")
    rows = _load_csv_rows(
        adjudication_csv,
        (
            "case_id",
            "original_text",
            "language_script",
            "final_expected_trigger",
            "final_policy_domain",
            "adjudication_status",
        ),
    )
    total = len(rows)
    if total == 0:
        raise ValueError(f"Adjudication CSV has 0 rows: {adjudication_csv}")

    completed = 0
    unresolved_ids: list[str] = []
    parsed_items: list[dict[str, Any]] = []
    for row in rows:
        cid = row["case_id"].strip()
        status = row["adjudication_status"].strip()
        trig_raw = row["final_expected_trigger"].strip()
        adj_id = row.get("adjudicator_id", "").strip()
        r1_id = row.get("reviewer_1_id", "").strip()
        r2_id = row.get("reviewer_2_id", "").strip()

        if status in UNRESOLVED_REVIEW_STATUSES or not trig_raw:
            unresolved_ids.append(cid)
            continue

        if status not in {"AGREED", "ADJUDICATED"}:
            raise ValueError(f"Row {cid!r} has invalid adjudication_status={status!r}.")
        if status == "ADJUDICATED" and not _is_valid_human_id(adj_id):
            raise ValueError(f"Row {cid!r} is marked ADJUDICATED without a valid human adjudicator_id ({adj_id!r}).")
        if status == "AGREED" and not (
            (_is_valid_human_id(r1_id) and _is_valid_human_id(r2_id)) or _is_valid_human_id(adj_id)
        ):
            raise ValueError(f"Row {cid!r} lacks valid human reviewer or adjudicator IDs.")

        exp_trig = _parse_bool_flag(trig_raw, "final_expected_trigger", cid)
        exp_dom = _normalize_domain(row.get("final_policy_domain", ""), exp_trig, cid)
        completed += 1
        parsed_items.append(
            {
                "case_id": cid,
                "original_text": row["original_text"],
                "language_script": row["language_script"].strip() or "unknown",
                "expected_trigger": exp_trig,
                "expected_domain": exp_dom,
                "adjudication_status": status,
            }
        )

    if completed < total:
        return (
            {
                "validation_status": "BLOCKED_PENDING_HUMAN_REVIEW",
                "adjudication_csv": str(adjudication_csv),
                "total_cases": total,
                "completed_adjudicated_cases": completed,
                "unresolved_cases": total - completed,
                "unresolved_case_ids_sample": unresolved_ids[:15],
                "human_grounded_metrics": None,
                "per_domain_metrics": None,
                "per_language_metrics": None,
                "owner_routing_metrics": None,
                "message": (
                    "Human adjudication is incomplete; refusing to fabricate accuracy metrics. "
                    "Complete blind Reviewer 1 + Reviewer 2 passes and adjudication before running evaluation."
                ),
            },
            2,
        )

    raws = [
        RawRecord(
            record_id=item["case_id"],
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="ST-QG1-HUMAN",
            timestamp=datetime(2026, 12, 1, 10, 0),
            raw_text=item["original_text"],
            provenance_tag="HUMAN_ADJUDICATED_QG1",
        )
        for item in parsed_items
    ]
    norms = normalize_batch(raws)

    outcomes: list[dict[str, Any]] = []
    false_positives: list[dict[str, Any]] = []
    false_negatives: list[dict[str, Any]] = []
    routing_errors: list[dict[str, Any]] = []
    tp_owner_exact = 0
    tp_total = 0
    pos_owner_exact = 0
    pos_total = 0

    for item, norm in zip(parsed_items, norms):
        alert = evaluate_policy_guardrail(norm, cfg.safety_lexicons)
        actual_trig = bool(alert.policy_flag)
        actual_owner: str | None = None
        actual_domain: str | None = None
        if alert.matched_categories:
            try:
                actual_domain, actual_owner, _ = resolve_policy_domain_route(
                    alert.matched_categories, cfg.department_routing
                )
            except RoutingConfigurationError as exc:
                routing_errors.append({"case_id": item["case_id"], "error": str(exc)})

        expected_trig = item["expected_trigger"]
        expected_owner: str | None = None
        if expected_trig:
            _, expected_owner, _ = resolve_policy_domain_route([item["expected_domain"]], cfg.department_routing)
            pos_total += 1
            if actual_trig and actual_owner == expected_owner:
                pos_owner_exact += 1

        owner_match = None
        if expected_trig and actual_trig:
            tp_total += 1
            owner_match = actual_owner == expected_owner
            if owner_match:
                tp_owner_exact += 1
            else:
                routing_errors.append(
                    {
                        "case_id": item["case_id"],
                        "expected_domain": item["expected_domain"],
                        "expected_owner": expected_owner,
                        "actual_categories": alert.matched_categories,
                        "actual_owner": actual_owner,
                    }
                )

        rec = {
            "case_id": item["case_id"],
            "language_script": item["language_script"],
            "expected_domain": item["expected_domain"],
            "expected": expected_trig,
            "actual": actual_trig,
            "expected_owner": expected_owner,
            "actual_domain": actual_domain,
            "actual_owner": actual_owner,
            "owner_exact": owner_match,
            "matched_categories": list(alert.matched_categories),
            "matched_spans": list(alert.matched_spans),
        }
        outcomes.append(rec)
        if (not expected_trig) and actual_trig:
            false_positives.append(rec)
        elif expected_trig and (not actual_trig):
            false_negatives.append(rec)

    overall = _compute_binary_slice_metrics(outcomes)

    # Domain-level one-vs-rest evaluation across all adjudicated cases
    per_domain: dict[str, Any] = {}
    for dom in POLICY_DOMAINS:
        dom_records = [
            {
                "expected": r["expected"] and r["expected_domain"] == dom,
                "actual": r["actual"] and (dom in r["matched_categories"] or r["actual_domain"] == dom),
            }
            for r in outcomes
        ]
        slice_stats = _compute_binary_slice_metrics(dom_records)
        dom_tp_items = [
            r
            for r in outcomes
            if r["expected"]
            and r["expected_domain"] == dom
            and r["actual"]
            and (dom in r["matched_categories"] or r["actual_domain"] == dom)
        ]
        dom_owner_hits = sum(1 for r in dom_tp_items if r["owner_exact"])
        slice_stats["tp_owner_exact"] = dom_owner_hits
        slice_stats["tp_owner_accuracy"] = round(dom_owner_hits / len(dom_tp_items), 4) if dom_tp_items else None
        slice_stats["tp_owner_accuracy_ci95"] = wilson_ci_95(dom_owner_hits, len(dom_tp_items))
        per_domain[dom] = slice_stats

    per_language: dict[str, Any] = {}
    for lang in sorted({r["language_script"] for r in outcomes}):
        lang_recs = [r for r in outcomes if r["language_script"] == lang]
        per_language[lang] = _compute_binary_slice_metrics(lang_recs)

    owner_metrics = {
        "tp_cases": tp_total,
        "tp_owner_exact": tp_owner_exact,
        "tp_owner_routing_accuracy": round(tp_owner_exact / tp_total, 4) if tp_total > 0 else None,
        "tp_owner_routing_ci95": wilson_ci_95(tp_owner_exact, tp_total),
        "positive_cases": pos_total,
        "positive_end_to_end_owner_exact": pos_owner_exact,
        "positive_end_to_end_owner_accuracy": round(pos_owner_exact / pos_total, 4) if pos_total > 0 else None,
        "positive_end_to_end_owner_ci95": wilson_ci_95(pos_owner_exact, pos_total),
        "routing_errors": routing_errors,
    }

    return (
        {
            "validation_status": "COMPLETED_HUMAN_ADJUDICATED_EVALUATION",
            "adjudication_csv": str(adjudication_csv),
            "total_cases": total,
            "completed_adjudicated_cases": completed,
            "unresolved_cases": 0,
            "human_grounded_metrics": overall,
            "per_domain_metrics": per_domain,
            "per_language_metrics": per_language,
            "owner_routing_metrics": owner_metrics,
            "false_positives": false_positives,
            "false_negatives": false_negatives,
        },
        0,
    )
