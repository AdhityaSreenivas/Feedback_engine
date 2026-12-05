"""Independent deterministic safety policy guardrail (Stage 2).

Executes in parallel with ML classification and triggers immediate
HIGH_SAFETY_REVIEW (UNVERIFIED) at volume=1 for:
  - physical_safety
  - allergens
  - hygiene
  - staff_misconduct
"""

from __future__ import annotations

import re
from typing import Any
from rapidfuzz import fuzz, process

from feedback_engine.contracts import (
    Disposition,
    NormalizedRecord,
    PolicyAlert,
    SeverityLevel,
    VerificationStatus,
)


def _split_clauses(text: str, contrastive_markers: list[str]) -> list[str]:
    escaped = "|".join(re.escape(m) for m in contrastive_markers)
    splitter = re.compile(rf"(?:[.;!?]+|\s+\b(?:{escaped})\b\s+|,\s+)", re.IGNORECASE)
    clauses = [c.strip() for c in splitter.split(text) if c and c.strip()]
    return clauses or [text]


def _has_cue(clause_lower: str, cues: list[str]) -> bool:
    for cue in cues:
        if re.search(rf"\b{re.escape(cue.lower())}\b", clause_lower):
            return True
    return False


def _match_clause_hazards(
    clause_raw: str,
    clause_norm: str,
    categories: dict[str, dict[str, list[str]]],
    fuzzy_cfg: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Return (matched_categories, matched_spans) found in a single clause."""
    matched_cats: list[str] = []
    matched_spans: list[str] = []

    fuzzy_enabled = bool(fuzzy_cfg.get("enabled", True))
    min_tok_len = int(fuzzy_cfg.get("min_token_length", 5))
    fuzzy_thresh = int(fuzzy_cfg.get("similarity_threshold", 88))

    norm_tokens = re.findall(r"[a-z0-9]+", clause_norm.lower())

    for cat_name, cat_rules in categories.items():
        cat_hit = False
        exact_phrases = cat_rules.get("exact_phrases", [])
        stem_tokens = cat_rules.get("stem_tokens", [])

        for phrase in exact_phrases:
            pat = re.compile(rf"\b{re.escape(phrase.lower())}\b", re.IGNORECASE)
            m_raw = pat.search(clause_raw)
            m_norm = pat.search(clause_norm)
            if m_raw:
                cat_hit = True
                matched_spans.append(m_raw.group(0))
            elif m_norm:
                cat_hit = True
                matched_spans.append(m_norm.group(0))

        for stem in stem_tokens:
            pat = re.compile(rf"\b{re.escape(stem.lower())}[a-z]*\b", re.IGNORECASE)
            m_raw = pat.search(clause_raw)
            m_norm = pat.search(clause_norm)
            if m_raw:
                cat_hit = True
                matched_spans.append(m_raw.group(0))
            elif m_norm:
                cat_hit = True
                matched_spans.append(m_norm.group(0))

        if fuzzy_enabled and stem_tokens:
            eligible_stems = [s.lower() for s in stem_tokens if len(s) >= min_tok_len]
            stem_set = set(eligible_stems)
            if eligible_stems:
                for tok in norm_tokens:
                    if len(tok) < min_tok_len or tok in stem_set:
                        continue
                    best = process.extractOne(
                        tok,
                        eligible_stems,
                        scorer=fuzz.ratio,
                        score_cutoff=fuzzy_thresh,
                    )
                    if best is not None and best[0] != tok:
                        cat_hit = True
                        matched_spans.append(f"{tok}~{best[0]}")

        if cat_hit:
            matched_cats.append(cat_name)

    # Deduplicate while preserving order
    matched_cats = list(dict.fromkeys(matched_cats))
    matched_spans = list(dict.fromkeys(matched_spans))
    return matched_cats, matched_spans


def evaluate_policy_guardrail(
    record: NormalizedRecord,
    safety_config: dict[str, Any],
) -> PolicyAlert:
    """Evaluate a single normalized record against deterministic safety policies."""
    clause_cfg = safety_config.get("clause_splitting", {})
    contrastive = clause_cfg.get("contrastive_markers", ["but", "yet", "however"])
    neg_cues = clause_cfg.get("negation_cues", ["no", "not", "zero", "nahi"])
    quote_cues = clause_cfg.get("quoted_or_denial_cues", ["staff said", "shop claimed"])
    hypo_cues = clause_cfg.get("hypothetical_cues", ["what if", "could have"])
    categories = safety_config.get("categories", {})
    fuzzy_cfg = safety_config.get("fuzzy_matching", {})

    raw_clauses = _split_clauses(record.raw_text, contrastive)
    norm_clauses = _split_clauses(record.norm_text, contrastive)

    # Align by clause index when lengths match; otherwise scan norm_clauses against raw_text fallback
    pairs = (
        list(zip(raw_clauses, norm_clauses))
        if len(raw_clauses) == len(norm_clauses)
        else [(c, c) for c in norm_clauses]
    )

    active_cats: list[str] = []
    active_spans: list[str] = []
    any_neg_suppressed = False
    any_quoted = False
    any_hypothetical = False

    for c_raw, c_norm in pairs:
        c_lower = c_norm.lower()
        cats, spans = _match_clause_hazards(c_raw, c_norm, categories, fuzzy_cfg)
        if not cats:
            continue

        is_quoted = _has_cue(c_lower, quote_cues)
        is_hypo = _has_cue(c_lower, hypo_cues)
        has_neg = _has_cue(c_lower, neg_cues)

        if is_quoted:
            any_quoted = True
        if is_hypo:
            any_hypothetical = True

        # Only suppress if negated inside this local clause AND NOT a quoted/staff denial
        if has_neg and not is_quoted:
            any_neg_suppressed = True
            continue

        active_cats.extend(cats)
        active_spans.extend(spans)

    active_cats = list(dict.fromkeys(active_cats))
    active_spans = list(dict.fromkeys(active_spans))

    if active_cats:
        return PolicyAlert(
            record_id=record.record_id,
            policy_flag=True,
            matched_categories=active_cats,
            matched_spans=active_spans,
            negation_suppressed=any_neg_suppressed,
            is_quoted_or_denial=any_quoted,
            is_hypothetical=any_hypothetical,
            final_severity=SeverityLevel.HIGH,
            disposition=Disposition.HIGH_SAFETY_REVIEW,
            verification_status=VerificationStatus.UNVERIFIED,
            requires_human_review=True,
        )

    return PolicyAlert(
        record_id=record.record_id,
        policy_flag=False,
        matched_categories=[],
        matched_spans=[],
        negation_suppressed=any_neg_suppressed,
        is_quoted_or_denial=any_quoted,
        is_hypothetical=any_hypothetical,
        final_severity=None,
        disposition=None,
        verification_status=VerificationStatus.UNVERIFIED,
        requires_human_review=False,
    )


def evaluate_policy_batch(
    records: list[NormalizedRecord],
    safety_config: dict[str, Any],
) -> list[PolicyAlert]:
    """Run Stage 2 deterministic guardrail over a batch of NormalizedRecords."""
    return [evaluate_policy_guardrail(r, safety_config) for r in records]
