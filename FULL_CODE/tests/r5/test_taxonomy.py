from __future__ import annotations

import itertools

import pandas as pd
import pytest

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.taxonomy import SEVERITY_ORDER, SEVERITY_RANK, Taxonomy


@pytest.fixture(scope="module")
def real(r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    return b, Taxonomy.from_frame(b.taxonomy)


def test_counts_and_high_floor_set(real):
    _, tax = real
    assert len(tax.ids) == 33
    assert len(tax.operational_ids) == 30
    # Test-only literal: what the organiser CSV says today.
    assert tax.high_floor_ids == {"IT04", "IT06", "IT08", "IT10", "IT16", "IT17", "IT18"}
    assert tax.floor("IT27") == "medium"
    assert all(not tax.is_operational(i) for i in tax.ids if i.startswith("NI"))


def test_owner_and_floor_match_csv_row_by_row(real):
    b, tax = real
    for r in b.taxonomy.itertuples():
        assert tax.owner(r.issue_type_id) == r.owner_function.strip()
        assert tax.floor(r.issue_type_id) == r.policy_severity_floor.strip().lower()


def test_apply_floor_never_lowers_and_reaches_floor(real):
    _, tax = real
    pairs = list(itertools.product(tax.ids, SEVERITY_ORDER))
    ids, sevs = zip(*pairs, strict=False)
    out = tax.apply_floor(ids, sevs)
    for i, s, o in zip(ids, sevs, out, strict=False):
        assert SEVERITY_RANK[o] >= SEVERITY_RANK[s]
        assert SEVERITY_RANK[o] >= SEVERITY_RANK[tax.floor(i)]
        assert o in (s, tax.floor(i))


def test_no_training_label_below_floor(real):
    b, tax = real
    labels = b.labels
    assert (
        pd.Series(tax.apply_floor(labels["issue_type_id"], labels["severity"])) == labels["severity"].str.lower().values
    ).all()


def test_apply_floor_rejects_unknown_values(real):
    _, tax = real
    with pytest.raises(ValueError):
        tax.apply_floor(["ZZ99"], ["low"])
    with pytest.raises(ValueError):
        tax.apply_floor([tax.ids[0]], ["urgent"])


def test_taxonomy_follows_the_csv_not_code():
    df = pd.DataFrame(
        {
            "issue_type_id": ["XA1", "XB2"],
            "issue_type": ["a", "b"],
            "owner_function": ["Team A", "Team B"],
            "policy_severity_floor": ["critical", "low"],
            "is_actionable_category": ["1", "0"],
        }
    )
    tax = Taxonomy.from_frame(df)
    assert tax.high_floor_ids == {"XA1"} and tax.operational_ids == {"XA1"}
    assert list(tax.apply_floor(["XA1", "XB2"], ["low", "medium"])) == ["critical", "medium"]
