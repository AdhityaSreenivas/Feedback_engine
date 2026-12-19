"""Product layer: one view-model, deterministic ranking, one-page PDFs that reconcile, P1 rule, PII masking."""

from __future__ import annotations

import re

import pandas as pd
import pytest

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.product.config import ProductConfig
from feedback_engine.r5.product.pdf import pdf_text, render_region_pdf
from feedback_engine.r5.product.pii import mask_pii
from feedback_engine.r5.product.view_model import build_week_view, top_issue_table, trend_of
from feedback_engine.r5.taxonomy import SEVERITY_RANK, Taxonomy
from feedback_engine.r5.weeks import as_of_window

from .conftest import FULL_CODE_ROOT

REPO_ROOT = FULL_CODE_ROOT.parent


@pytest.fixture(scope="module")
def inputs(r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    pred = pd.read_csv(REPO_ROOT / "submission" / "R5_predictions.csv", dtype=str)
    flags = pd.read_csv(REPO_ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    week = b.calendar.loc[b.calendar["labelled_period"] == "test", "week_start"].dt.strftime("%Y-%m-%d").iloc[3]
    return b, pred, flags, week


@pytest.fixture(scope="module")
def view(inputs):
    b, pred, flags, week = inputs
    return build_week_view(b, pred, flags, week, precision_statement="precision text")


def test_trend_rule():
    cfg = ProductConfig()
    assert trend_of(1.3, 1.0, cfg) == "up"
    assert trend_of(0.7, 1.0, cfg) == "down"
    assert trend_of(1.1, 1.0, cfg) == "flat"
    assert trend_of(1.0, 0.0, cfg) == "new"
    assert trend_of(0.0, 0.0, cfg) == "flat"


def test_ranking_is_deterministic_and_documented(view):
    for rv in view.regions.values():
        keys = [(-x.priority, -x.n_p1, -len(x.affected_stores), x.issue_type_id) for x in rv.top_issues]
        assert keys == sorted(keys)
        assert [x.rank for x in rv.top_issues] == list(range(1, len(rv.top_issues) + 1))
        assert len(rv.top_issues) <= ProductConfig().top_n


def test_brief_numbers_reconcile_with_an_independent_recount(inputs, view):
    b, pred, _, week = inputs
    monday, next_monday = as_of_window(week)
    fb = b.feedback[(b.feedback["created_at"] >= monday) & (b.feedback["created_at"] < next_monday)]
    fb = fb.merge(pred, on="feedback_id")
    stores = b.stores.set_index("store_id")
    has_store = fb["store_id"] != ""
    for region, rv in view.regions.items():
        foot = stores.loc[stores["region"] == region, "avg_weekly_footfall"].astype(float).sum()
        for x in rv.top_issues:
            # Records carrying a store id are always attributed; locality-only rows can only add to that.
            direct = fb[
                has_store
                & fb["store_id"].map(stores["region"]).eq(region)
                & (fb["issue_type_id"] == x.issue_type_id)
                & (fb["actionable"] == "1")
            ]
            assert x.count >= len(direct)
            assert x.rate == round(1000 * x.count / foot, 3)
    # Every record the view counts this week is inside the week window.
    assert view.records["created_at"].min() >= monday and view.records["created_at"].max() < next_monday


def test_future_rows_do_not_change_the_week(inputs, view):
    b, pred, flags, week = inputs
    _, next_monday = as_of_window(week)
    later = b.feedback[b.feedback["created_at"] >= next_monday]
    assert len(later) > 0
    cut = type(b)(**{**b.__dict__, "feedback": b.feedback[b.feedback["created_at"] < next_monday]})
    v2 = build_week_view(cut, pred, flags, week, precision_statement="precision text")
    for r in view.regions:
        pd.testing.assert_frame_equal(top_issue_table(view.regions[r]), top_issue_table(v2.regions[r]))
    pd.testing.assert_frame_equal(view.safety_queue, v2.safety_queue)


def test_p1_queue_follows_the_escalation_rule(inputs, view):
    b, *_ = inputs
    tax = Taxonomy.from_frame(b.taxonomy)
    rec = view.records
    sev = rec["severity"].map(SEVERITY_RANK)
    expected = rec[
        (rec["issue_type_id"].isin(tax.high_floor_ids) & (sev >= SEVERITY_RANK["high"]))
        | (sev >= SEVERITY_RANK["critical"])
    ]
    assert set(view.safety_queue["feedback_id"]) == set(expected["feedback_id"])
    assert (view.safety_queue["status"] == "Unverified").all()
    assert view.safety_queue["review_target"].str.contains("not an organiser SLA").all()
    assert not set(view.possible_safety["feedback_id"]) & set(view.safety_queue["feedback_id"])


def test_lexicon_never_changes_predictions(inputs, view):
    _, pred, _, _ = inputs
    p = pred.set_index("feedback_id")
    rec = view.records.set_index("feedback_id")
    assert (rec["issue_type_id"] == p.loc[rec.index, "issue_type_id"]).all()
    assert (rec["severity"] == p.loc[rec.index, "severity"]).all()


def test_each_region_pdf_is_one_page_and_matches_the_view(view, tmp_path):
    for region, rv in view.regions.items():
        path = tmp_path / f"{region}.pdf"
        assert render_region_pdf(view, region, path) == 1
        raw = path.read_bytes().decode("latin-1")
        assert len(re.findall(r"/Type /Page\b", raw)) == 1
        shown = raw.replace("\\(", "(").replace("\\)", ")")
        for row in top_issue_table(rv).astype(str).values.tolist():
            for cell in row:
                for token in pdf_text(cell).split():
                    assert token in shown, (region, cell, token)
        for x in rv.top_issues:
            for q in x.quotes:
                assert q.feedback_id in shown
        assert "precision text" in shown


def test_pii_masking():
    assert mask_pii("call me on +91 98765 43210") == "call me on [number]"
    assert mask_pii("mail a.b@example.com now") == "mail [email] now"
    assert mask_pii("Agent: my name is Priya, how can I help") == "Agent: my name is [name], how can I help"
    assert mask_pii("this is sneha how may I help") == "this is [name] how may I help"
    assert mask_pii("main kal gaya tha") == "main kal gaya tha"


# incident association (plan 6.5)
def test_association_keeps_every_record_and_lineage(view, inputs):
    from feedback_engine.r5.product.association import STATE_ORDER

    a = view.association
    # One state per record of the week; nothing added or dropped.
    assert sorted(a.record_state["feedback_id"]) == sorted(view.records["feedback_id"])
    assert a.record_state["feedback_id"].is_unique
    assert set(a.record_state["association_state"]) <= set(STATE_ORDER)
    # Cards list every linked record exactly once, and only linked records.
    members = [f for ids in a.cards["feedback_ids"] for f in ids.split(";")]
    assert len(members) == len(set(members))
    assert set(members) == set(a.links["feedback_id_a"]) | set(a.links["feedback_id_b"])
    assert set(a.cards["label"]) <= {"probable", "possible"}
    # Flags and predictions are untouched by association.
    _b, _pred, flags, _week = inputs
    wk = flags[flags["as_of_week_start"] == view.week_start]
    assert len(view.flags) == len(wk)
    assert sorted(view.flags["evidence_feedback_ids"]) == sorted(wk["evidence_feedback_ids"])


def test_association_is_causal(inputs, view):
    b, pred, flags, week = inputs
    _, next_monday = as_of_window(week)
    cut = type(b)(**{**b.__dict__, "feedback": b.feedback[b.feedback["created_at"] < next_monday]})
    v2 = build_week_view(cut, pred, flags, week, precision_statement="precision text")
    pd.testing.assert_frame_equal(view.association.links, v2.association.links)
    pd.testing.assert_frame_equal(view.association.record_state, v2.association.record_state)


def test_association_states_on_a_toy_example():
    from feedback_engine.r5.product.association import EXACT, INDEPENDENT, POSSIBLE, PROBABLE, UNRESOLVED, associate

    t0 = pd.Timestamp("2030-01-07 10:00")
    rec = pd.DataFrame(
        {
            "feedback_id": ["A", "B", "C", "D", "E", "F"],
            "created_at": [
                t0,
                t0 + pd.Timedelta(hours=5),
                t0 + pd.Timedelta(days=1),
                t0 + pd.Timedelta(days=2),
                t0,
                t0,
            ],
            "channel": ["in_app", "online_review", "in_app", "in_app", "in_app", "in_app"],
            "text": [
                "freezer broken, all ice cream melted at the store",
                "Freezer broken all ice cream melted at the store!",
                "freezer broken, all ice cream melted at the store",
                "the parking lot lights are off",
                "app crashes at checkout",
                "app crashes at checkout",
            ],
            "attributed_store_id": ["S1", "S1", "S1", "S1", "", ""],
            "issue_type_id": ["T1", "T1", "T1", "T1", "T2", "T2"],
        }
    )
    a = associate(rec, t0.normalize())
    st = dict(zip(a.record_state["feedback_id"], a.record_state["association_state"], strict=False))
    assert st["A"] == EXACT and st["C"] == EXACT  # identical normalised text, same store
    assert st["B"] == PROBABLE  # other channel, hours apart, near-identical
    assert st["D"] == INDEPENDENT
    assert st["E"] == EXACT and st["F"] == EXACT  # unattributed rows link only on exact text
    links = set(map(tuple, a.links[["feedback_id_a", "feedback_id_b", "state"]].values.tolist()))
    assert ("A", "B", PROBABLE) in links
    assert not any(s == POSSIBLE and "D" in (x, y) for x, y, s in links)
    assert UNRESOLVED not in st.values()


def test_brief_states_the_sunday_cutoff_and_every_quote_falls_inside_it(view):
    assert view.week_end == (pd.Timestamp(view.week_start) + pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    assert view.coverage.startswith(f"Data through {view.week_end}")
    dates = [q.date[:10] for rv in view.regions.values() for issue in rv.top_issues for q in issue.quotes]
    assert dates and all(view.week_start <= d <= view.week_end for d in dates)
