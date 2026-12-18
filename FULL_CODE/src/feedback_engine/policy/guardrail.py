"""Independent deterministic safety policy guardrail (Stage 2, v2).

Executes in parallel with ML classification and triggers immediate
HIGH_SAFETY_REVIEW (UNVERIFIED) at volume=1 for:
  - physical_safety
  - allergens
  - hygiene
  - staff_misconduct

v2 improvements over v1 (zero ML/LLM dependencies):
  - Pre-compiled & cached rule matcher per safety_config digest
  - Unicode/Indic matra-safe boundaries (`Mn`/`Mc` marks preserved for HI/MR/TA)
  - Span-local scoped directional negation (`pre_negation_cues` vs SOV
    `post_negation_cues`) bounded by punctuation & conjunction barriers, plus
    remediation-verb immunity (`not repaired` ≠ safe)
  - Contextual span exclusions (`sticker shock`, `wire transfer`, `rodent trap`,
    `expired coupon`, `sparklers`) without deleting genuine safety tokens
  - Nuanced separation of benign informational inquiries, benign denials/clearances,
    store/staff denials of underlying allegations, and contradicted claims
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from rapidfuzz import fuzz, process

from feedback_engine.contracts import (
    Disposition,
    NormalizedRecord,
    PolicyAlert,
    SeverityLevel,
    VerificationStatus,
)

_SUBCLAUSE_BARRIERS = frozenset(
    {
        "and",
        "or",
        "but",
        "yet",
        "however",
        "though",
        "although",
        "lekin",
        "par",
        "magar",
        "when",
        "while",
        "if",
        "because",
        "since",
        "with",
        "plus",
        "found",
        "saw",
        "caused",
        "contained",
        "has",
        "have",
        "had",
        "iruku",
        "irukku",
        "mile",
        "aahe",
        "ahe",
        "hai",
    }
)
_WORD_SPAN_RE = re.compile(r"[0-9A-Za-z_\u0900-\u0DFF]+")
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9]+")
_INDIC_OR_NON_ASCII_RE = re.compile(r"[^\x00-\x7F]")
_MISSING = object()


def _compile_union_prefilter(patterns: tuple[re.Pattern[str], ...]) -> re.Pattern[str] | None:
    """Compile a single safe alternation prefilter when all patterns share flags cleanly."""
    if not patterns:
        return None
    flags = patterns[0].flags
    if any(p.flags != flags for p in patterns):
        return None
    for p in patterns:
        if re.search(r"\\[1-9]|\(\?P=|\(\?[aiLmsux]+\)", p.pattern):
            return None
    try:
        return re.compile("|".join(f"(?:{p.pattern})" for p in patterns), flags)
    except re.error:
        return None


def _split_and_compile_prefilters(
    patterns: tuple[re.Pattern[str], ...],
) -> tuple[re.Pattern[str] | None, re.Pattern[str] | None]:
    """Build (ascii_icase_union, non_ascii_union) prefilters from compiled term patterns."""
    ascii_pats = tuple(p for p in patterns if p.flags & re.IGNORECASE)
    non_ascii_pats = tuple(p for p in patterns if not (p.flags & re.IGNORECASE))
    return _compile_union_prefilter(ascii_pats), _compile_union_prefilter(non_ascii_pats)


def _compile_term_pattern(term: str, *, is_stem: bool) -> re.Pattern[str]:
    low = term.lower()
    if _INDIC_OR_NON_ASCII_RE.search(low):
        # \b in Python stdlib `re` fails after Unicode Mn/Mc combining marks/matras in Devanagari & Tamil.
        suffix = r"[\u0900-\u0DFF]*" if is_stem else ""
        return re.compile(rf"(?<![0-9A-Za-z_\u0900-\u0DFF]){re.escape(low)}{suffix}(?![0-9A-Za-z_\u0900-\u0DFF])")
    suffix = r"[a-z]*" if is_stem else ""
    return re.compile(rf"\b{re.escape(low)}{suffix}\b", re.IGNORECASE)


@dataclass
class _CompiledCategory:
    name: str
    exact_patterns: tuple[re.Pattern[str], ...]
    stem_patterns: tuple[re.Pattern[str], ...]
    exact_ascii_union: re.Pattern[str] | None
    exact_non_ascii_union: re.Pattern[str] | None
    stem_ascii_union: re.Pattern[str] | None
    stem_non_ascii_union: re.Pattern[str] | None
    eligible_fuzzy_stems: tuple[str, ...]
    fuzzy_stem_set: frozenset[str]
    benign_exclusion_patterns: tuple[re.Pattern[str], ...]
    fuzzy_cache: dict[str, Any]


@dataclass(frozen=True)
class _CompiledPolicyRules:
    clause_splitter: re.Pattern[str]
    pre_neg_cues: tuple[str, ...]
    post_neg_cues: tuple[str, ...]
    pre_neg_set: frozenset[str]
    post_neg_set: frozenset[str]
    pre_neg_patterns: tuple[re.Pattern[str], ...]
    post_neg_patterns: tuple[re.Pattern[str], ...]
    remediation_verbs: frozenset[str]
    quote_cue_patterns: tuple[re.Pattern[str], ...]
    quote_frame_patterns: tuple[re.Pattern[str], ...]
    clearance_patterns: tuple[re.Pattern[str], ...]
    hypo_cue_patterns: tuple[re.Pattern[str], ...]
    benign_inquiry_patterns: tuple[re.Pattern[str], ...]
    question_defect_patterns: tuple[re.Pattern[str], ...]
    quote_union_ascii: re.Pattern[str] | None
    quote_union_non_ascii: re.Pattern[str] | None
    clearance_union_ascii: re.Pattern[str] | None
    clearance_union_non_ascii: re.Pattern[str] | None
    hypo_union_ascii: re.Pattern[str] | None
    hypo_union_non_ascii: re.Pattern[str] | None
    inquiry_union: re.Pattern[str] | None
    q_defect_union_ascii: re.Pattern[str] | None
    q_defect_union_non_ascii: re.Pattern[str] | None
    fuzzy_enabled: bool
    min_tok_len: int
    fuzzy_thresh: int
    fuzzy_excluded_tokens: frozenset[str]
    categories: tuple[_CompiledCategory, ...]


_RULES_CACHE: dict[str, _CompiledPolicyRules] = {}


def _compile_policy_rules(safety_config: dict[str, Any]) -> _CompiledPolicyRules:
    cache_key = json.dumps(safety_config, sort_keys=True, ensure_ascii=False)
    cached = _RULES_CACHE.get(cache_key)
    if cached is not None:
        return cached

    clause_cfg = safety_config.get("clause_splitting", {})
    contrastive = list(clause_cfg.get("contrastive_markers", ["but", "yet", "however"]))
    escaped_cm = "|".join(re.escape(m) for m in contrastive)
    splitter = re.compile(rf"(?:[.;!?]+|\s+\b(?:{escaped_cm})\b\s+|,\s+)", re.IGNORECASE)

    # Support explicit split directional cues while preserving backwards compatibility with custom configs
    legacy_neg = list(clause_cfg.get("negation_cues", ["no", "not", "never", "without", "zero", "none"]))
    default_post = {"nahi", "nahin", "nai", "illa", "illai", "ilae", "nahiye", "free", "नहीं", "नाही", "இல்லை"}
    if "pre_negation_cues" in clause_cfg:
        pre_cues = [str(c).lower() for c in clause_cfg["pre_negation_cues"]]
    else:
        pre_cues = [str(c).lower() for c in legacy_neg if str(c).lower() not in default_post]
    if "post_negation_cues" in clause_cfg:
        post_cues = [str(c).lower() for c in clause_cfg["post_negation_cues"]]
    else:
        post_cues = [str(c).lower() for c in legacy_neg if str(c).lower() in default_post] + ["free"]

    quote_cues = [str(c) for c in clause_cfg.get("quoted_or_denial_cues", ["staff said", "shop claimed"])]
    quote_frames = [str(p) for p in clause_cfg.get("quoted_or_denial_patterns", [])]
    clearance_cues = [str(c) for c in clause_cfg.get("benign_clearance_cues", [])]
    hypo_cues = [str(c) for c in clause_cfg.get("hypothetical_cues", ["what if", "could have"])]
    inquiry_pats = [str(p) for p in clause_cfg.get("benign_inquiry_patterns", [])]
    q_defect_cues = [str(c) for c in clause_cfg.get("question_defect_cues", [])]
    remed_verbs = frozenset(str(v).lower() for v in clause_cfg.get("remediation_verbs", []))

    fuzzy_cfg = safety_config.get("fuzzy_matching", {})
    fuzzy_enabled = bool(fuzzy_cfg.get("enabled", True))
    min_tok_len = int(fuzzy_cfg.get("min_token_length", 5))
    fuzzy_thresh = int(fuzzy_cfg.get("similarity_threshold", 88))
    fuzzy_excluded = frozenset(str(t).lower() for t in fuzzy_cfg.get("excluded_matched_tokens", []))

    exclusions_cfg = safety_config.get("benign_context_exclusions", {})
    categories_raw = safety_config.get("categories", {})

    compiled_cats: list[_CompiledCategory] = []
    for cat_name, cat_rules in categories_raw.items():
        exact_pats = tuple(_compile_term_pattern(str(p), is_stem=False) for p in cat_rules.get("exact_phrases", []))
        stems_raw = [str(s) for s in cat_rules.get("stem_tokens", [])]
        stem_pats = tuple(_compile_term_pattern(s, is_stem=True) for s in stems_raw)
        eligible_fuzzy = tuple(
            s.lower() for s in stems_raw if len(s) >= min_tok_len and not _INDIC_OR_NON_ASCII_RE.search(s)
        )
        cat_excl = tuple(re.compile(str(p), re.IGNORECASE) for p in exclusions_cfg.get(cat_name, []))
        exact_ascii_u, exact_non_ascii_u = _split_and_compile_prefilters(exact_pats)
        stem_ascii_u, stem_non_ascii_u = _split_and_compile_prefilters(stem_pats)
        compiled_cats.append(
            _CompiledCategory(
                name=cat_name,
                exact_patterns=exact_pats,
                stem_patterns=stem_pats,
                exact_ascii_union=exact_ascii_u,
                exact_non_ascii_union=exact_non_ascii_u,
                stem_ascii_union=stem_ascii_u,
                stem_non_ascii_union=stem_non_ascii_u,
                eligible_fuzzy_stems=eligible_fuzzy,
                fuzzy_stem_set=frozenset(eligible_fuzzy),
                benign_exclusion_patterns=cat_excl,
                fuzzy_cache={},
            )
        )

    quote_cue_pats = tuple(_compile_term_pattern(c, is_stem=False) for c in quote_cues)
    quote_frame_pats = tuple(re.compile(p, re.IGNORECASE) for p in quote_frames)
    clearance_pats = tuple(_compile_term_pattern(c, is_stem=False) for c in clearance_cues)
    hypo_pats = tuple(_compile_term_pattern(c, is_stem=False) for c in hypo_cues)
    inquiry_pat_objs = tuple(re.compile(p, re.IGNORECASE) for p in inquiry_pats)
    q_defect_pats = tuple(_compile_term_pattern(c, is_stem=False) for c in q_defect_cues)

    q_a, q_na = _split_and_compile_prefilters(quote_cue_pats + quote_frame_pats)
    c_a, c_na = _split_and_compile_prefilters(clearance_pats)
    h_a, h_na = _split_and_compile_prefilters(hypo_pats)
    inq_u = _compile_union_prefilter(inquiry_pat_objs)
    qd_a, qd_na = _split_and_compile_prefilters(q_defect_pats)

    compiled = _CompiledPolicyRules(
        clause_splitter=splitter,
        pre_neg_cues=tuple(pre_cues),
        post_neg_cues=tuple(post_cues),
        pre_neg_set=frozenset(pre_cues),
        post_neg_set=frozenset(post_cues),
        pre_neg_patterns=tuple(_compile_term_pattern(c, is_stem=False) for c in pre_cues),
        post_neg_patterns=tuple(_compile_term_pattern(c, is_stem=False) for c in post_cues),
        remediation_verbs=remed_verbs,
        quote_cue_patterns=quote_cue_pats,
        quote_frame_patterns=quote_frame_pats,
        clearance_patterns=clearance_pats,
        hypo_cue_patterns=hypo_pats,
        benign_inquiry_patterns=inquiry_pat_objs,
        question_defect_patterns=q_defect_pats,
        quote_union_ascii=q_a,
        quote_union_non_ascii=q_na,
        clearance_union_ascii=c_a,
        clearance_union_non_ascii=c_na,
        hypo_union_ascii=h_a,
        hypo_union_non_ascii=h_na,
        inquiry_union=inq_u,
        q_defect_union_ascii=qd_a,
        q_defect_union_non_ascii=qd_na,
        fuzzy_enabled=fuzzy_enabled,
        min_tok_len=min_tok_len,
        fuzzy_thresh=fuzzy_thresh,
        fuzzy_excluded_tokens=fuzzy_excluded,
        categories=tuple(compiled_cats),
    )
    if len(_RULES_CACHE) > 64:
        _RULES_CACHE.clear()
    _RULES_CACHE[cache_key] = compiled
    return compiled


def _any_match(text_lower: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(p.search(text_lower) is not None for p in patterns)


def _any_match_prefiltered(
    text_lower: str,
    patterns: tuple[re.Pattern[str], ...],
    union_ascii: re.Pattern[str] | None,
    union_non_ascii: re.Pattern[str] | None,
    has_non_ascii: bool,
) -> bool:
    if not patterns:
        return False
    if union_ascii is not None and union_ascii.search(text_lower) is not None:
        return True
    if has_non_ascii and union_non_ascii is not None and union_non_ascii.search(text_lower) is not None:
        return True
    if union_ascii is None and union_non_ascii is None:
        return _any_match(text_lower, patterns)
    return False


def _overlaps_benign_exclusion(
    clause_text: str,
    start_char: int,
    end_char: int,
    exclusion_pats: tuple[re.Pattern[str], ...],
) -> bool:
    for pat in exclusion_pats:
        for m in pat.finditer(clause_text):
            if start_char < m.end() and end_char > m.start():
                return True
    return False


def _token_bounds_for_char_span(
    tokens: list[tuple[str, int, int]],
    start_char: int,
    end_char: int,
) -> tuple[int, int] | None:
    hit_indices = [idx for idx, (_, ts, te) in enumerate(tokens) if start_char < te and end_char > ts]
    if not hit_indices:
        return None
    return hit_indices[0], hit_indices[-1]


def _is_span_locally_negated(
    clause_text: str,
    tokens: list[tuple[str, int, int]],
    start_char: int,
    end_char: int,
    rules: _CompiledPolicyRules,
) -> bool:
    """Determine if a single matched hazard span is negated inside a tight directional window."""
    bounds = _token_bounds_for_char_span(tokens, start_char, end_char)
    if bounds is None:
        return False
    t_start, t_end = bounds

    # Multi-word exact phrases like "no allergen label" are explicit omission assertions, not safe negations
    span_lower = clause_text[start_char:end_char].lower()
    if any(span_lower.startswith(f"{c} ") for c in rules.pre_neg_cues):
        return False

    # 1. Backward pre-negator scan (<= 4 tokens) bounded by barriers & remediation verbs
    pre_set = rules.pre_neg_set
    left_limit = max(0, t_start - 4)
    # Stop if there is punctuation inside the char gap before the hazard
    for idx in range(t_start - 1, left_limit - 1, -1):
        tok_low, ts, te = tokens[idx]
        gap = clause_text[te : tokens[idx + 1][1]] if idx + 1 < len(tokens) else ""
        if any(p in gap for p in (",", ";", "—", "-")):
            break
        if idx < t_start - 1 and tok_low in _SUBCLAUSE_BARRIERS:
            break
        if tok_low in pre_set:
            if tok_low == "not" and idx + 1 < len(tokens) and tokens[idx + 1][0] in rules.remediation_verbs:
                continue
            return True
    # Multi-word pre-negation cues (e.g. "free of", "no sign of") strictly preceding t_start
    left_char_start = tokens[left_limit][1] if left_limit < len(tokens) else 0
    prefix_text = clause_text[left_char_start:start_char].lower()
    if not any(b in prefix_text.split()[:-1] for b in ("and", "or", "with", "iruku", "found", "saw")):
        for cue, pat in zip(rules.pre_neg_cues, rules.pre_neg_patterns):
            if " " in cue and pat.search(prefix_text):
                return True

    # 2. Forward post-negator scan (1..3 tokens AFTER span) for Hinglish/TA/MR SOV & "-free"
    # Wait: also allow remediation-verb check when "not repaired" follows span (never negates prior hazard!)
    right_limit = min(len(tokens), t_end + 4)
    post_set = rules.post_neg_set
    for idx in range(t_end + 1, right_limit):
        tok_low, ts, _ = tokens[idx]
        prev_te = tokens[idx - 1][2]
        gap = clause_text[prev_te:ts]
        if any(p in gap for p in (",", ";", "—")):
            break
        if tok_low in _SUBCLAUSE_BARRIERS and tok_low not in post_set:
            break
        if tok_low in post_set:
            return True

    return False


def _collect_pattern_hits(
    pats: tuple[re.Pattern[str], ...],
    union_ascii: re.Pattern[str] | None,
    union_non_ascii: re.Pattern[str] | None,
    clause_raw: str,
    clause_norm: str,
    raw_has_non_ascii: bool,
    norm_has_non_ascii: bool,
    norm_differs: bool,
    norm_differs_ascii: bool,
    exclusion_pats: tuple[re.Pattern[str], ...],
    excluded_tokens: frozenset[str] | None,
    candidate_hits: list[tuple[str, str, int, int, str]],
) -> None:
    """Prefiltered exact/stem matcher preserving exact raw-over-norm span priority."""
    if not pats:
        return
    raw_may_hit = (union_ascii is not None and union_ascii.search(clause_raw) is not None) or (
        raw_has_non_ascii and union_non_ascii is not None and union_non_ascii.search(clause_raw) is not None
    )
    if union_ascii is None and union_non_ascii is None:
        raw_may_hit = True

    matched_raw_indices: set[int] = set()
    if raw_may_hit:
        for idx, pat in enumerate(pats):
            for m in pat.finditer(clause_raw):
                matched_raw_indices.add(idx)
                if excluded_tokens is not None and m.group(0).lower() in excluded_tokens:
                    continue
                if not _overlaps_benign_exclusion(clause_raw, m.start(), m.end(), exclusion_pats):
                    candidate_hits.append((m.group(0), clause_raw, m.start(), m.end(), "raw"))

    if not norm_differs:
        return

    norm_may_hit = False
    if (
        (norm_differs_ascii and union_ascii is not None and union_ascii.search(clause_norm) is not None)
        or (norm_has_non_ascii and union_non_ascii is not None and union_non_ascii.search(clause_norm) is not None)
        or (union_ascii is None and union_non_ascii is None)
    ):
        norm_may_hit = True

    if not norm_may_hit:
        return

    for idx, pat in enumerate(pats):
        if idx in matched_raw_indices:
            continue
        for m in pat.finditer(clause_norm):
            if excluded_tokens is not None and m.group(0).lower() in excluded_tokens:
                continue
            if not _overlaps_benign_exclusion(clause_norm, m.start(), m.end(), exclusion_pats):
                candidate_hits.append((m.group(0), clause_norm, m.start(), m.end(), "norm"))


def _match_clause_hazards_v2(
    clause_raw: str,
    clause_norm: str,
    clause_norm_lower: str,
    raw_has_non_ascii: bool,
    norm_has_non_ascii: bool,
    rules: _CompiledPolicyRules,
    *,
    is_quoted: bool,
    is_clearance: bool,
    is_benign_inquiry: bool,
) -> tuple[list[str], list[str], bool]:
    """Match category hits on one clause with span-local context & negation scoping.

    Returns `(active_cats, active_spans, neg_suppressed_here)`.
    """
    active_cats: list[str] = []
    active_spans: list[str] = []
    neg_suppressed_here = False

    if is_benign_inquiry:
        return [], [], False

    norm_differs = clause_norm != clause_raw
    norm_differs_ascii = norm_differs and (clause_norm_lower != clause_raw.lower())

    raw_tokens: list[tuple[str, int, int]] | None = None
    norm_tokens: list[tuple[str, int, int]] | None = None
    fuzzy_tokens: list[tuple[str, int, int]] | None = None
    if rules.fuzzy_enabled:
        fuzzy_tokens = [
            (m_tok.group(0), m_tok.start(), m_tok.end())
            for m_tok in _ASCII_TOKEN_RE.finditer(clause_norm_lower)
            if len(m_tok.group(0)) >= rules.min_tok_len and m_tok.group(0) not in rules.fuzzy_excluded_tokens
        ]

    for cat in rules.categories:
        cat_active = False

        # Candidate spans collected per source layer (raw preferred over norm to preserve exact evidence casing)
        candidate_hits: list[tuple[str, str, int, int, str]] = []

        _collect_pattern_hits(
            cat.exact_patterns,
            cat.exact_ascii_union,
            cat.exact_non_ascii_union,
            clause_raw,
            clause_norm,
            raw_has_non_ascii,
            norm_has_non_ascii,
            norm_differs,
            norm_differs_ascii,
            cat.benign_exclusion_patterns,
            None,
            candidate_hits,
        )
        _collect_pattern_hits(
            cat.stem_patterns,
            cat.stem_ascii_union,
            cat.stem_non_ascii_union,
            clause_raw,
            clause_norm,
            raw_has_non_ascii,
            norm_has_non_ascii,
            norm_differs,
            norm_differs_ascii,
            cat.benign_exclusion_patterns,
            rules.fuzzy_excluded_tokens,
            candidate_hits,
        )

        if fuzzy_tokens and cat.eligible_fuzzy_stems:
            cache = cat.fuzzy_cache
            for tok, ts, te in fuzzy_tokens:
                if tok in cat.fuzzy_stem_set:
                    continue
                best_stem = cache.get(tok, _MISSING)
                if best_stem is _MISSING:
                    best = process.extractOne(
                        tok,
                        cat.eligible_fuzzy_stems,
                        scorer=fuzz.ratio,
                        score_cutoff=rules.fuzzy_thresh,
                    )
                    best_stem = best[0] if (best is not None and best[0] != tok) else None
                    if len(cache) >= 50_000:
                        cache.clear()
                    cache[tok] = best_stem
                if best_stem is not None:
                    if not _overlaps_benign_exclusion(clause_norm, ts, te, cat.benign_exclusion_patterns):
                        candidate_hits.append((f"{tok}~{best_stem}", clause_norm, ts, te, "norm"))

        if candidate_hits:
            for span_label, src_text, s_char, e_char, layer in candidate_hits:
                if layer == "raw":
                    if raw_tokens is None:
                        raw_tokens = [
                            (m.group(0).lower(), m.start(), m.end()) for m in _WORD_SPAN_RE.finditer(clause_raw)
                        ]
                    tok_list = raw_tokens
                else:
                    if not norm_differs:
                        if raw_tokens is None:
                            raw_tokens = [
                                (m.group(0).lower(), m.start(), m.end()) for m in _WORD_SPAN_RE.finditer(clause_raw)
                            ]
                        tok_list = raw_tokens
                    else:
                        if norm_tokens is None:
                            norm_tokens = [
                                (m.group(0).lower(), m.start(), m.end()) for m in _WORD_SPAN_RE.finditer(clause_norm)
                            ]
                        tok_list = norm_tokens
                locally_negated = _is_span_locally_negated(src_text, tok_list, s_char, e_char, rules)
                # Only self-serving store/staff denials without independent clearance bypass local negation
                if locally_negated and (not is_quoted or is_clearance):
                    neg_suppressed_here = True
                    continue
                cat_active = True
                active_spans.append(span_label)

        if cat_active:
            active_cats.append(cat.name)

    return list(dict.fromkeys(active_cats)), list(dict.fromkeys(active_spans)), neg_suppressed_here


def _evaluate_policy_guardrail_compiled(
    record: NormalizedRecord,
    rules: _CompiledPolicyRules,
) -> PolicyAlert:
    """Evaluate a single normalized record using already-compiled policy rules."""
    raw_clauses = [c.strip() for c in rules.clause_splitter.split(record.raw_text) if c and c.strip()] or [
        record.raw_text
    ]
    norm_clauses = [c.strip() for c in rules.clause_splitter.split(record.norm_text) if c and c.strip()] or [
        record.norm_text
    ]

    pairs = (
        list(zip(raw_clauses, norm_clauses))
        if len(raw_clauses) == len(norm_clauses)
        else [(c, c) for c in norm_clauses]
    )

    norm_text_lower = record.norm_text.lower()
    text_has_non_ascii = _INDIC_OR_NON_ASCII_RE.search(record.norm_text) is not None
    record_has_defect_cue = _any_match_prefiltered(
        norm_text_lower,
        rules.question_defect_patterns,
        rules.q_defect_union_ascii,
        rules.q_defect_union_non_ascii,
        text_has_non_ascii,
    )

    active_cats: list[str] = []
    active_spans: list[str] = []
    any_neg_suppressed = False
    any_quoted = False
    any_hypothetical = False

    for c_raw, c_norm in pairs:
        c_lower = c_norm.lower()
        c_norm_non_ascii = text_has_non_ascii and (_INDIC_OR_NON_ASCII_RE.search(c_norm) is not None)
        c_raw_non_ascii = c_norm_non_ascii or (_INDIC_OR_NON_ASCII_RE.search(c_raw) is not None)

        is_clearance = _any_match_prefiltered(
            c_lower,
            rules.clearance_patterns,
            rules.clearance_union_ascii,
            rules.clearance_union_non_ascii,
            c_norm_non_ascii,
        )
        is_quoted = (
            _any_match_prefiltered(
                c_lower,
                rules.quote_cue_patterns + rules.quote_frame_patterns,
                rules.quote_union_ascii,
                rules.quote_union_non_ascii,
                c_norm_non_ascii,
            )
            and not is_clearance
        )
        if not rules.benign_inquiry_patterns or record_has_defect_cue:
            is_benign_inquiry = False
        elif rules.inquiry_union is not None:
            is_benign_inquiry = rules.inquiry_union.search(c_lower) is not None
        else:
            is_benign_inquiry = _any_match(c_lower, rules.benign_inquiry_patterns)

        is_hypo = (
            _any_match_prefiltered(
                c_lower,
                rules.hypo_cue_patterns,
                rules.hypo_union_ascii,
                rules.hypo_union_non_ascii,
                c_norm_non_ascii,
            )
            or is_benign_inquiry
        )

        cats, spans, neg_supp = _match_clause_hazards_v2(
            c_raw,
            c_norm,
            c_lower,
            c_raw_non_ascii,
            c_norm_non_ascii,
            rules,
            is_quoted=is_quoted,
            is_clearance=is_clearance,
            is_benign_inquiry=is_benign_inquiry,
        )
        if neg_supp:
            any_neg_suppressed = True
        if is_hypo and (cats or is_benign_inquiry):
            any_hypothetical = True
        if is_quoted and (cats or neg_supp):
            any_quoted = True

        if cats:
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


def evaluate_policy_guardrail(
    record: NormalizedRecord,
    safety_config: dict[str, Any],
) -> PolicyAlert:
    """Evaluate a single normalized record against deterministic safety policies."""
    return _evaluate_policy_guardrail_compiled(record, _compile_policy_rules(safety_config))


def evaluate_policy_batch(
    records: list[NormalizedRecord],
    safety_config: dict[str, Any],
) -> list[PolicyAlert]:
    """Run Stage 2 deterministic guardrail over a batch of NormalizedRecords."""
    rules = _compile_policy_rules(safety_config)
    return [_evaluate_policy_guardrail_compiled(r, rules) for r in records]
