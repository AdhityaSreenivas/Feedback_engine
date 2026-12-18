"""RT-05 requirement coverage: each requirement with its feature, code, dashboard location, test evidence and status.

The same table is rendered on the Requirement Coverage page and documented in
``docs/r5/REQUIREMENT_TRACEABILITY.md``; a test checks that every module and test file named here exists.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

VERIFIED = "Implemented and verified"
LIMITED = "Implemented with known limitations"
PENDING = "Pending external verification"


@dataclass(frozen=True)
class Requirement:
    """One RT-05 requirement and the evidence that it is delivered."""

    key: str
    requirement: str
    feature: str
    modules: tuple[str, ...]
    dashboard: str
    tests: tuple[str, ...]
    evidence: str
    status: str
    limitation: str = ""


REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        "classifier",
        "Classify every record: issue type, severity, actionable",
        "TF-IDF ensemble with severity floors and actionable rules; submission/R5_predictions.csv",
        ("src/feedback_engine/r5/heads.py", "src/feedback_engine/r5/features.py", "scripts/r5/phase2_classifier.py"),
        "Model & Evaluation Lab; Classify a record (demo step 3)",
        ("tests/r5/test_classifier_heads.py", "tests/r5/test_submission_predictions.py"),
        "Locked fold composite 0.9422 vs organiser baseline 0.5807 (audit/classifier.json)",
        LIMITED,
        "Exact critical recall is low (3 of 8 on the locked fold).",
    ),
    Requirement(
        "detector",
        "Weekly emerging store-issue detector (command, flags file)",
        "Causal walk-forward Gamma-Poisson detector; FULL_CODE/detect.py; 66 flags",
        ("detect.py", "src/feedback_engine/r5/detector/core.py", "scripts/r5/make_flags.py"),
        "Emerging Issues; As-of Replay",
        ("tests/r5/test_detector_core.py", "tests/r5/test_detector_cli.py"),
        "Fresh-seed bench 0.5046 vs naive 0.333; EX-1 flagged 1 week early (audit/min_score_confirm.json)",
        LIMITED,
        "Short bursts and multi-store spreads are the weakest incident kinds.",
    ),
    Requirement(
        "routing",
        "Routing to an owner with a stated escalation rule",
        "Owners and floors from the taxonomy; P1 safety / P2 emerging / P3 weekly rule",
        ("src/feedback_engine/r5/product/view_model.py", "src/feedback_engine/r5/taxonomy.py"),
        "Safety Review Queue; Team Action Queues",
        ("tests/r5/test_product.py", "tests/r5/test_taxonomy.py"),
        "P1 precision 96.4%, recall of true critical 8 of 8 (locked fold)",
        LIMITED,
        "P1 catches 58% of true high/critical records; lower-floor types go to owner queues by design.",
    ),
    Requirement(
        "briefs",
        "One-page brief per region",
        "ReportLab PDF from the weekly view-model; five regions",
        ("src/feedback_engine/r5/product/pdf.py", "scripts/r5/make_briefs.py"),
        "Regional Brief (Download one-page PDF)",
        ("tests/r5/test_product.py",),
        "Each PDF is checked to be one page and to match the view-model",
        VERIFIED,
    ),
    Requirement(
        "evaluator",
        "Score with the organiser evaluate.py",
        "Untouched evaluate.py in reference/r5_pack; scored public run and zip rehearsal",
        ("reference/r5_pack/evaluate.py", "scripts/r5/rehearse_zip.py"),
        "Model & Evaluation Lab (official evaluator section)",
        ("tests/r5/test_submission_validators.py", "tests/r5/test_submission_predictions.py"),
        "Public primary 0.800 (in-sample classification; not an estimate)",
        VERIFIED,
    ),
    Requirement(
        "precision",
        "Precision statement",
        "Locked-fold actionable precision on every brief, the dashboard and the README",
        ("src/feedback_engine/r5/product/view_model.py",),
        "Regional Brief footer; Model Credibility",
        ("tests/r5/test_product.py",),
        "97.45% of 274 records marked actionable were truly actionable (locked fold)",
        VERIFIED,
    ),
    Requirement(
        "incident_linking",
        "Stretch: show one incident only once",
        "Cross-channel incident cards that link records; nothing is deleted",
        ("src/feedback_engine/r5/product/association.py",),
        "Incident Explorer",
        ("tests/r5/test_product.py",),
        "88.4% recall on injected copies; probable links judged same incident in 23 of 28 (AI-judged sample)",
        LIMITED,
        "Linking, not deduplication. The pair sample was judged by an AI assistant, not a person.",
    ),
    Requirement(
        "dashboard",
        "Dashboard for head-office teams",
        "Streamlit application with operations, model and lab pages",
        ("r5_app.py", "src/feedback_engine/r5/product/app.py"),
        "Every page",
        ("tests/r5/test_app_pages.py",),
        "Every page renders without an exception (Streamlit AppTest)",
        VERIFIED,
    ),
    Requirement(
        "causality",
        "Causality: a week uses only data up to its Sunday",
        "Rows after the as-of Sunday are dropped before anything else",
        ("src/feedback_engine/r5/weeks.py", "src/feedback_engine/r5/detector/core.py"),
        "As-of Replay",
        ("tests/r5/test_detector_core.py", "tests/r5/test_product.py"),
        "Truncated file gives identical flags; future rows change nothing",
        VERIFIED,
    ),
    Requirement(
        "offline",
        "Runs offline",
        "No downloads; models trained at run time",
        ("detect.py",),
        "As-of Replay",
        ("tests/r5/test_detector_cli.py",),
        "Detector runs with the network blocked; zip rehearsed offline",
        VERIFIED,
    ),
    Requirement(
        "disguised_copy",
        "Works on a disguised copy of the data",
        "No literal ids, dates or week numbers in runtime code",
        ("src/feedback_engine/r5/io.py",),
        "Requirement Coverage",
        ("tests/r5/test_detector_cli.py", "tests/r5/test_no_literals.py"),
        "Remapped ids, shifted dates and shuffled rows give the same flags",
        VERIFIED,
    ),
    Requirement(
        "evaluator_parity",
        "Evidence rule identical to the evaluator",
        "Store attribution and evidence checks re-implemented once and tested against evaluate.py",
        ("src/feedback_engine/r5/attribution.py", "src/feedback_engine/r5/submission.py"),
        "Emerging Issues (evidence records)",
        ("tests/r5/test_attribution_parity.py", "tests/r5/test_submission_validators.py"),
        "0 mismatches in 150,170 (record, store) pairs",
        VERIFIED,
    ),
    Requirement(
        "hidden_score",
        "Hidden-split score",
        "Scored by the organisers after submission",
        ("submission/detector_cmd.txt",),
        "Model Credibility (Unknown)",
        (),
        "Not measurable before the organisers score it; the archive is not uploaded",
        PENDING,
        "Submission (upload) is the team's step. Participant Coding Guidelines Rule 12 has not been checked.",
    ),
)


def coverage_table() -> pd.DataFrame:
    """The requirement table as shown on the dashboard."""
    rows = []
    for r in REQUIREMENTS:
        d = asdict(r)
        d["modules"] = "\n".join(r.modules)
        d["tests"] = "\n".join(r.tests) or "-"
        rows.append(d)
    return pd.DataFrame(rows)
