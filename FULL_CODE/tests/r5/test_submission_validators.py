"""Submission validators: parity with the organiser evaluator's loaders and evidence check.

The evaluator is imported read-only from reference/r5_pack/evaluate.py; the organiser baseline is run
from its reference copy in a temporary folder. Neither file is modified.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.submission import (
    SubmissionError,
    check_flag_evidence,
    validate_detector_cmd,
    validate_flags,
    validate_predictions,
)
from feedback_engine.r5.taxonomy import Taxonomy

from .conftest import FULL_CODE_ROOT, REFERENCE_EVALUATE

PACK = FULL_CODE_ROOT / "reference" / "r5_pack"


@pytest.fixture(scope="module")
def evaluator():
    name = "_r5_reference_evaluate_sub"
    spec = importlib.util.spec_from_file_location(name, REFERENCE_EVALUATE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(name, None)


@pytest.fixture(scope="module")
def bundle(r5_data_dir):
    return load_bundle(r5_data_dir / "feedback.csv")


@pytest.fixture(scope="module")
def types(bundle):
    return Taxonomy.from_frame(bundle.taxonomy).ids


@pytest.fixture(scope="module")
def baseline_outputs(r5_data_dir, tmp_path_factory):
    """Run the untouched organiser baseline on a temp copy; returns its submission folder."""
    work = tmp_path_factory.mktemp("baseline_run")
    (work / "baseline").mkdir()
    shutil.copy2(PACK / "baseline" / "baseline.py", work / "baseline" / "baseline.py")
    shutil.copytree(r5_data_dir, work / "data")
    subprocess.run([sys.executable, "baseline/baseline.py"], cwd=work, check=True, capture_output=True, timeout=300)
    return work / "submission"


# --------------------------------------------------------------------------- predictions


def _pred_variants(base: pd.DataFrame) -> dict[str, tuple[pd.DataFrame | None, bool]]:
    """name -> (frame or None for a 0-byte file, evaluator should accept)."""
    v: dict[str, tuple[pd.DataFrame | None, bool]] = {}
    v["good_as_is"] = (base, True)
    g = base.copy()
    g["issue_type_id"] = g["issue_type_id"].str.lower()
    g["severity"] = g["severity"].str.upper()
    g["actionable"] = g["actionable"].map({"0": "false", "1": "TRUE"})
    v["good_case_and_bool_words"] = (g, True)
    g = base.copy()
    g["feedback_id"] = "  " + g["feedback_id"] + " "
    g["extra"] = "x"
    g = g.rename(columns={"severity": " severity "})
    v["good_padding_extra_column"] = (g, True)
    v["bad_missing_column"] = (base.drop(columns=["actionable"]), False)
    b = base.copy()
    b.loc[0, "feedback_id"] = ""
    v["bad_empty_id"] = (b, False)
    v["bad_duplicate_id"] = (pd.concat([base, base.head(1)]), False)
    b = base.copy()
    b.loc[0, "issue_type_id"] = "IT99"
    v["bad_issue_type"] = (b, False)
    b = base.copy()
    b.loc[0, "severity"] = "urgent"
    v["bad_severity"] = (b, False)
    b = base.copy()
    b.loc[0, "actionable"] = "yes"
    v["bad_actionable"] = (b, False)
    v["bad_zero_byte_file"] = (None, False)
    return v


def _write(tmp_path: Path, name: str, df: pd.DataFrame | None) -> Path:
    p = tmp_path / f"{name}.csv"
    if df is None:
        p.write_bytes(b"")
    else:
        df.to_csv(p, index=False)
    return p


def test_prediction_loader_parity(baseline_outputs, bundle, types, evaluator, tmp_path):
    base = pd.read_csv(baseline_outputs / "R5_predictions.csv", dtype=str, keep_default_na=False)
    ids = bundle.feedback["feedback_id"]
    checked = 0
    for name, (df, accept) in _pred_variants(base).items():
        p = _write(tmp_path, name, df)
        if accept:
            theirs = evaluator.load_predictions(p)
            ours = validate_predictions(p, ids, types)
            pd.testing.assert_frame_equal(ours.reset_index(drop=True), theirs.reset_index(drop=True), check_dtype=False)
        else:
            with pytest.raises(evaluator.FormatError):
                evaluator.load_predictions(p)
            with pytest.raises(SubmissionError):
                validate_predictions(p, ids, types)
        checked += 1
    print(f"\n[prediction loader parity] fixtures={checked}")


def test_prediction_stricter_rules(baseline_outputs, bundle, types, evaluator, tmp_path):
    base = pd.read_csv(baseline_outputs / "R5_predictions.csv", dtype=str, keep_default_na=False)
    ids = bundle.feedback["feedback_id"]
    for name, df in {
        "missing_rows": base.iloc[1:],
        "unknown_id": pd.concat([base, base.head(1).assign(feedback_id="FB-NOTREAL1")]),
    }.items():
        p = _write(tmp_path, name, df)
        evaluator.load_predictions(p)  # the evaluator accepts these...
        with pytest.raises(SubmissionError, match="exactly one row per feedback_id"):  # ...we do not
            validate_predictions(p, ids, types)


def test_sample_predictions_validate(bundle, types):
    """The organiser's sample predictions (kept only in the pack folder, not in our reference copy)."""
    folder = FULL_CODE_ROOT.parent.parent / "R5_Voice_of_Store_Engine" / "sample_submission"
    found = [folder / n for n in ("R5_sample_predictions.csv", "R5_predictions.csv") if (folder / n).is_file()]
    if not found:
        pytest.skip(f"organiser sample predictions not found in {folder}")
    sample = found[0]
    df = validate_predictions(sample, bundle.feedback["feedback_id"], types)
    assert len(df) == len(bundle.feedback)


# --------------------------------------------------------------------------- flags


def _flag_variants(base: pd.DataFrame) -> dict[str, tuple[pd.DataFrame | None, bool]]:
    v: dict[str, tuple[pd.DataFrame | None, bool]] = {}
    v["good_as_is"] = (base, True)
    v["good_header_only"] = (base.head(0), True)
    g = base.copy()
    g["store_id"] = " " + g["store_id"].str.lower()
    g["issue_type_id"] = g["issue_type_id"].str.lower()
    v["good_case_and_padding"] = (g, True)
    v["bad_no_evidence_column"] = (base.drop(columns=["evidence_feedback_ids"]), False)
    v["bad_missing_confidence"] = (base.drop(columns=["confidence"]), False)
    b = base.copy()
    b.loc[0, "as_of_week_start"] = (pd.Timestamp(b.loc[0, "as_of_week_start"]) + pd.Timedelta(days=2)).strftime(
        "%Y-%m-%d"
    )
    v["bad_not_monday"] = (b, False)
    b = base.copy()
    b.loc[0, "as_of_week_start"] = "1999-01-04"
    v["bad_week_outside_calendar"] = (b, False)
    b = base.copy()
    b.loc[0, "store_id"] = ""
    v["bad_empty_store"] = (b, False)
    b = base.copy()
    b.loc[0, "issue_type_id"] = "XX01"
    v["bad_issue_type"] = (b, False)
    for name, c in {"bad_conf_high": "1.5", "bad_conf_negative": "-0.1", "bad_conf_text": "high"}.items():
        b = base.copy()
        b.loc[0, "confidence"] = c
        v[name] = (b, False)
    v["bad_duplicate_key"] = (pd.concat([base, base.head(1)]), False)
    v["bad_zero_byte_file"] = (None, False)
    return v


def test_flag_loader_parity(baseline_outputs, bundle, types, evaluator, tmp_path):
    base = pd.read_csv(baseline_outputs / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    assert len(base) == 66
    checked = 0
    for name, (df, accept) in _flag_variants(base).items():
        p = _write(tmp_path, name, df)
        if accept:
            theirs = evaluator.load_flags(p)
            ours = validate_flags(p, bundle.calendar, bundle.stores, types)
            pd.testing.assert_frame_equal(ours.reset_index(drop=True), theirs.reset_index(drop=True), check_dtype=False)
        else:
            with pytest.raises(evaluator.FormatError):
                evaluator.load_flags(p)
            with pytest.raises(SubmissionError):
                validate_flags(p, bundle.calendar, bundle.stores, types)
        checked += 1
    print(f"\n[flag loader parity] fixtures={checked}")


def test_flag_unknown_store_is_stricter(baseline_outputs, bundle, types, evaluator, tmp_path):
    b = pd.read_csv(baseline_outputs / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    b.loc[0, "store_id"] = "ST-NOPE1"
    p = _write(tmp_path, "unknown_store", b)
    evaluator.load_flags(p)
    with pytest.raises(SubmissionError, match="store_master"):
        validate_flags(p, bundle.calendar, bundle.stores, types)


def test_sample_flags_validate(bundle, types):
    df = validate_flags(PACK / "sample_submission" / "R5_emerging_flags.csv", bundle.calendar, bundle.stores, types)
    assert len(df) == 2


# --------------------------------------------------------------------------- evidence


def _synthetic_bad_flags(flags: pd.DataFrame, bundle) -> pd.DataFrame:
    f0 = flags.iloc[0]
    other_store = sorted(set(bundle.stores["store_id"]) - {f0["store_id"]})[0]
    other_type = "IT01" if f0["issue_type_id"] != "IT01" else "IT02"
    next_monday = (pd.Timestamp(f0["as_of_week_start"]) + pd.Timedelta(weeks=1)).strftime("%Y-%m-%d")
    ids = f0["evidence_feedback_ids"]
    rows = [
        {**f0, "as_of_week_start": next_monday},  # other week
        {**f0, "store_id": other_store},  # other store
        {**f0, "issue_type_id": other_type},  # other type in our predictions
        {**f0, "evidence_feedback_ids": "FB-NOTREAL1;FB-NOTREAL2"},  # unknown ids
        {**f0, "evidence_feedback_ids": ids.split(";")[0]},  # too few ids
        {
            **f0,
            "evidence_feedback_ids": ids.lower().replace(";", ", ") + ";" + ids,
        },  # duplicates/case/commas: still valid
    ]
    return pd.DataFrame(rows)


def _both_evidence(flags_path: Path, preds_path: Path, bundle, types, evaluator, r5_data_dir):
    theirs_fl = evaluator.load_flags(flags_path)
    theirs_pred = evaluator.load_predictions(preds_path)
    ev = evaluator.Evidence(r5_data_dir / "feedback.csv", r5_data_dir / "store_master.csv")
    widx = {w: i + 1 for i, w in enumerate(evaluator.WEEK_STARTS)}
    t_valid, t_reasons = evaluator.check_evidence(
        theirs_fl, dict(zip(theirs_pred["feedback_id"], theirs_pred["issue_type_id"], strict=False)), ev, widx
    )
    ours_fl = validate_flags(flags_path, bundle.calendar, bundle.stores, types)
    ours_pred = validate_predictions(preds_path, bundle.feedback["feedback_id"], types)
    rep = check_flag_evidence(ours_fl, ours_pred, bundle)
    return t_valid, t_reasons, rep


def test_evidence_parity_on_baseline_flags(baseline_outputs, bundle, types, evaluator, r5_data_dir):
    t_valid, t_reasons, rep = _both_evidence(
        baseline_outputs / "R5_emerging_flags.csv",
        baseline_outputs / "R5_predictions.csv",
        bundle,
        types,
        evaluator,
        r5_data_dir,
    )
    mismatches = int((t_valid != rep.valid).sum())
    print(
        f"\n[evidence parity baseline] flags={len(t_valid)} valid_ours={int(rep.valid.sum())} "
        f"valid_theirs={int(t_valid.sum())} mismatches={mismatches} reasons={rep.reasons}"
    )
    assert len(t_valid) == 66 and mismatches == 0
    assert rep.reasons == t_reasons


def test_evidence_parity_on_synthetic_bad_flags(baseline_outputs, bundle, types, evaluator, r5_data_dir, tmp_path):
    base = pd.read_csv(baseline_outputs / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    # Start from a flag that is valid under the baseline's own predictions.
    _, _, rep0 = _both_evidence(
        baseline_outputs / "R5_emerging_flags.csv",
        baseline_outputs / "R5_predictions.csv",
        bundle,
        types,
        evaluator,
        r5_data_dir,
    )
    seed = base[rep0.valid].head(1)
    assert len(seed) == 1
    synth = _synthetic_bad_flags(seed, bundle)
    expected_reason = [
        "other_week",
        "other_store",
        "other_issue_type_in_your_predictions",
        "unknown_id",
        "too_few_ids",
        None,
    ]
    ours_valid, theirs_valid = [], []
    # One file per synthetic flag: several share (week, store, type), which both loaders reject as duplicates.
    for i, (row, reason) in enumerate(zip(synth.to_dict("records"), expected_reason, strict=False)):
        p = tmp_path / f"synthetic_{i}.csv"
        pd.DataFrame([row]).to_csv(p, index=False)
        t_valid, t_reasons, rep = _both_evidence(
            p, baseline_outputs / "R5_predictions.csv", bundle, types, evaluator, r5_data_dir
        )
        assert rep.reasons == t_reasons, (reason, rep.reasons, t_reasons)
        if reason:
            assert rep.reasons[reason] > 0, (reason, rep.reasons)
        ours_valid.append(bool(rep.valid[0]))
        theirs_valid.append(bool(t_valid[0]))
    print(f"\n[evidence parity synthetic] valid_ours={ours_valid} valid_theirs={theirs_valid}")
    assert ours_valid == theirs_valid == [False, False, False, False, False, True]


def test_evidence_check_survives_disguise(baseline_outputs, bundle, types, disguised_copy):
    flags = validate_flags(baseline_outputs / "R5_emerging_flags.csv", bundle.calendar, bundle.stores, types)
    preds = validate_predictions(baseline_outputs / "R5_predictions.csv", bundle.feedback["feedback_id"], types)
    orig = check_flag_evidence(flags, preds, bundle)

    fmap, smap = disguised_copy.feedback_id_map, disguised_copy.store_id_map
    dflags = flags.copy()
    dflags["store_id"] = dflags["store_id"].map(smap)
    dflags["as_of_week_start"] = (pd.to_datetime(dflags["as_of_week_start"]) + disguised_copy.shift).dt.strftime(
        "%Y-%m-%d"
    )
    dflags["evidence_feedback_ids"] = dflags["evidence_feedback_ids"].map(
        lambda s: ";".join(fmap[x] for x in s.split(";"))
    )
    dpreds = preds.assign(feedback_id=preds["feedback_id"].map(fmap))
    dbundle = load_bundle(disguised_copy.data_dir / "feedback.csv")
    validate_flags(dflags, dbundle.calendar, dbundle.stores, types)
    disg = check_flag_evidence(dflags, dpreds, dbundle)
    assert disg.valid.tolist() == orig.valid.tolist()
    assert disg.reasons == orig.reasons


# --------------------------------------------------------------------------- detector command


@pytest.mark.parametrize(
    "text",
    [
        "python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}\n",
        "python FULL_CODE/r5/cli/detect_weekly.py --feedback {feedback} --as-of {asof} --out {out}",
    ],
)
def test_detector_cmd_good(text):
    assert validate_detector_cmd(text).startswith("FULL_CODE/")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "python baseline/baseline.py --feedback {feedback} --as-of {asof} --out {out}",  # not under FULL_CODE
        "python FULL_CODE/detect.py --feedback data/feedback.csv --as-of {asof} --out {out}",  # placeholder replaced
        "python FULL_CODE/detect.py --as-of {asof} --feedback {feedback} --out {out}",  # wrong order
        "python3 FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}",  # not 'python'
        "python FULL_CODE/detect.sh --feedback {feedback} --as-of {asof} --out {out}",
        "python FULL_CODE/../evil.py --feedback {feedback} --as-of {asof} --out {out}",
        "python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}\npython other.py",
        "python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out} --fast",
    ],
)
def test_detector_cmd_bad(text):
    with pytest.raises(SubmissionError):
        validate_detector_cmd(text)


def test_sample_detector_cmd_has_the_official_shape():
    text = (PACK / "sample_submission" / "detector_cmd.txt").read_text(encoding="utf-8")
    assert validate_detector_cmd(text, require_full_code=False) == "baseline/baseline.py"
    with pytest.raises(SubmissionError):  # our own submission must point into FULL_CODE/
        validate_detector_cmd(text)
