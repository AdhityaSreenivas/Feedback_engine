#!/usr/bin/env python3
"""Isolated configuration-only Round 2 data cutover rehearsal & fail-closed probe runner.

Constructs a temporary mock organiser schema and synthetic fixture (`SYNTHETIC_DEV_ONLY`,
NEVER official RT-05 organiser records, labels, or taxonomy definitions) inside a temp
directory, exercises configuration-only swaps (`taxonomy.yaml`, `department_routing.yaml`,
`exposure.yaml`, `eval.yaml`) through `round2_preflight` and `run_level1_pipeline`, and
verifies fail-closed rejection on schema errors, unknown stores, invalid timestamps,
incomplete/mixed exposures, and mixed provenance.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = str(REPO_ROOT / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import round2_preflight  # noqa: E402

from feedback_engine.config import load_configs  # noqa: E402
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord  # noqa: E402
from feedback_engine.evaluation import run_level1_pipeline  # noqa: E402
from feedback_engine.ingestion import validate_round2_dataset  # noqa: E402
from feedback_engine.models import Level1ClassifierBundle  # noqa: E402
from feedback_engine.normalisation import normalize_batch  # noqa: E402

OWNERS = ("Store Ops", "Supply Chain", "Merchandising", "Digital", "HR")


def run_cutover_rehearsal(base_config_dir: str | Path = "configs") -> dict[str, Any]:
    """Execute config-only Round 2 cutover rehearsal and fail-closed probes in tmpdir."""
    base_cfg = load_configs(base_config_dir)
    n_mock_cats = 28
    mock_categories = [f"Mock_Organiser_Cat_{idx:02d}" for idx in range(1, n_mock_cats + 1)]

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp = Path(tmp_dir_str)
        cfg_dir = tmp / "mock_organiser_configs"
        cfg_dir.mkdir(parents=True, exist_ok=True)

        tax_cfg = {
            "schema_status": "MOCK_ORGANISER_REHEARSAL_NOT_OFFICIAL_RT05",
            "taxonomy_version": "mock-rehearsal-28c",
            "severity_levels": ["LOW", "MEDIUM", "HIGH"],
            "severity_encoding": {
                "low": "LOW",
                "medium": "MEDIUM",
                "high": "HIGH",
                "1": "LOW",
                "2": "MEDIUM",
                "3": "HIGH",
            },
            "actionable_labels": {"non_actionable": 0, "actionable": 1},
            "issue_types": [
                {
                    "id": cat,
                    "description": f"Synthetic mock organiser category {cat}",
                    "default_severity_prior": "MEDIUM",
                }
                for cat in mock_categories
            ],
        }
        routing_cfg = {
            "owning_functions": list(OWNERS),
            "default_owner": "Store Ops",
            "issue_to_owner": {cat: OWNERS[idx % len(OWNERS)] for idx, cat in enumerate(mock_categories)},
            "policy_domain_routing": dict(base_cfg.department_routing["policy_domain_routing"]),
            "policy_domain_priority": list(base_cfg.department_routing.get("policy_domain_priority", [])),
            "policy_domain_issue_labels": dict(base_cfg.department_routing.get("policy_domain_issue_labels", {})),
            "sla_target_policy_note": "Mock rehearsal configurable target",
            "sla_by_disposition": dict(base_cfg.department_routing["sla_by_disposition"]),
        }
        exposure_cfg = {
            "exposure_field": "transaction_count",
            "exposure_units": "relative_monthly_transactions",
            "is_proxy": False,
            "proxy_note": "Mock rehearsal using authoritative transaction_count column.",
            "covariates": ["region", "store_format", "city_tier"],
            "cold_start": copy.deepcopy(base_cfg.exposure["cold_start"]),
            "baseline_warmup": copy.deepcopy(base_cfg.exposure["baseline_warmup"]),
        }
        eval_cfg = copy.deepcopy(base_cfg.eval)
        eval_cfg["schema_mapping"] = {
            "feedback": {
                "ext_record_id": "source_record_id",
                "org_channel": "source_channel",
                "outlet_code": "store_id",
                "created_utc": "timestamp",
                "body": "raw_text",
                "stars": "rating",
            },
            "store_master": {
                "outlet_code": "store_id",
                "zone": "region",
                "tx_vol": "transaction_count",
            },
        }
        eval_cfg["channel_aliases"] = {
            "google_web_review": "online_review",
            "ios_app_feedback": "app_rating",
            "store_chat_note": "staff_whatsapp",
            "ivr_call_log": "call_transcript",
        }
        stats_cfg = copy.deepcopy(base_cfg.stats)
        stats_cfg["multiple_testing"]["monte_carlo_null_simulations"] = 40

        for fname, obj in (
            ("taxonomy.yaml", tax_cfg),
            ("department_routing.yaml", routing_cfg),
            ("safety_lexicons.yaml", base_cfg.safety_lexicons),
            ("exposure.yaml", exposure_cfg),
            ("model.yaml", base_cfg.model),
            ("stats.yaml", stats_cfg),
            ("eval.yaml", eval_cfg),
        ):
            (cfg_dir / fname).write_text(yaml.safe_dump(obj, sort_keys=False), encoding="utf-8")

        rehearsal_cfg = load_configs(cfg_dir)

        stores: list[StoreMasterRecord] = []
        regions = ["North", "South", "East", "West"]
        for s_idx in range(8):
            stores.append(
                StoreMasterRecord(
                    store_id=f"MOCK_ST_{s_idx + 1:02d}",
                    region=regions[s_idx % len(regions)],
                    transaction_count=float(4000 + s_idx * 1500),
                    store_format="express" if s_idx < 2 else "standard",
                )
            )

        st_csv = tmp / "mock_stores.csv"
        with st_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["outlet_code", "zone", "tx_vol", "store_format"])
            w.writeheader()
            for st in stores:
                w.writerow(
                    {
                        "outlet_code": st.store_id,
                        "zone": st.region,
                        "tx_vol": str(st.transaction_count),
                        "store_format": st.store_format,
                    }
                )

        raw_channels = ("google_web_review", "ios_app_feedback", "store_chat_note", "ivr_call_log")
        base_dt = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
        fb_rows: list[dict[str, str]] = []
        raw_objs: list[RawRecord] = []
        y_issues: list[str] = []
        y_sevs: list[str] = []
        y_acts: list[int] = []
        canon_map = {
            "google_web_review": SourceChannel.ONLINE_REVIEW,
            "ios_app_feedback": SourceChannel.APP_RATING,
            "store_chat_note": SourceChannel.STAFF_WHATSAPP,
            "ivr_call_log": SourceChannel.CALL_TRANSCRIPT,
        }
        seq = 0
        for day in range(28):
            for s_idx, st in enumerate(stores):
                seq += 1
                raw_ch = raw_channels[(s_idx + day) % len(raw_channels)]
                cat = mock_categories[(seq - 1) % len(mock_categories)]
                sev = ["LOW", "MEDIUM", "HIGH"][(seq - 1) % 3]
                act = 1 if (seq % 4 != 0) else 0
                ts = base_dt + timedelta(days=day, hours=s_idx, minutes=(seq % 59))
                txt = f"Synthetic rehearsal feedback {seq:03d} on {cat} for {st.store_id}."
                fb_rows.append(
                    {
                        "ext_record_id": f"MEXT_{seq:04d}",
                        "org_channel": raw_ch,
                        "outlet_code": st.store_id,
                        "created_utc": ts.isoformat(),
                        "body": txt,
                        "stars": str(1 + (seq % 5)) if raw_ch in {"google_web_review", "ios_app_feedback"} else "",
                        "provenance_tag": "SYNTHETIC_DEV_ONLY",
                    }
                )
                raw_objs.append(
                    RawRecord(
                        record_id=f"MREC_{seq:04d}",
                        source_record_id=f"MEXT_{seq:04d}",
                        source_channel=canon_map[raw_ch],
                        store_id=st.store_id,
                        timestamp=ts.replace(tzinfo=None),
                        raw_text=txt,
                        provenance_tag="SYNTHETIC_DEV_ONLY",
                    )
                )
                y_issues.append(cat)
                y_sevs.append(sev)
                y_acts.append(act)

        fb_csv = tmp / "mock_feedback.csv"
        with fb_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(
                fh,
                fieldnames=[
                    "ext_record_id",
                    "org_channel",
                    "outlet_code",
                    "created_utc",
                    "body",
                    "stars",
                    "provenance_tag",
                ],
            )
            w.writeheader()
            w.writerows(fb_rows)

        # Train mock 28-class bundle strictly inside tmpdir
        norms = normalize_batch(raw_objs)
        bundle = Level1ClassifierBundle(rehearsal_cfg.model["level1_baseline"])
        bundle.fit(
            norms,
            raw_objs,
            y_issues,
            y_sevs,
            y_acts,
        )
        model_path = tmp / "mock_28c.joblib"
        bundle.save(model_path)

        preflight_rep, preflight_code = round2_preflight.run_preflight(
            manifest_path=Path(base_config_dir).parent / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
            config_dir=cfg_dir,
            feedback_file=fb_csv,
            store_master=st_csv,
            model_artifact=model_path,
            allow_synthetic=True,
        )

        # Verify full pipeline executes with zero Python changes under swapped 28-class schema
        val_clean = validate_round2_dataset(
            feedback_path=fb_csv, store_master_path=st_csv, cfg=rehearsal_cfg, allow_synthetic=True
        )
        pipe_res = run_level1_pipeline(
            raw_records=val_clean.valid_records,
            stores=val_clean.valid_stores,
            cfg=rehearsal_cfg,
            model_bundle=bundle,
            output_dir=tmp / "mock_pipe_out",
        )

        # Fail-closed probes
        # Probe 1: Incomplete routing (drop 1 category from issue_to_owner)
        bad_route_dir = tmp / "bad_route_cfg"
        bad_route_dir.mkdir()
        for fname in (
            "taxonomy.yaml",
            "safety_lexicons.yaml",
            "exposure.yaml",
            "model.yaml",
            "stats.yaml",
            "eval.yaml",
        ):
            (bad_route_dir / fname).write_text((cfg_dir / fname).read_text(encoding="utf-8"), encoding="utf-8")
        bad_routing = copy.deepcopy(routing_cfg)
        bad_routing["issue_to_owner"].pop(mock_categories[-1])
        (bad_route_dir / "department_routing.yaml").write_text(
            yaml.safe_dump(bad_routing, sort_keys=False), encoding="utf-8"
        )
        p_route_rep, p_route_code = round2_preflight.run_preflight(
            manifest_path=Path(base_config_dir).parent / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
            config_dir=bad_route_dir,
            feedback_file=fb_csv,
            store_master=st_csv,
            allow_synthetic=True,
        )

        # Probe 2: Missing required column (`created_utc` removed -> INVALID schema)
        bad_schema_csv = tmp / "bad_schema.csv"
        with bad_schema_csv.open("w", newline="", encoding="utf-8") as fh:
            cols_no_ts = ["ext_record_id", "org_channel", "outlet_code", "body", "provenance_tag"]
            w = csv.DictWriter(fh, fieldnames=cols_no_ts)
            w.writeheader()
            w.writerow({k: fb_rows[0][k] for k in cols_no_ts})
        res_bad_schema = validate_round2_dataset(
            feedback_path=bad_schema_csv, store_master_path=st_csv, cfg=rehearsal_cfg, allow_synthetic=True
        )

        # Probe 3: Unknown store ID + invalid timestamp
        bad_rows_csv = tmp / "bad_rows.csv"
        with bad_rows_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(fb_rows[0].keys()))
            w.writeheader()
            row_unk = dict(fb_rows[0], outlet_code="NON_EXISTENT_999")
            row_ts = dict(fb_rows[1], created_utc="not-a-timestamp")
            w.writerows([row_unk, row_ts])
        res_bad_rows = validate_round2_dataset(
            feedback_path=bad_rows_csv, store_master_path=st_csv, cfg=rehearsal_cfg, allow_synthetic=True
        )

        # Probe 4: Incomplete/mixed exposure (half stores lack tx_vol when transaction_count configured)
        mixed_exp_csv = tmp / "mixed_exp_stores.csv"
        with mixed_exp_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["outlet_code", "zone", "tx_vol", "store_size"])
            w.writeheader()
            w.writerow({"outlet_code": stores[0].store_id, "zone": "North", "tx_vol": "5000", "store_size": ""})
            w.writerow({"outlet_code": stores[1].store_id, "zone": "South", "tx_vol": "", "store_size": "2000"})
        res_mixed_exp = validate_round2_dataset(
            feedback_path=fb_csv, store_master_path=mixed_exp_csv, cfg=rehearsal_cfg, allow_synthetic=True
        )

        # Probe 5: Mixed synthetic + real provenance rejection (allow_synthetic=False AND mixed batch)
        mixed_prov_csv = tmp / "mixed_prov.csv"
        with mixed_prov_csv.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(fb_rows[0].keys()))
            w.writeheader()
            w.writerow(dict(fb_rows[0], provenance_tag="SYNTHETIC_DEV_ONLY"))
            w.writerow(dict(fb_rows[1], provenance_tag="PRODUCTION_OR_ORGANISER"))
        res_mixed_prov = validate_round2_dataset(
            feedback_path=mixed_prov_csv, store_master_path=st_csv, cfg=rehearsal_cfg, allow_synthetic=True
        )
        res_synth_blocked = validate_round2_dataset(
            feedback_path=fb_csv, store_master_path=st_csv, cfg=rehearsal_cfg, allow_synthetic=False
        )

    return {
        "rehearsal_provenance_tag": "SYNTHETIC_DEV_ONLY_MOCK_ORGANISER_SCHEMA",
        "disclaimer": (
            "Executed strictly inside isolated temporary workspace using mock organiser taxonomy "
            "and synthetic data. Zero real RT-05 organiser records or official labels were touched."
        ),
        "config_only_cutover": {
            "preflight_exit_code": preflight_code,
            "preflight_status": preflight_rep["preflight_status"],
            "inputs_preserved_read_only": preflight_rep["inputs_preserved_read_only"],
            "taxonomy_categories": preflight_rep["taxonomy_and_routing"]["category_count"],
            "valid_routing": preflight_rep["taxonomy_and_routing"]["valid_routing"],
            "model_compatible": preflight_rep["model_compatibility"]["compatible"],
            "exposure_variable_used": preflight_rep["dataset_validation"]["data_quality"]["exposure_provenance"][
                "exposure_variable_used"
            ],
            "exposure_is_proxy": preflight_rep["dataset_validation"]["data_quality"]["exposure_provenance"]["is_proxy"],
            "zero_group_leakage": preflight_rep["split_audit"]["group_overlap"]["zero_group_leakage"],
            "zero_store_leakage": preflight_rep["split_audit"]["store_overlap"]["zero_store_leakage"],
            "pipeline_hypotheses_tested": pipe_res["n_anomaly_hypotheses"],
            "pipeline_expected_hypotheses": len(stores) * n_mock_cats,
        },
        "fail_closed_probes": {
            "incomplete_routing_exit_code": p_route_code,
            "incomplete_routing_status": p_route_rep["preflight_status"],
            "missing_column_status": res_bad_schema.report["readiness_status"],
            "missing_columns": res_bad_schema.report["schema_validation"]["feedback_missing_required_columns"],
            "unknown_store_and_bad_ts_status": res_bad_rows.report["readiness_status"],
            "unknown_store_and_bad_ts_codes": sorted(
                {f["code"] for f in res_bad_rows.report["findings_sample"] if f["severity"] == "rejected"}
            ),
            "mixed_exposure_status": res_mixed_exp.report["readiness_status"],
            "mixed_exposure_codes": sorted(
                {f["code"] for f in res_mixed_exp.report["findings_sample"] if f["severity"] == "rejected"}
            ),
            "mixed_provenance_status": res_mixed_prov.report["readiness_status"],
            "mixed_provenance_error": res_mixed_prov.report["provenance"]["error"],
            "synthetic_blocked_on_real_cutover_status": res_synth_blocked.report["readiness_status"],
            "synthetic_blocked_error": res_synth_blocked.report["provenance"]["error"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute isolated mock organiser Round 2 cutover rehearsal.")
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    payload = run_cutover_rehearsal(base_config_dir=args.config_dir)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
