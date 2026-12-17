"""PII masking for quotes shown in briefs and the dashboard (display only; data is never modified)."""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s-]{7,}\d)(?!\w)")
_LONG_NUMBER = re.compile(r"\b\d{6,}\b")
# Self-introductions (case-insensitive) followed by a capitalised name (case-sensitive).
_NAME_INTRO = re.compile(r"\b((?i:my name is|this is|i am|i'm|mera naam|main|naam))\s+([A-Z][a-z]+)\b")

# Lower-case names in call-centre openers ("this is sneha how may I help", "main neha baat kar rahi hoon").
_OPENER_NAME = re.compile(
    r"\b((?i:my name is|this is|main|naam))\s+([a-z]+)(?=\s+(?i:speaking|here|from|how|baat|bol|aapki|aap|,))"
)


def mask_pii(text: str) -> str:
    """Mask e-mail addresses, phone-like and long numbers, and a name right after a self-introduction."""
    t = _EMAIL.sub("[email]", str(text))
    t = _PHONE.sub("[number]", t)
    t = _LONG_NUMBER.sub("[number]", t)
    t = _NAME_INTRO.sub(lambda m: f"{m.group(1)} [name]", t)
    t = _OPENER_NAME.sub(lambda m: f"{m.group(1)} [name]", t)
    return t
