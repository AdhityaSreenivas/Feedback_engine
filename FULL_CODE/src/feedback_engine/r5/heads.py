"""R5 classifier: issue-type, severity and actionable heads.

* Issue (33-way): TF-IDF features, balanced linear model. Optional exact-text label propagation copies
  the issue type of an identical (normalised) text from the *training* labels only. The organiser
  guarantees identical texts carry the same issue type.
* Severity: 4-class impact model on text plus the issue type (true in training, predicted at inference),
  then ``max(floor, impact)`` with floors from ``issue_taxonomy.csv``.
* Actionable: rules first, then a learned *specificity* model.
  - non-operational types are never actionable;
  - an operational record with no official store attribution is actionable only if its type is a
    *chain-level* type, learned from the training labels as types whose unattributed records were ever
    actionable (no issue IDs are hard-coded);
  - the remaining routable rows get a model trained on routable operational training rows.

Everything is fit only on the rows passed to :meth:`R5Classifier.fit`, so fold training is leakage-safe.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import ComplementNB
from sklearn.svm import LinearSVC

from .features import TextFeaturizer, normalise_text
from .taxonomy import SEVERITY_ORDER, Taxonomy

SEED = 20261218


@dataclass(frozen=True)
class HeadConfig:
    """Settings of the three classifier heads (issue type, severity, actionable)."""

    name: str = "lr_base"
    issue_model: str = "lr"  # lr | svm | cnb | ensemble
    issue_C: float = 10.0
    sev_C: float = 4.0
    sev_balanced: bool = False
    sev_use_issue: bool = True
    act_C: float = 4.0
    act_threshold: float = 0.5
    use_customer_turns: bool = True
    exact_text_propagation: bool = True
    self_training: bool = False
    self_training_threshold: float = 0.9
    min_df: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


def _issue_estimator(cfg: HeadConfig):
    if cfg.issue_model == "lr":
        return LogisticRegression(C=cfg.issue_C, class_weight="balanced", max_iter=3000, random_state=SEED)
    if cfg.issue_model == "svm":
        return CalibratedClassifierCV(LinearSVC(C=cfg.issue_C / 20, class_weight="balanced", random_state=SEED), cv=3)
    if cfg.issue_model == "cnb":
        return ComplementNB(alpha=0.3)
    raise ValueError(cfg.issue_model)


@dataclass
class R5Classifier:
    """Issue-type, severity and actionable heads trained together; predicts with class probabilities."""

    taxonomy: Taxonomy
    config: HeadConfig = field(default_factory=HeadConfig)

    # fitted state
    featurizer: TextFeaturizer | None = None
    issue_models: list = field(default_factory=list)
    issue_classes: np.ndarray | None = None
    sev_model: LogisticRegression | None = None
    act_model: LogisticRegression | None = None
    chain_level_types: frozenset[str] = frozenset()
    issue_kinds: list[str] = field(default_factory=list)
    act_constant: float = 0.0
    text_to_issue: dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------------ helpers
    def _issue_onehot(self, issue_ids) -> sp.csr_matrix:
        idx = {c: i for i, c in enumerate(self.taxonomy.ids)}
        rows = np.arange(len(issue_ids))
        cols = np.array([idx[i] for i in issue_ids])
        return sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(rows), len(idx)))

    def _issue_proba(self, X) -> np.ndarray:
        probs = [m.predict_proba(X) for m in self.issue_models]
        return np.mean(probs, axis=0)

    # ------------------------------------------------------------------ fit
    def fit(self, train: pd.DataFrame, unlabelled: pd.DataFrame | None = None) -> R5Classifier:
        """``train``: feedback rows merged with labels plus an ``n_official_stores`` column."""
        cfg = self.config
        train = train.reset_index(drop=True)
        self.featurizer = TextFeaturizer(use_customer_turns=cfg.use_customer_turns, min_df=cfg.min_df).fit(
            train if unlabelled is None or not cfg.self_training else pd.concat([train, unlabelled], ignore_index=True)
        )
        X = self.featurizer.transform(train)
        y_issue = train["issue_type_id"].to_numpy()

        kinds = ["lr", "svm", "cnb"] if cfg.issue_model == "ensemble" else [cfg.issue_model]
        # The calibrated SVM needs >= 3 examples per class (3-fold calibration). With tiny training sets
        # (early weeks of a walk-forward replay) it is dropped from the ensemble, or replaced by LR.
        if pd.Series(y_issue).value_counts().min() < 3:
            kinds = [k for k in kinds if k != "svm"] or ["lr"]
        self.issue_kinds = kinds
        self.issue_models = [
            _issue_estimator(HeadConfig(**{**cfg.to_dict(), "issue_model": k})).fit(X, y_issue) for k in kinds
        ]
        self.issue_classes = self.issue_models[0].classes_

        if cfg.self_training and unlabelled is not None and len(unlabelled):
            Xu = self.featurizer.transform(unlabelled)
            pu = self._issue_proba(Xu)
            keep = pu.max(axis=1) >= cfg.self_training_threshold
            if keep.any():
                X2 = sp.vstack([X, Xu[keep]]).tocsr()
                y2 = np.concatenate([y_issue, self.issue_classes[pu[keep].argmax(axis=1)]])
                self.issue_models = [
                    _issue_estimator(HeadConfig(**{**cfg.to_dict(), "issue_model": k})).fit(X2, y2) for k in kinds
                ]

        if cfg.exact_text_propagation:
            norm = train["text"].map(normalise_text)
            self.text_to_issue = dict(zip(norm, y_issue, strict=False))

        # severity head (impact); floors applied at predict time
        Xs = sp.hstack([X, self._issue_onehot(y_issue)]).tocsr() if cfg.sev_use_issue else X
        if train["severity"].nunique() < 2:
            raise ValueError("severity head needs at least two severity levels in the training labels")
        self.sev_model = LogisticRegression(
            C=cfg.sev_C, class_weight="balanced" if cfg.sev_balanced else None, max_iter=3000, random_state=SEED
        ).fit(Xs, train["severity"].str.lower().to_numpy())

        # actionable: chain-level types learned from labels, then a specificity model on routable rows
        op = train["issue_type_id"].isin(self.taxonomy.operational_ids).to_numpy()
        attributed = (train["n_official_stores"] > 0).to_numpy()
        act = train["actionable"].astype(int).to_numpy()
        unattributed_op = pd.DataFrame({"t": y_issue, "a": act})[op & ~attributed]
        self.chain_level_types = frozenset(unattributed_op.loc[unattributed_op["a"] == 1, "t"].unique())
        routable = op & (attributed | np.isin(y_issue, list(self.chain_level_types)))
        Xa = sp.hstack([X, self._issue_onehot(y_issue)]).tocsr()
        if len(np.unique(act[routable])) == 2:
            self.act_model = LogisticRegression(
                C=cfg.act_C, class_weight="balanced", max_iter=3000, random_state=SEED
            ).fit(Xa[routable], act[routable])
        else:  # degenerate tiny training set: constant probability
            self.act_model = None
            self.act_constant = float(act[routable].mean()) if routable.any() else 0.0
        return self

    # ------------------------------------------------------------------ predict
    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        """``rows``: feedback rows with ``n_official_stores``. Returns predictions plus diagnostics."""
        cfg = self.config
        rows = rows.reset_index(drop=True)
        X = self.featurizer.transform(rows)
        proba = self._issue_proba(X)
        issue = self.issue_classes[proba.argmax(axis=1)]
        issue_conf = proba.max(axis=1)
        propagated = np.zeros(len(rows), dtype=bool)
        if cfg.exact_text_propagation:
            norm = rows["text"].map(normalise_text)
            # The organiser guarantees identical texts carry one issue type. Channel and rating features can
            # still split a group of identical unlabelled texts, so each group takes the class with the highest
            # mean probability over its members (a group of one is unchanged).
            codes = pd.factorize(norm)[0]
            if len(codes) and codes.max() + 1 < len(codes):
                sums = np.zeros((codes.max() + 1, proba.shape[1]))
                np.add.at(sums, codes, proba)
                mean = sums / np.bincount(codes)[:, None]
                issue = self.issue_classes[mean.argmax(axis=1)][codes]
                issue_conf = mean.max(axis=1)[codes]
            if self.text_to_issue:
                hit = norm.map(self.text_to_issue)
                propagated = hit.notna().to_numpy()
                issue = np.where(propagated, hit.fillna("").to_numpy(), issue)
                issue_conf = np.where(propagated, 1.0, issue_conf)

        Xs = sp.hstack([X, self._issue_onehot(issue)]).tocsr() if cfg.sev_use_issue else X
        impact = self.sev_model.predict(Xs)
        severity = self.taxonomy.apply_floor(issue, impact)

        op = np.isin(issue, list(self.taxonomy.operational_ids))
        attributed = (rows["n_official_stores"] > 0).to_numpy()
        routable = op & (attributed | np.isin(issue, list(self.chain_level_types)))
        Xa = sp.hstack([X, self._issue_onehot(issue)]).tocsr()
        p_act = np.zeros(len(rows))
        if routable.any():
            if self.act_model is None:
                p_act[routable] = self.act_constant
            else:
                p_act[routable] = self.act_model.predict_proba(Xa[routable])[:, list(self.act_model.classes_).index(1)]
        actionable = (routable & (p_act >= cfg.act_threshold)).astype(int)

        return pd.DataFrame(
            {
                "feedback_id": rows["feedback_id"].to_numpy(),
                "issue_type_id": issue,
                "severity": severity,
                "actionable": actionable,
                "issue_confidence": issue_conf,
                "actionable_probability": p_act,
                "routable": routable,
                "exact_text_propagated": propagated,
            }
        )


__all__ = ["SEED", "SEVERITY_ORDER", "HeadConfig", "R5Classifier"]
