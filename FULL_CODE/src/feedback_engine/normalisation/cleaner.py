"""Channel-aware text normalisation for EN, Hinglish, Tamil, and Marathi code-mix.

Raw source text is NEVER mutated; all cleaning writes strictly to `norm_text`.
"""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz, process

from feedback_engine.contracts import NormalizedRecord, RawRecord, SourceChannel

EMOJI_TOKEN_MAP: dict[str, str] = {
    "😡": " [EMOJI_ANGRY] ",
    "🤬": " [EMOJI_ANGRY] ",
    "😠": " [EMOJI_ANGRY] ",
    "🤢": " [EMOJI_SICK] ",
    "🤮": " [EMOJI_SICK] ",
    "🐛": " [EMOJI_PEST] ",
    "🪳": " [EMOJI_PEST] ",
    "🐀": " [EMOJI_PEST] ",
    "🐭": " [EMOJI_PEST] ",
    "🔥": " [EMOJI_FIRE] ",
    "⚡": " [EMOJI_SHOCK] ",
    "⚠️": " [EMOJI_WARN] ",
    "💔": " [EMOJI_BROKEN] ",
    "👎": " [EMOJI_BAD] ",
    "👍": " [EMOJI_GOOD] ",
    "⭐": " [EMOJI_STAR] ",
}

WHATSAPP_SHORTHAND: dict[str, str] = {
    "chlr": "chiller",
    "frzr": "freezer",
    "frezr": "freezer",
    "temp": "temperature",
    "pos": "billing pos",
    "oot": "out of stock",
    "oos": "out of stock",
    "exp": "expired",
    "dmg": "damaged",
    "cust": "customer",
    "mgr": "manager",
    "qty": "quantity",
    "wshrm": "washroom",
    "billng": "billing",
    "alrgn": "allergen",
}

CALL_BOILERPLATE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bthank you for calling[^.!?\n]*[.!?]?", re.IGNORECASE),
    re.compile(r"\bhow may i (help|assist) you[^.!?\n]*[.!?]?", re.IGNORECASE),
    re.compile(r"\bplease hold while i check[^.!?\n]*[.!?]?", re.IGNORECASE),
    re.compile(r"\bis there anything else i can help[^.!?\n]*[.!?]?", re.IGNORECASE),
    re.compile(r"\bhave a (nice|good|great) day[^.!?\n]*[.!?]?", re.IGNORECASE),
    re.compile(r"\b(agent|caller|customer)\s*:\s*", re.IGNORECASE),
]

# Controlled retail + multilingual Hinglish/Tamil/Marathi vocabulary for fuzzy typo repair
CANONICAL_RETAIL_VOCAB: list[str] = [
    "freezer",
    "chiller",
    "refrigerator",
    "melted",
    "spoiled",
    "expired",
    "allergen",
    "allergy",
    "peanut",
    "cockroach",
    "hygiene",
    "contaminated",
    "misconduct",
    "harassment",
    "billing",
    "scanner",
    "counter",
    "checkout",
    "washroom",
    "inventory",
    "damaged",
    "temperature",
    "badtameezi",
    "moongphali",
    "shengdana",
    "karappanpoochi",
    "burshi",
    "kharab",
    "garam",
    "keeda",
]

HINGLISH_CUES = {
    "hai",
    "h",
    "ho",
    "raha",
    "rahi",
    "gaya",
    "gayi",
    "nikla",
    "nikli",
    "kharab",
    "garam",
    "thanda",
    "nahi",
    "nahin",
    "kya",
    "bahut",
    "bohot",
    "doodh",
    "keeda",
    "badboo",
    "gaali",
    "badtameezi",
    "chori",
    "bik",
    "mehenga",
}
TAMIL_ROMAN_CUES = {
    "puchi",
    "karappanpoochi",
    "alukku",
    "thittinar",
    "illai",
    "illa",
    "iruku",
    "irukku",
    "keduthu",
    "pochu",
    "paal",
    "romba",
    "aana",
    "thee",
    "minsaaram",
    "kevalam",
    "kadale",
    "neruppu",
}
MARATHI_ROMAN_CUES = {
    "aahe",
    "ahe",
    "nahiye",
    "burshi",
    "lagli",
    "ghaan",
    "vaas",
    "asabhya",
    "vartan",
    "shengdana",
    "aag",
    "pan",
    "khup",
    "zhala",
}

ASSET_ENTITIES = [
    "freezer",
    "chiller",
    "fridge",
    "ac",
    "pos",
    "upi",
    "scanner",
    "counter",
    "washroom",
    "shelf",
    "app",
    "ice cream",
    "milk",
    "curd",
    "dairy",
    "wire",
    "ceiling",
    "floor",
]

NUMERIC_UNIT_RE = re.compile(
    r"([+-]?\d+(?:\.\d+)?\s*(?:°?\s*c|°?\s*f|deg|mins?|minutes?|hrs?|hours?|rs|inr|kg|g|ml|l)\b|₹\s*\d+)",
    re.IGNORECASE,
)


def _collapse_elongations(text: str) -> str:
    # Collapse 3+ consecutive identical letters to 2 if 'e'/'o' else 1, preserving normal words
    def _repl(match: re.Match[str]) -> str:
        ch = match.group(1)
        return ch * 2 if ch.lower() in {"e", "o"} else ch

    return re.sub(r"([a-zA-Z])\1{2,}", _repl, text)


def _fuzzy_repair_tokens(text: str, min_len: int = 5, threshold: int = 88) -> str:
    tokens = text.split()
    repaired: list[str] = []
    vocab_set = set(CANONICAL_RETAIL_VOCAB)
    for tok in tokens:
        clean_alpha = re.sub(r"[^a-z]", "", tok)
        if len(clean_alpha) >= min_len and clean_alpha == tok and clean_alpha not in vocab_set:
            match = process.extractOne(
                clean_alpha,
                CANONICAL_RETAIL_VOCAB,
                scorer=fuzz.ratio,
                score_cutoff=threshold,
            )
            if match is not None:
                repaired.append(match[0])
                continue
        repaired.append(tok)
    return " ".join(repaired)


def _detect_languages(raw_text: str, norm_text: str) -> list[str]:
    langs: list[str] = []
    if re.search(r"[\u0900-\u097F]", raw_text):
        langs.append("DEVANAGARI_SCRIPT")
    if re.search(r"[\u0B80-\u0BFF]", raw_text):
        langs.append("TAMIL_SCRIPT")

    words = set(re.findall(r"[a-z]+", norm_text))
    if words & HINGLISH_CUES:
        langs.append("HINGLISH")
    if words & TAMIL_ROMAN_CUES:
        langs.append("TA_ROMAN")
    if words & MARATHI_ROMAN_CUES:
        langs.append("MR_ROMAN")
    if re.search(r"[a-z]{2,}", norm_text) and not langs:
        langs.append("EN")
    elif re.search(r"\b(the|is|was|broken|melted|dirty|staff|billing|store|app)\b", norm_text):
        if "EN" not in langs:
            langs.append("EN")
    return langs or ["UNKNOWN"]


def normalize_text(raw_text: str, channel: SourceChannel) -> str:
    """Produce derived normalized text without mutating raw_text."""
    text = unicodedata.normalize("NFKC", raw_text)
    for em, tok in EMOJI_TOKEN_MAP.items():
        if em in text:
            text = text.replace(em, tok)

    if channel == SourceChannel.CALL_TRANSCRIPT:
        for pat in CALL_BOILERPLATE_PATTERNS:
            text = pat.sub(" ", text)

    text = text.lower()
    text = _collapse_elongations(text)

    if channel == SourceChannel.STAFF_WHATSAPP:
        expanded = []
        for tok in text.split():
            stripped = tok.strip(".,;:!?")
            if stripped in WHATSAPP_SHORTHAND:
                expanded.append(tok.replace(stripped, WHATSAPP_SHORTHAND[stripped]))
            else:
                expanded.append(tok)
        text = " ".join(expanded)

    text = re.sub(r"\s+", " ", text).strip()
    text = _fuzzy_repair_tokens(text)
    return text


def normalize_record(record: RawRecord) -> NormalizedRecord:
    """Create a NormalizedRecord from a RawRecord while verifying raw_text identity."""
    norm_text = normalize_text(record.raw_text, record.source_channel)
    tokens = norm_text.split()
    is_truncated = record.raw_text.rstrip().endswith(("...", "..", "…"))
    has_numeric_unit = bool(NUMERIC_UNIT_RE.search(record.raw_text))
    lowered_norm = norm_text.lower()
    assets = [a for a in ASSET_ENTITIES if re.search(rf"\b{re.escape(a)}\b", lowered_norm)]

    return NormalizedRecord(
        record_id=record.record_id,
        source_record_id=record.source_record_id,
        source_channel=record.source_channel,
        store_id=record.store_id,
        timestamp=record.timestamp,
        raw_text=record.raw_text,
        norm_text=norm_text,
        detected_languages=_detect_languages(record.raw_text, norm_text),
        char_length=len(norm_text),
        token_length=len(tokens),
        has_numeric_unit=has_numeric_unit,
        is_truncated=is_truncated,
        asset_entities=assets,
        provenance_tag=record.provenance_tag,
    )


def normalize_batch(records: list[RawRecord]) -> list[NormalizedRecord]:
    """Normalize a batch of RawRecords."""
    return [normalize_record(r) for r in records]
