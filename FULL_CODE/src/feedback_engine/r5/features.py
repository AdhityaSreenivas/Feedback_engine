"""Text views and sparse features for the R5 classifier heads (scikit-learn only)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer

_WS = re.compile(r"\s+")
_TURN = re.compile(r"(Agent|Customer)\s*:", re.IGNORECASE)


def normalise_text(text: str) -> str:
    """NFKC, lower-case, collapse whitespace. Emojis and punctuation are kept."""
    return _WS.sub(" ", unicodedata.normalize("NFKC", text or "").lower()).strip()


def customer_turns(text: str) -> str:
    """Concatenate the ``Customer:`` spans of a call transcript; the full text when there are none."""
    parts = _TURN.split(text or "")
    # split keeps the speaker labels: [pre, speaker, utterance, speaker, utterance, ...]
    spans = [parts[i + 1] for i in range(1, len(parts) - 1, 2) if parts[i].lower() == "customer"]
    return " ".join(s.strip() for s in spans) if spans else (text or "")


def text_views(feedback: pd.DataFrame, use_customer_turns: bool) -> pd.DataFrame:
    """Columns: ``full`` (channel token + normalised text) and ``main`` (customer turns for calls)."""
    text = feedback["text"].fillna("").astype(str)
    channel_tok = "__ch_" + feedback["channel"].fillna("").astype(str) + "__ "
    full = channel_tok + text.map(normalise_text)
    if use_customer_turns:
        is_call = feedback["channel"].astype(str).str.contains("call", case=False)
        main_raw = np.where(is_call, text.map(customer_turns), text)
        main = channel_tok + pd.Series(main_raw, index=feedback.index).map(normalise_text)
    else:
        main = full
    return pd.DataFrame({"full": full, "main": main}, index=feedback.index)


@dataclass
class TextFeaturizer:
    """word 1-2 + char_wb 2-5 TF-IDF on the main view, plus a small dense block (rating, channel)."""

    use_customer_turns: bool = True
    word_max_features: int | None = 60000
    char_max_features: int | None = 120000
    min_df: int = 1
    _word: TfidfVectorizer | None = field(default=None, init=False, repr=False)
    _char: TfidfVectorizer | None = field(default=None, init=False, repr=False)
    _channels: list[str] = field(default_factory=list, init=False, repr=False)

    def fit(self, feedback: pd.DataFrame) -> TextFeaturizer:
        views = text_views(feedback, self.use_customer_turns)
        self._word = TfidfVectorizer(
            analyzer="word",
            ngram_range=(1, 2),
            min_df=self.min_df,
            max_features=self.word_max_features,
            sublinear_tf=True,
            token_pattern=r"(?u)\b\w+\b",
        ).fit(views["main"])
        self._char = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 5),
            min_df=self.min_df,
            max_features=self.char_max_features,
            sublinear_tf=True,
        ).fit(views["main"])
        self._channels = sorted(feedback["channel"].astype(str).unique())
        return self

    def _dense(self, feedback: pd.DataFrame) -> sp.csr_matrix:
        rating = pd.to_numeric(feedback["rating"], errors="coerce")
        cols = [
            rating.isna().astype(float).to_numpy(),
            rating.fillna(0).to_numpy() / 5.0,
        ]  # non-negative (ComplementNB)
        cols += [(feedback["channel"].astype(str) == c).astype(float).to_numpy() for c in self._channels]
        return sp.csr_matrix(np.column_stack(cols))

    def transform(self, feedback: pd.DataFrame) -> sp.csr_matrix:
        views = text_views(feedback, self.use_customer_turns)
        return sp.hstack(
            [self._word.transform(views["main"]), self._char.transform(views["main"]), self._dense(feedback)]
        ).tocsr()
