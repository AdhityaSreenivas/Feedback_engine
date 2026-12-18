"""Store attribution: two deliberately separate functions.

* **Official** (``official_belongs``, ``official_candidate_stores``): an exact reproduction of the
  organiser evaluator's ``Evidence.belongs()``. Used for evidence selection, flag validation and
  detector counting, so our evidence semantics can never disagree with the scorer. The evaluator's
  rule takes precedence over anything we would prefer:

  - store ids are compared upper-cased;
  - a row with a non-empty ``store_id`` belongs only to that store (never by locality);
  - a row with an empty ``store_id`` belongs to a store when the store's lower-cased locality is a
    plain substring of the lower-cased text (no word boundaries, no other normalisation).

* **Product** (``product_attribution``): conservative attribution for display and routing. It is
  word-boundary aware, records how each row was attributed, and never invents a store. It never feeds
  the official flag files.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

import numpy as np
import pandas as pd

METHOD_STORE_ID = "store_id"
METHOD_LOCALITY_WORD = "locality_exact_word"
METHOD_LOCALITY_SUBSTRING = "locality_substring_only"
METHOD_AMBIGUOUS = "ambiguous"
METHOD_UNRESOLVED = "unresolved"

CONFIDENCE = {
    METHOD_STORE_ID: 1.0,
    METHOD_LOCALITY_WORD: 0.9,
    METHOD_LOCALITY_SUBSTRING: 0.0,
    METHOD_AMBIGUOUS: 0.0,
    METHOD_UNRESOLVED: 0.0,
}


def locality_of(store_name: str) -> str:
    """Locality exactly as the evaluator derives it: the name after its first two words, lower-cased.

    Like the evaluator, a name with fewer than three words is an error rather than a guess.
    """
    parts = store_name.split(" ", 2)
    if len(parts) < 3:
        raise ValueError(f"store_name {store_name!r} has no locality part (expected 'Saffron <Format> <Locality>')")
    return parts[2].lower()


def locality_by_store(stores: pd.DataFrame) -> dict[str, str]:
    """Map each upper-cased store_id to its locality (store_name after the format prefix)."""
    return {
        str(sid).upper(): locality_of(str(name))
        for sid, name in zip(stores["store_id"], stores["store_name"], strict=False)
    }


def official_belongs(row_store_id: str, row_text: str, flag_store_id: str, localities: Mapping[str, str]) -> bool:
    """Exact reproduction of ``evaluate.Evidence.belongs`` for one (record, flagged store) pair."""
    s = (row_store_id or "").upper()
    flag = (flag_store_id or "").upper()
    if s:
        return s == flag
    loc = localities.get(flag)
    return bool(loc) and loc in (row_text or "").lower()


def official_candidate_stores(feedback: pd.DataFrame, stores: pd.DataFrame) -> pd.Series:
    """For every row, the stores it officially belongs to (a list; usually 0 or 1 entries).

    Non-empty store_id -> ``[store_id]``; empty -> every store whose locality is a substring of the text.
    """
    localities = locality_by_store(stores)
    store_ids = feedback["store_id"].fillna("").astype(str).str.upper().to_numpy()
    text = feedback["text"].fillna("").astype(str).str.lower()
    blank = store_ids == ""
    hits = {sid: text.str.contains(loc, regex=False).to_numpy() & blank for sid, loc in localities.items() if loc}
    out: list[list[str]] = []
    for i, sid in enumerate(store_ids):
        out.append([sid] if sid else [s for s, h in hits.items() if h[i]])
    return pd.Series(out, index=feedback.index, name="official_store_ids", dtype=object)


def _word_pattern(locality: str) -> re.Pattern[str]:
    return re.compile(r"(?<![0-9a-z])" + re.escape(locality) + r"(?![0-9a-z])")


def product_attribution(feedback: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """Conservative attribution columns, aligned to ``feedback.index``.

    Columns: ``attributed_store_id`` (empty when not attributed), ``attribution_method``,
    ``attribution_confidence`` and ``candidate_store_ids`` (every store whose locality appears at all,
    kept for human review). Ambiguous and substring-only rows are left unattributed.
    """
    localities = locality_by_store(stores)
    store_ids = feedback["store_id"].fillna("").astype(str).str.upper().to_numpy()
    text = feedback["text"].fillna("").astype(str).str.lower()
    blank = store_ids == ""
    substring = {s: text.str.contains(loc, regex=False).to_numpy() & blank for s, loc in localities.items() if loc}
    word = {
        s: text.str.contains(_word_pattern(loc), regex=True).to_numpy() & blank for s, loc in localities.items() if loc
    }

    n = len(feedback)
    attributed = np.array([""] * n, dtype=object)
    method = np.array([METHOD_UNRESOLVED] * n, dtype=object)
    candidates = np.array([""] * n, dtype=object)
    for i in range(n):
        if not blank[i]:
            attributed[i], method[i], candidates[i] = store_ids[i], METHOD_STORE_ID, store_ids[i]
            continue
        subs = [s for s, h in substring.items() if h[i]]
        words = [s for s, h in word.items() if h[i]]
        candidates[i] = ";".join(subs)
        if len(subs) > 1:
            method[i] = METHOD_AMBIGUOUS
        elif len(words) == 1:
            attributed[i], method[i] = words[0], METHOD_LOCALITY_WORD
        elif len(subs) == 1:
            method[i] = METHOD_LOCALITY_SUBSTRING
    return pd.DataFrame(
        {
            "attributed_store_id": attributed,
            "attribution_method": method,
            "attribution_confidence": [CONFIDENCE[m] for m in method],
            "candidate_store_ids": candidates,
        },
        index=feedback.index,
    )


def normalise_evidence_ids(value: object) -> list[str]:
    """Parse an ``evidence_feedback_ids`` cell exactly as the evaluator does.

    ``,`` is treated as ``;``; ids are stripped and upper-cased; empties dropped; duplicates removed
    keeping first occurrence.
    """
    return list(dict.fromkeys(x.strip().upper() for x in str(value).replace(",", ";").split(";") if x.strip()))
