"""Parity between our official store attribution and the organiser evaluator's Evidence.belongs().

The evaluator is imported read-only from the untouched reference copy; it is never edited.
"""

from __future__ import annotations

import importlib.util
import random
import sys

import pandas as pd
import pytest

from feedback_engine.r5.attribution import (
    METHOD_AMBIGUOUS,
    METHOD_LOCALITY_SUBSTRING,
    METHOD_LOCALITY_WORD,
    METHOD_STORE_ID,
    METHOD_UNRESOLVED,
    locality_by_store,
    locality_of,
    normalise_evidence_ids,
    official_belongs,
    official_candidate_stores,
    product_attribution,
)
from feedback_engine.r5.io import load_bundle

from .conftest import REFERENCE_EVALUATE


@pytest.fixture(scope="module")
def evaluator():
    if not REFERENCE_EVALUATE.is_file():
        pytest.skip("reference evaluate.py not found")
    name = "_r5_reference_evaluate"
    spec = importlib.util.spec_from_file_location(name, REFERENCE_EVALUATE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(name, None)


def _parity_on(folder, evaluator) -> tuple[int, int, int]:
    """Return (pairs_checked, mismatches, candidate_rows_checked) for one data folder."""
    ev = evaluator.Evidence(folder / "feedback.csv", folder / "store_master.csv")
    b = load_bundle(folder / "feedback.csv")
    loc = locality_by_store(b.stores)
    all_stores = sorted(loc)
    candidates = official_candidate_stores(b.feedback, b.stores)
    rng = random.Random(0)

    pairs = mismatches = 0
    for fid, sid, text, cands in zip(
        b.feedback["feedback_id"], b.feedback["store_id"], b.feedback["text"], candidates, strict=False
    ):
        targets = set(cands)
        if sid:
            targets.add(sid)
        targets.update(rng.sample(all_stores, 3))
        for store in sorted(targets):
            pairs += 1
            if official_belongs(sid, text, store, loc) != ev.belongs(fid, store):
                mismatches += 1

    # Candidate sets must equal the evaluator's verdict over every store, for every row.
    cand_mismatch = 0
    for fid, cands in zip(b.feedback["feedback_id"], candidates, strict=False):
        expected = [s for s in all_stores if ev.belongs(fid, s)]
        if sorted(cands) != expected:
            cand_mismatch += 1
    assert cand_mismatch == 0, f"{cand_mismatch} rows whose candidate stores differ from Evidence.belongs"
    return pairs, mismatches, len(candidates)


def test_parity_with_evaluator_on_real_data(r5_data_dir, evaluator):
    pairs, mismatches, rows = _parity_on(r5_data_dir, evaluator)
    print(f"\n[parity real] rows={rows} pairs_checked={pairs} mismatches={mismatches}")
    assert rows > 0 and pairs > rows
    assert mismatches == 0


def test_parity_with_evaluator_on_disguised_copy(disguised_copy, evaluator):
    pairs, mismatches, rows = _parity_on(disguised_copy.data_dir, evaluator)
    print(f"\n[parity disguised] rows={rows} pairs_checked={pairs} mismatches={mismatches}")
    assert mismatches == 0


def test_disguised_copy_attribution_matches_original_after_unmapping(r5_data_dir, disguised_copy):
    orig = load_bundle(r5_data_dir / "feedback.csv")
    disg = load_bundle(disguised_copy.data_dir / "feedback.csv")
    sun = disguised_copy.store_id_unmap
    fun = disguised_copy.feedback_id_unmap

    o = pd.Series(official_candidate_stores(orig.feedback, orig.stores).to_numpy(), index=orig.feedback["feedback_id"])
    d = official_candidate_stores(disg.feedback, disg.stores)
    d = pd.Series([sorted(sun[s] for s in v) for v in d], index=disg.feedback["feedback_id"].map(fun))
    assert set(d.index) == set(o.index)
    assert all(sorted(o[k]) == d[k] for k in o.index)

    po = product_attribution(orig.feedback, orig.stores).set_index(orig.feedback["feedback_id"])
    pdg = product_attribution(disg.feedback, disg.stores).set_index(disg.feedback["feedback_id"].map(fun))
    pdg["attributed_store_id"] = pdg["attributed_store_id"].map(lambda s: sun[s] if s else s)
    pdg = pdg.loc[po.index]
    assert (po["attribution_method"] == pdg["attribution_method"]).all()
    assert (po["attributed_store_id"] == pdg["attributed_store_id"]).all()

    # Dates moved by whole weeks: created_at shift is exact and week indices are unchanged.
    from feedback_engine.r5.weeks import week_index_from_calendar

    oc = orig.feedback.set_index("feedback_id")["created_at"]
    dc = disg.feedback.set_index(disg.feedback["feedback_id"].map(fun))["created_at"].loc[oc.index]
    assert ((dc - oc) == disguised_copy.shift).all()
    assert (
        week_index_from_calendar(oc, orig.calendar).to_numpy() == week_index_from_calendar(dc, disg.calendar).to_numpy()
    ).all()


# ------------------------------- synthetic edge cases ---------------------------------------------

STORES = pd.DataFrame(
    {
        "store_id": ["ST-AAA01", "ST-BBB02", "ST-CCC03"],
        "store_name": ["Saffron Market Kothrud", "Saffron Express KK Nagar", "Saffron Hyper Aundh"],
    }
)
LOC = locality_by_store(STORES)


def test_locality_matches_evaluator_rule():
    assert locality_of("Saffron Express KK Nagar") == "kk nagar"
    assert locality_of("Saffron Hyper Aundh") == "aundh"
    with pytest.raises(ValueError):
        locality_of("Saffron Market")


@pytest.mark.parametrize(
    "store_id,text,flag,expected",
    [
        ("", "Freezer broken at KOTHRUD branch", "ST-AAA01", True),  # mixed case
        ("", "freezer broken at kothrudnagar", "ST-AAA01", True),  # embedded in a longer word: substring counts
        ("", "went to kk nagar store", "st-bbb02", True),  # flag id case-insensitive
        ("", "went to kknagar store", "ST-BBB02", False),  # substring needs the space
        ("ST-CCC03", "rude staff at Kothrud", "ST-AAA01", False),  # store_id set: never by locality
        ("st-ccc03", "rude staff at Kothrud", "ST-CCC03", True),  # store_id compared upper-cased
        ("", "no place named", "ST-AAA01", False),
        ("", "kothrud", "ST-ZZZ99", False),  # unknown flagged store
    ],
)
def test_official_belongs_edge_cases(store_id, text, flag, expected):
    assert official_belongs(store_id, text, flag, LOC) is expected


def test_product_attribution_methods():
    fb = pd.DataFrame(
        {
            "store_id": ["ST-CCC03", "", "", "", "", ""],
            "text": [
                "rude staff",
                "Freezer broken at Kothrud!",
                "freezer broken at kothrudnagar",
                "from Kothrud to Aundh, both bad",
                "nothing about places",
                "at KK Nagar the queue was long",
            ],
        }
    )
    got = product_attribution(fb, STORES)
    assert got["attribution_method"].tolist() == [
        METHOD_STORE_ID,
        METHOD_LOCALITY_WORD,
        METHOD_LOCALITY_SUBSTRING,
        METHOD_AMBIGUOUS,
        METHOD_UNRESOLVED,
        METHOD_LOCALITY_WORD,
    ]
    assert got["attributed_store_id"].tolist() == ["ST-CCC03", "ST-AAA01", "", "", "", "ST-BBB02"]
    # The officially-matching candidates are kept for review but never assigned when ambiguous.
    assert got.loc[3, "candidate_store_ids"] == "ST-AAA01;ST-CCC03"
    off = official_candidate_stores(fb, STORES)
    assert sorted(off[3]) == ["ST-AAA01", "ST-CCC03"]  # both true officially
    assert off[2] == ["ST-AAA01"]  # substring-only still counts officially


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("fb-a1;FB-B2", ["FB-A1", "FB-B2"]),
        ("FB-A1, fb-b2 ,FB-A1;;", ["FB-A1", "FB-B2"]),
        (" ; , ", []),
    ],
)
def test_evidence_id_parsing_matches_evaluator(raw, expected, evaluator):
    assert normalise_evidence_ids(raw) == expected
    # Same expression as evaluate.py's flag check, evaluated on the evaluator's own semantics.
    ref = list(dict.fromkeys(x.strip().upper() for x in str(raw).replace(",", ";").split(";") if x.strip()))
    assert normalise_evidence_ids(raw) == ref
