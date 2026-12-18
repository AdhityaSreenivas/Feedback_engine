from __future__ import annotations

import pandas as pd
import pytest

from feedback_engine.r5.experiment import dev_folds, labelled_weeks, locked_fold, prepare
from feedback_engine.r5.features import customer_turns, normalise_text
from feedback_engine.r5.heads import HeadConfig, R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.taxonomy import SEVERITY_RANK, Taxonomy


def test_customer_turns_and_normalisation():
    t = "Agent: hello how can I help Customer: freezer broken Agent: which branch Customer: Kothrud  "
    assert customer_turns(t) == "freezer broken Kothrud"
    assert customer_turns("no speakers here") == "no speakers here"
    assert normalise_text("  ＦＲＥＥＺＥＲ\tBroken ") == "freezer broken"


@pytest.fixture(scope="module")
def data(r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    fb, lab = prepare(b)
    return b, fb, lab, Taxonomy.from_frame(b.taxonomy)


def test_folds_come_from_calendar_positions(data):
    b, *_ = data
    w = labelled_weeks(b)
    a, c = dev_folds(b)
    lk = locked_fold(b)
    assert a.train_weeks == tuple(w[:7]) and a.test_weeks == tuple(w[7:9])
    assert c.train_weeks == tuple(w[:9]) and c.test_weeks == tuple(w[9:11])
    assert lk.train_weeks == tuple(w[:11]) and lk.test_weeks == tuple(w[11:13])
    for f in (a, c, lk):
        assert max(f.train_weeks) < min(f.test_weeks)


def test_routability_rule_holds_on_all_labels(data):
    """Operational records with no official store are actionable only for chain-level types."""
    _b, _fb, lab, tax = data
    model = R5Classifier(tax, HeadConfig()).fit(lab)
    op = lab["issue_type_id"].isin(tax.operational_ids)
    unrouted = op & (lab["n_official_stores"] == 0) & ~lab["issue_type_id"].isin(model.chain_level_types)
    assert unrouted.sum() > 0
    assert (lab.loc[unrouted, "actionable"].astype(int) == 0).all()
    assert (lab.loc[~op, "actionable"].astype(int) == 0).all()


def test_fold_model_is_leakage_safe_and_respects_rules(data):
    b, _fb, lab, tax = data
    fold = dev_folds(b)[0]
    train = lab[lab["week"].isin(fold.train_weeks)]
    test = lab[lab["week"].isin(fold.test_weeks)]
    model = R5Classifier(tax, HeadConfig()).fit(train)
    # Exact-text propagation table only holds training texts.
    assert set(model.text_to_issue) <= set(train["text"].map(normalise_text))
    pred = model.predict(test)
    assert len(pred) == len(test) and pred["feedback_id"].tolist() == test["feedback_id"].tolist()
    # Severity never below the taxonomy floor.
    floors = pred["issue_type_id"].map(tax.floors).map(SEVERITY_RANK)
    assert (pred["severity"].map(SEVERITY_RANK) >= floors).all()
    # Non-operational and non-routable predictions are never actionable.
    assert (pred.loc[~pred["issue_type_id"].isin(tax.operational_ids), "actionable"] == 0).all()
    assert (pred.loc[~pred["routable"], "actionable"] == 0).all()


def test_fit_is_deterministic(data):
    b, _fb, lab, tax = data
    fold = dev_folds(b)[0]
    train = lab[lab["week"].isin(fold.train_weeks)]
    test = lab[lab["week"].isin(fold.test_weeks)]
    p1 = R5Classifier(tax, HeadConfig()).fit(train).predict(test)
    p2 = R5Classifier(tax, HeadConfig()).fit(train).predict(test)
    pd.testing.assert_frame_equal(p1, p2)


def test_pinned_selected_config_matches_dev_summary():
    import json

    from feedback_engine.r5.model_configs import SELECTED

    from .conftest import FULL_CODE_ROOT

    summary = json.loads((FULL_CODE_ROOT / "experiments" / "r5" / "phase2" / "dev_summary.json").read_text())
    assert SELECTED.to_dict() == summary["selected_config"]


def test_tiny_training_set_drops_svm_but_still_predicts(data):
    _b, fb, lab, tax = data
    from feedback_engine.r5.model_configs import SELECTED

    first = lab["week"].min()
    model = R5Classifier(tax, SELECTED).fit(lab[lab["week"] == first])
    assert "svm" not in model.issue_kinds
    pred = model.predict(fb[fb["week"] == first])
    assert len(pred) == int((fb["week"] == first).sum())


def test_identical_unlabelled_texts_get_one_issue_type(data):
    """Same text, different channel and rating: the group shares the issue type with the highest mean probability."""
    _b, fb, lab, tax = data
    from feedback_engine.r5.model_configs import SELECTED

    clf = R5Classifier(tax, SELECTED).fit(lab[lab["week"].isin(lab["week"].unique()[:4])])
    unseen = fb[~fb["feedback_id"].isin(lab["feedback_id"])].head(40).copy()
    twins = pd.concat([unseen.assign(channel=c, rating=r) for c, r in (("in_app", 1), ("online_review", 5))])
    twins["feedback_id"] = [f"X{i}" for i in range(len(twins))]
    pred = clf.predict(twins.reset_index(drop=True))
    key = twins["text"].map(normalise_text).to_numpy()
    assert pd.Series(pred["issue_type_id"].to_numpy()).groupby(key).nunique().max() == 1
