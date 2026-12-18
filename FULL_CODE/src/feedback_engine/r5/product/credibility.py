"""Model credibility in six dimensions, built only from committed experiment files and the review database.

There is deliberately no single credibility percentage: each dimension says what was measured, how (measured,
estimated or unknown) and what is still not known.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

EXP = Path(__file__).resolve().parents[4] / "experiments" / "r5"
MEASURED, ESTIMATED, UNKNOWN = "Measured", "Estimated", "Unknown"


@dataclass
class Evidence:
    """One number with its basis."""

    label: str
    value: str
    basis: str  # Measured / Estimated / Unknown
    source: str


@dataclass
class Dimension:
    """One credibility dimension."""

    key: str
    title: str
    question: str
    status: str
    evidence: list[Evidence] = field(default_factory=list)
    not_known: list[str] = field(default_factory=list)


def _j(rel: str) -> dict:
    p = EXP / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:.{digits}f}%"


def _ratio(d: dict) -> str:
    return f"{_pct(d.get('value'))} ({d.get('num')} of {d.get('den')})" if d else "n/a"


def build_dimensions(review_summary: dict | None = None, link_summary: list[dict] | None = None) -> list[Dimension]:
    """The six dimensions with values read from ``experiments/r5`` and, for human verification, the review DB."""
    audit = _j("phase0/data_audit.json")
    cls = _j("audit/classifier.json").get("folds", {})
    locked = cls.get("locked", {})
    ev = _j("audit/evidence.json")
    bench = _j("audit/min_score_confirm.json").get("summary", {}).get("min_score_4", {})
    held = _j("phase3/heldout_v2.json").get("summary", {}).get("evidence_0.5", {})
    pub = _j("phase3/score_public.json")
    stream = _j("audit/stream.json")
    assoc = _j("phase4/association_manual_sample.json").get("by_state", {})
    abench = _j("phase4/association_bench.json")
    diag = _j("judge_demo/detector.json")  # optional: written by scripts/r5/exp_judge_demo.py detector
    checks = audit.get("acceptance_checks", {})
    sel, base = locked.get("selected", {}), locked.get("baseline", {})
    p1 = locked.get("p1", {})
    ex1 = next((i for i in pub.get("incidents", []) if i.get("incident_id") == "EX-1"), {})

    dims = [
        Dimension(
            "data",
            "Data",
            "Is the input data what we think it is?",
            MEASURED,
            [
                Evidence(
                    "Acceptance checks passed",
                    f"{sum(bool(v) for v in checks.values())} of {len(checks)}",
                    MEASURED,
                    "phase0/data_audit.json",
                ),
                Evidence(
                    "Feedback rows",
                    f"{audit.get('feedback', {}).get('rows', 'n/a'):,}",
                    MEASURED,
                    "phase0/data_audit.json",
                ),
                Evidence(
                    "Public labels",
                    f"{audit.get('labels', {}).get('rows', 'n/a'):,} (weeks 1-13)",
                    MEASURED,
                    "phase0/data_audit.json",
                ),
            ],
            ["The data is organiser-generated synthetic data; real store feedback may differ in mix and noise."],
        ),
        Dimension(
            "evaluation",
            "Classification",
            "How accurate is the classifier on weeks it never saw?",
            ESTIMATED,
            [
                Evidence(
                    "Locked fold composite (run once)",
                    f"{sel.get('classification_score', 0):.4f} vs organiser baseline "
                    f"{base.get('classification_score', 0):.4f}",
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence(
                    "Dev folds composite",
                    ", ".join(
                        f"{k.replace('_', ' ')} {v.get('selected', {}).get('classification_score', 0):.4f}"
                        for k, v in cls.items()
                        if k != "locked"
                    ),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence(
                    "Actionable precision (precision statement)",
                    _pct(sel.get("precision_statement", {}).get("escalated_truly_actionable"), 2),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence("Hidden-split score", "Unknown until the organisers score it", UNKNOWN, "-"),
            ],
            ["Hidden-split classification score.", "In-sample 1.0 on the public labels is memorisation, not accuracy."],
        ),
        Dimension(
            "safety",
            "Safety routing",
            "Do high-risk records reach the P1 safety queue?",
            ESTIMATED,
            [
                Evidence(
                    "P1 precision (truly high/critical)",
                    _ratio(p1.get("queue_precision_vs_true_high_or_critical", {})),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence(
                    "P1 recall of true critical",
                    _ratio(p1.get("queue_recall_of_true_critical", {})),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence(
                    "P1 recall of true high or critical",
                    _ratio(p1.get("queue_recall_of_true_high_or_critical", {})),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
                Evidence(
                    "Exact critical recall",
                    _ratio(p1.get("exact_critical_recall", {})),
                    ESTIMATED,
                    "audit/classifier.json",
                ),
            ],
            [
                "Only 8 critical records in the locked weeks: the critical figures have wide uncertainty.",
                "High-severity records in lower-floor types go to owner queues, not P1 (a product-rule choice).",
            ],
        ),
        Dimension(
            "emerging",
            "Emerging-issue detection",
            "Does the detector flag a store problem before the naive rule?",
            ESTIMATED,
            [
                Evidence(
                    "Mean incident score, fresh seeds 3001-3036",
                    f"{bench.get('mean_incident_score', 0):.4f} (naive = 0.333), "
                    f"lead {bench.get('mean_lead_weeks', 0):+.2f} wk, "
                    f"{bench.get('detected')}/{bench.get('n')} detected",
                    ESTIMATED,
                    "audit/min_score_confirm.json",
                ),
                *(
                    [
                        Evidence(
                            "Diagnostic re-run, new seeds 4001-4036 (not used for any choice)",
                            f"{diag.get('mean_incident_score', 0):.4f}, lead {diag.get('mean_lead_weeks', 0):+.2f} wk, "
                            f"{diag.get('detected')}/{diag.get('n')} detected",
                            ESTIMATED,
                            "judge_demo/detector.json",
                        )
                    ]
                    if diag
                    else []
                ),
                Evidence(
                    "Mean incident score, held-out seeds 2001-2036",
                    f"{held.get('mean_incident_score', 0):.4f}, lead {held.get('mean_lead_weeks', 0):+.2f} wk",
                    ESTIMATED,
                    "phase3/heldout_v2.json",
                ),
                Evidence(
                    "Public incident EX-1",
                    f"lead {ex1.get('lead_weeks', 'n/a')} week(s) over the naive detector" if ex1 else "n/a",
                    MEASURED,
                    "phase3/score_public.json",
                ),
                Evidence(
                    "Flags in the submission",
                    f"{stream.get('n_flags', 'n/a')} over {stream.get('weeks', 'n/a')} weeks",
                    MEASURED,
                    "audit/stream.json",
                ),
            ],
            [
                "Benchmarks use injected synthetic incidents; the hidden incidents may be shaped differently.",
                "The score varies between seed sets (see the 4001-4036 diagnostic): treat any single benchmark "
                "figure as an estimate with a wide range.",
                "True precision of P2 flags.",
            ],
        ),
        Dimension(
            "evidence",
            "Flag evidence",
            "Will the records cited for each flag pass the organiser's check?",
            ESTIMATED,
            [
                Evidence(
                    "Expected valid flags (out-of-time)",
                    _pct((ev.get("expected_valid_fraction") or {}).get("test"), 1),
                    ESTIMATED,
                    "audit/evidence.json",
                ),
                Evidence("Lowest single flag", _pct(ev.get("min_p_valid"), 1), ESTIMATED, "audit/evidence.json"),
                Evidence(
                    "Public flags valid under evaluate.py",
                    f"{pub.get('n_flags_valid')} of {pub.get('n_flags')}",
                    MEASURED,
                    "phase3/score_public.json",
                ),
            ],
            ["The folds test 1-2 weeks ahead; hidden weeks are up to 13 weeks past the last label."],
        ),
    ]
    rs = review_summary or {}
    probable = assoc.get("PROBABLE_CROSS_CHANNEL_COPY", {})
    hv = [
        Evidence(
            "Association: probable links judged same incident",
            f"{probable.get('yes')} of {probable.get('n')}",
            ESTIMATED,
            "phase4/association_manual_sample.json (AI-judged, not human)",
        ),
        Evidence(
            "Association recall on injected copies",
            _pct(abench.get("recall_probable_or_exact"), 1),
            ESTIMATED,
            "phase4/association_bench.json",
        ),
        Evidence(
            "Records reviewed by a person in this dashboard",
            str(rs.get("reviewed", 0)),
            MEASURED if rs.get("reviewed") else UNKNOWN,
            "review database (.r5_workspace/review.sqlite)",
        ),
    ]
    for row in link_summary or []:
        if row.get("precision") is not None:
            hv.append(
                Evidence(
                    f"Human-reviewed {row['model_label']} links: same incident",
                    f"{_pct(row['precision'])} of {row['same'] + row['different']} decided",
                    MEASURED,
                    "review database",
                )
            )
    dims.append(
        Dimension(
            "human",
            "Human verification",
            "Has a person checked the model's outputs?",
            MEASURED if rs.get("reviewed") else UNKNOWN,
            hv,
            ["The association sample was judged by an AI assistant; a human review of the blind sheet is still open."],
        )
    )
    return dims
