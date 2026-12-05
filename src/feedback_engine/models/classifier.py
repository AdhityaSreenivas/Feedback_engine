"""Three separate baseline classifiers: issue_type, pred_severity, actionability."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Optional
import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from lightgbm import LGBMClassifier

from feedback_engine.contracts import NormalizedRecord, PredictionOutput, RawRecord, SeverityLevel
from feedback_engine.features import Level1FeaturePipeline
from feedback_engine.logging_utils import get_logger

logger = get_logger(__name__)


class ModelNotTrainedError(RuntimeError):
    """Raised when inference is invoked without a trained model artifact."""


def _make_base_estimator(model_cfg: dict[str, Any], seed: int) -> Any:
    l1 = model_cfg.get("level1_baseline", {})
    ctype = l1.get("classifier_type", "logistic_regression")
    if ctype == "lightgbm":
        lgb_cfg = l1.get("lightgbm", {})
        return LGBMClassifier(
            n_estimators=int(lgb_cfg.get("n_estimators", 200)),
            learning_rate=float(lgb_cfg.get("learning_rate", 0.05)),
            num_leaves=int(lgb_cfg.get("num_leaves", 31)),
            class_weight=lgb_cfg.get("class_weight", "balanced"),
            random_state=seed,
            verbose=-1,
        )
    lr_cfg = l1.get("logistic_regression", {})
    return LogisticRegression(
        C=float(lr_cfg.get("C", 2.0)),
        max_iter=int(lr_cfg.get("max_iter", 1000)),
        class_weight=lr_cfg.get("class_weight", "balanced"),
        random_state=seed,
    )


def _fit_calibrated_head(
    x_mat,
    y_arr: np.ndarray,
    model_cfg: dict[str, Any],
    seed: int,
) -> tuple[Any, str]:
    """Fit base estimator with Isotonic/Platt CV calibration when sample counts permit."""
    cal_cfg = model_cfg.get("level1_baseline", {}).get("calibration", {})
    pref_method = cal_cfg.get("preferred_method", "isotonic")
    fallback_method = cal_cfg.get("fallback_method", "sigmoid")
    min_iso = int(cal_cfg.get("min_samples_for_isotonic", 200))
    cv_folds = int(cal_cfg.get("cv_folds", 3))

    counts = Counter(y_arr.tolist())
    min_class_n = min(counts.values()) if counts else 0

    if len(counts) < 2:
        raise ValueError("Target requires at least 2 distinct classes for classification training.")

    base = _make_base_estimator(model_cfg, seed)
    if min_class_n >= cv_folds:
        method = pref_method if len(y_arr) >= min_iso else fallback_method
        cal = CalibratedClassifierCV(estimator=base, method=method, cv=cv_folds)
        cal.fit(x_mat, y_arr)
        return cal, f"calibrated_{method}_cv{cv_folds}"

    if min_class_n >= 2:
        cal = CalibratedClassifierCV(estimator=base, method=fallback_method, cv=2)
        cal.fit(x_mat, y_arr)
        return cal, f"calibrated_{fallback_method}_cv2"

    logger.warning("Minority class has <2 samples; fitting uncalibrated baseline estimator.")
    base.fit(x_mat, y_arr)
    return base, "uncalibrated_insufficient_cv_samples"


class Level1ClassifierBundle:
    """Holds shared Level 1 feature extractor + three independent prediction heads."""

    def __init__(self, model_cfg: dict[str, Any], model_version: str = "level1-char-tfidf-v1") -> None:
        self.model_cfg = model_cfg
        self.seed = int(model_cfg.get("random_seed", 42))
        self.model_version = model_version
        self.feature_pipeline = Level1FeaturePipeline(model_cfg)
        self.issue_head: Any = None
        self.severity_head: Any = None
        self.action_head: Any = None
        self.calibration_notes: dict[str, str] = {}
        self.training_store_ids: set[str] = set()
        self._is_fitted = False

    def fit(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
        issue_labels: list[str],
        severity_labels: list[str],
        actionable_labels: list[int],
        heldout_store_ids: Optional[set[str]] = None,
    ) -> None:
        """Fit all three independent classification heads with leakage protection."""
        n = len(norm_records)
        if not (len(raw_records) == n == len(issue_labels) == len(severity_labels) == len(actionable_labels)):
            raise ValueError("All training inputs and label arrays must have matching lengths.")
        if n == 0:
            raise ValueError("Cannot train Level1ClassifierBundle on zero records.")

        train_stores = {r.store_id for r in raw_records}
        if heldout_store_ids and (train_stores & heldout_store_ids):
            overlap = sorted(train_stores & heldout_store_ids)
            raise ValueError(
                f"Leakage detected: held-out store labels cannot be used in training: {overlap}"
            )
        self.training_store_ids = train_stores

        x_mat = self.feature_pipeline.fit_transform(norm_records, raw_records)
        self.issue_head, c_issue = _fit_calibrated_head(
            x_mat, np.asarray(issue_labels), self.model_cfg, self.seed
        )
        self.severity_head, c_sev = _fit_calibrated_head(
            x_mat, np.asarray([str(s).upper() for s in severity_labels]), self.model_cfg, self.seed
        )
        self.action_head, c_act = _fit_calibrated_head(
            x_mat, np.asarray(actionable_labels, dtype=np.int64), self.model_cfg, self.seed
        )
        self.calibration_notes = {
            "issue_head": c_issue,
            "severity_head": c_sev,
            "action_head": c_act,
        }
        self._is_fitted = True
        logger.info("Trained Level1ClassifierBundle on %d rows (%s).", n, self.calibration_notes)

    def predict(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
        actionability_threshold: float = 0.5,
        heldout_store_ids: Optional[set[str]] = None,
    ) -> list[PredictionOutput]:
        """Generate three independent predictions per record (`pred_severity` kept clean)."""
        if not self._is_fitted:
            raise ModelNotTrainedError("Level1ClassifierBundle is not fitted.")
        if not norm_records:
            return []

        x_mat = self.feature_pipeline.transform(norm_records, raw_records)
        issue_probs = self.issue_head.predict_proba(x_mat)
        issue_classes = self.issue_head.classes_

        sev_probs = self.severity_head.predict_proba(x_mat)
        sev_classes = self.severity_head.classes_

        act_probs = self.action_head.predict_proba(x_mat)
        act_classes = list(self.action_head.classes_)
        pos_col = act_classes.index(1) if 1 in act_classes else -1

        heldout = heldout_store_ids or set()
        outputs: list[PredictionOutput] = []
        ctype = self.model_cfg.get("level1_baseline", {}).get("classifier_type", "logistic_regression")

        for idx, rec in enumerate(norm_records):
            i_idx = int(np.argmax(issue_probs[idx]))
            s_idx = int(np.argmax(sev_probs[idx]))
            p_act = float(act_probs[idx, pos_col]) if pos_col >= 0 else 0.0

            outputs.append(
                PredictionOutput(
                    record_id=rec.record_id,
                    pred_issue=str(issue_classes[i_idx]),
                    issue_confidence=float(issue_probs[idx, i_idx]),
                    pred_severity=SeverityLevel(str(sev_classes[s_idx]).upper()),
                    severity_confidence=float(sev_probs[idx, s_idx]),
                    actionability_prob=float(np.clip(p_act, 0.0, 1.0)),
                    pred_actionable=bool(p_act >= actionability_threshold),
                    model_version=self.model_version,
                    feature_provenance=f"char_word_tfidf_metadata_{ctype}",
                    is_heldout_store_warmup=(rec.store_id in heldout),
                )
            )
        return outputs

    def save(self, path: str | Path) -> Path:
        fpath = Path(path)
        fpath.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, fpath)
        return fpath

    @classmethod
    def load(cls, path: str | Path) -> "Level1ClassifierBundle":
        fpath = Path(path)
        if not fpath.exists():
            raise ModelNotTrainedError(f"Trained model artifact not found at: {fpath}")
        return joblib.load(fpath)
