"""Static check (secondary to the disguised-data fixtures): runtime R5 code holds no literal ids or dates."""

from __future__ import annotations

import re
from pathlib import Path

import feedback_engine.r5 as r5pkg

FORBIDDEN = {
    "store id": re.compile(r"\bST-[A-Z0-9]{3,}"),
    "feedback id": re.compile(r"\bFB-[A-Z0-9]{3,}"),
    "issue type id": re.compile(r"\b(?:IT|NI)\d{2}\b"),
    "ISO date": re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b"),
    "week number": re.compile(r"\bweek(?:_index)?\s*(?:==|=|<=|>=|<|>)\s*\d+", re.IGNORECASE),
}


def test_runtime_r5_code_has_no_literal_ids_or_dates():
    root = Path(r5pkg.__file__).parent
    hits = []
    for path in sorted(root.rglob("*.py")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for what, rx in FORBIDDEN.items():
                if rx.search(line):
                    hits.append(f"{path.name}:{n}: {what}: {line.strip()}")
    assert not hits, "\n".join(hits)
