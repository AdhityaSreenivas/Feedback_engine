#!/usr/bin/env python
"""RT-05 Phase 2: classifier selection on dev folds, one locked-fold run, final in-sample scoring.

  dev     run the base and every challenger on both development folds; select by the official
          composite (a change is kept only if it beats the incumbent on BOTH dev folds)
  locked  run the locked confirmation fold ONCE for the selected configuration (refuses to re-run)
  final   train on all public labels, write submission/R5_predictions.csv, validate it, and score it
          with the untouched reference evaluator (an IN-SAMPLE number)

Outputs go to FULL_CODE/experiments/r5/phase2/.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

from feedback_engine.r5.evalref import REFERENCE_EVALUATE, load_reference_evaluator
from feedback_engine.r5.experiment import dev_folds, locked_fold, prepare, run_fold, write_json
from feedback_engine.r5.heads import HeadConfig, R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import ALL, BASE, CHALLENGERS, diff_from_base
from feedback_engine.r5.submission import validate_predictions
from feedback_engine.r5.taxonomy import Taxonomy

FULL_CODE = Path(__file__).resolve().parents[2]
OUT = FULL_CODE / "experiments" / "r5" / "phase2"


def env() -> dict:
    return {
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "sklearn": sklearn.__version__,
    }


def composite(r: dict) -> float:
    return r["official"]["classification_score"]


def run_dev(feedback: Path) -> None:
    b = load_bundle(feedback)
    fb, lab = prepare(b)
    folds = dev_folds(b)
    results: dict[str, dict] = {}

    def evaluate(cfg: HeadConfig) -> dict:
        per = {f.name: run_fold(b, fb, lab, cfg, f) for f in folds}
        write_json(OUT / "dev" / f"{cfg.name}.json", {"config": cfg.to_dict(), "env": env(), "folds": per})
        res = {f: composite(r) for f, r in per.items()}
        res["mean"] = round(float(np.mean(list(res.values()))), 6)
        print(f"{cfg.name:32s} " + "  ".join(f"{k}={v:.4f}" for k, v in res.items()), flush=True)
        return res

    results[BASE.name] = evaluate(BASE)
    fold_names = [f.name for f in folds]
    base = results[BASE.name]
    winners = []
    for name, cfg in CHALLENGERS.items():
        results[name] = evaluate(cfg)
        if all(results[name][f] > base[f] for f in fold_names):
            winners.append(name)

    selected, combined_name = BASE.name, None
    if winners:
        best_single = max(winners, key=lambda n: results[n]["mean"])
        selected = best_single
        if len(winners) > 1:
            # Apply winners from the lowest to the highest dev mean, so when two winners set the same field
            # (e.g. two different issue models) the better one's value is the one kept.
            changes: dict = {}
            for n in sorted(winners, key=lambda n: results[n]["mean"]):
                changes.update(diff_from_base(ALL[n]))
            label = "+".join(f"{k}={v}" for k, v in sorted(changes.items()))
            combined = replace(BASE, name="combined[" + label + "]", **changes)
            ALL[combined.name] = combined
            combined_name = combined.name
            results[combined.name] = evaluate(combined)
            if all(results[combined.name][f] > results[best_single][f] for f in fold_names):
                selected = combined.name
    sel_cfg = ALL[selected]
    summary = {
        "rule": "a challenger is kept only if its official composite beats lr_base on BOTH dev folds; "
        "if several win, their changes are combined (a field set by two winners takes the value of the winner with "
        "the higher dev mean) and the combination is kept only if it beats the best single winner on both folds",
        "folds": {f.name: {"train_weeks": list(f.train_weeks), "test_weeks": list(f.test_weeks)} for f in folds},
        "composite_by_config": results,
        "winners_vs_base": winners,
        "combined_config": combined_name,
        "selected": selected,
        "selected_config": sel_cfg.to_dict(),
        "env": env(),
    }
    write_json(OUT / "dev_summary.json", summary)
    print(f"\nselected: {selected}")


def run_locked(feedback: Path) -> None:
    out = OUT / "locked_fold.json"
    if out.exists():
        sys.exit(f"{out} already exists: the locked fold is run once and never re-run.")
    summary = json.loads((OUT / "dev_summary.json").read_text())
    cfg = HeadConfig(**summary["selected_config"])
    b = load_bundle(feedback)
    fb, lab = prepare(b)
    r = run_fold(b, fb, lab, cfg, locked_fold(b))
    write_json(
        out,
        {
            "config": cfg.to_dict(),
            "env": env(),
            "note": "run once on the dev-selected configuration; nothing tuned after",
            "result": r,
        },
    )
    print(json.dumps(r["official"], indent=2))


def run_final(feedback: Path, submission_dir: Path) -> None:
    summary = json.loads((OUT / "dev_summary.json").read_text())
    cfg = HeadConfig(**summary["selected_config"])
    b = load_bundle(feedback)
    tax = Taxonomy.from_frame(b.taxonomy)
    fb, lab = prepare(b)
    model = R5Classifier(tax, cfg).fit(lab)
    pred = model.predict(fb)
    out = pred[["feedback_id", "issue_type_id", "severity", "actionable"]]
    validated = validate_predictions(out, b.feedback["feedback_id"], tax.ids)
    submission_dir.mkdir(parents=True, exist_ok=True)
    pred_path = submission_dir / "R5_predictions.csv"
    out.to_csv(pred_path, index=False)

    ev = load_reference_evaluator()
    with tempfile.TemporaryDirectory() as tmp:
        # No flags file of ours exists yet: score classification with a header-only flags file in a temp folder.
        flags = Path(tmp) / "R5_emerging_flags.csv"
        flags.write_text(",".join(ev.FLAG_COLS) + "\n", encoding="utf-8")
        p = ev.load_predictions(pred_path)
        fl = ev.load_flags(flags)
        truth = ev.load_truth(b.data_dir / "feedback_labels_train.csv")
        res = ev.score(p, truth, fl, None)
    payload = {
        "label": (
            "IN-SAMPLE: model trained on all 3,000 public labels and scored on "
            "those same labels. Not an estimate of hidden-split performance."
        ),
        "config": cfg.to_dict(),
        "env": env(),
        "evaluator": str(REFERENCE_EVALUATE.relative_to(FULL_CODE)),
        "flags_used_for_scoring": (
            "header-only temporary file (no detector yet); lead score is therefore not meaningful"
        ),
        "n_predictions": len(validated),
        "prediction_mix": {
            "issue_type_top10": out["issue_type_id"].value_counts().head(10).to_dict(),
            "severity": out["severity"].value_counts().to_dict(),
            "actionable": out["actionable"].value_counts().to_dict(),
            "exact_text_propagated": int(pred["exact_text_propagated"].sum()),
        },
        "chain_level_types_learned": sorted(model.chain_level_types),
        "official_in_sample": {
            k: res[k]
            for k in (
                "issue_type_macro_f1",
                "severity_weighted_f1",
                "actionable_f1",
                "classification_score",
                "precision_statement",
            )
        },
    }
    write_json(OUT / "final_in_sample.json", payload)
    print(json.dumps(payload["official_in_sample"], indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["dev", "locked", "final"])
    ap.add_argument("--feedback", default=str(FULL_CODE.parent / "data" / "feedback.csv"))
    ap.add_argument("--submission-dir", default=str(FULL_CODE.parent / "submission"))
    a = ap.parse_args()
    {
        "dev": lambda: run_dev(Path(a.feedback)),
        "locked": lambda: run_locked(Path(a.feedback)),
        "final": lambda: run_final(Path(a.feedback), Path(a.submission_dir)),
    }[a.step]()


if __name__ == "__main__":
    main()
