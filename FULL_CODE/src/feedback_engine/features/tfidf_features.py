"""Level 1 feature extraction: Char 3-5 TF-IDF + Word 1-2 TF-IDF + Metadata."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import OneHotEncoder

from feedback_engine.contracts import NormalizedRecord, RawRecord


class Level1FeaturePipeline:
    """Builds sparse feature matrices combining char n-grams, word n-grams, and metadata."""

    def __init__(self, model_cfg: dict[str, Any]) -> None:
        l1 = model_cfg.get("level1_baseline", {})
        c_cfg = l1.get("char_tfidf", {})
        w_cfg = l1.get("word_tfidf", {})

        self.char_vec = TfidfVectorizer(
            analyzer=c_cfg.get("analyzer", "char"),
            ngram_range=tuple(c_cfg.get("ngram_range", [3, 5])),
            min_df=int(c_cfg.get("min_df", 1)),
            max_features=int(c_cfg.get("max_features", 25000)),
            sublinear_tf=bool(c_cfg.get("sublinear_tf", True)),
        )
        self.word_vec = TfidfVectorizer(
            analyzer=w_cfg.get("analyzer", "word"),
            ngram_range=tuple(w_cfg.get("ngram_range", [1, 2])),
            min_df=int(w_cfg.get("min_df", 1)),
            max_features=int(w_cfg.get("max_features", 10000)),
            sublinear_tf=bool(w_cfg.get("sublinear_tf", True)),
        )
        self.channel_enc = OneHotEncoder(handle_unknown="ignore", sparse_output=True)
        self._fitted = False

    @staticmethod
    def _build_numeric_metadata(
        norm_records: list[NormalizedRecord],
        raw_by_id: dict[str, RawRecord],
    ) -> sparse.csr_matrix:
        rows = []
        for n in norm_records:
            raw = raw_by_id.get(n.record_id)
            rating = float(raw.rating) if (raw is not None and raw.rating is not None) else -1.0
            has_rating = 1.0 if (raw is not None and raw.rating is not None) else 0.0
            rows.append(
                [
                    rating / 5.0 if has_rating else 0.0,
                    has_rating,
                    min(n.char_length, 500) / 500.0,
                    min(n.token_length, 100) / 100.0,
                    1.0 if n.has_numeric_unit else 0.0,
                    1.0 if n.is_truncated else 0.0,
                    min(len(n.asset_entities), 5) / 5.0,
                ]
            )
        return sparse.csr_matrix(np.asarray(rows, dtype=np.float64))

    def fit_transform(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
    ) -> sparse.csr_matrix:
        raw_by_id = {r.record_id: r for r in raw_records}
        texts = [n.norm_text for n in norm_records]
        channels = [[n.source_channel.value] for n in norm_records]

        x_char = self.char_vec.fit_transform(texts)
        x_word = self.word_vec.fit_transform(texts)
        x_chan = self.channel_enc.fit_transform(channels)
        x_meta = self._build_numeric_metadata(norm_records, raw_by_id)
        self._fitted = True
        return sparse.hstack([x_char, x_word, x_chan, x_meta], format="csr")

    def transform(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
    ) -> sparse.csr_matrix:
        if not self._fitted:
            raise RuntimeError("Level1FeaturePipeline must be fitted before transform().")
        raw_by_id = {r.record_id: r for r in raw_records}
        texts = [n.norm_text for n in norm_records]
        channels = [[n.source_channel.value] for n in norm_records]

        x_char = self.char_vec.transform(texts)
        x_word = self.word_vec.transform(texts)
        x_chan = self.channel_enc.transform(channels)
        x_meta = self._build_numeric_metadata(norm_records, raw_by_id)
        return sparse.hstack([x_char, x_word, x_chan, x_meta], format="csr")
