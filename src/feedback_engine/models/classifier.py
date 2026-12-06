"""Three separate baseline classifiers: issue_type, pred_severity, actionability."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Optional
import joblib
import numpy as np
from scipy import sparse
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


def _choose_chronological_cut(
    n: int,
    cal_frac: float,
    label_sequences: list[list[Any]],
) -> int:
    """Choose chronological cut separating early base-fit rows from tail calibration rows."""
    init_cut = max(1, min(n - 1, int(round(n * (1.0 - cal_frac)))))
    min_cut = max(2, int(0.55 * n))

    def _covers_all(cut_pt: int) -> bool:
        for seq in label_sequences:
            if set(seq[:cut_pt]) != set(seq[cut_pt:]):
                return False
        return True

    if _covers_all(init_cut):
        return init_cut
    for cand in range(init_cut - 1, min_cut - 1, -1):
        if _covers_all(cand):
            return cand
    return init_cut


def _fit_calibrated_head(
    x_stack: sparse.csr_matrix,
    y_arr: np.ndarray,
    n_base: int,
    model_cfg: dict[str, Any],
    seed: int,
) -> tuple[Any, str]:
    """Fit base estimator on chronological prefix and calibrate strictly on chronological tail."""
    y_base = y_arr[:n_base]
    y_cal = y_arr[n_base:]

    cal_cfg = model_cfg.get("level1_baseline", {}).get("calibration", {})
    pref_method = str(cal_cfg.get("preferred_method", "sigmoid")).lower()
    allow_iso = bool(cal_cfg.get("allow_isotonic", False))
    fallback_method = str(cal_cfg.get("fallback_method", "sigmoid")).lower()
    min_iso = int(cal_cfg.get("min_samples_for_isotonic", 1000))

    base_classes = set(y_base.tolist())
    if len(base_classes) < 2:
        raise ValueError("Target requires at least 2 distinct classes for classification training.")

    base = _make_base_estimator(model_cfg, seed)
    cal_classes = set(y_cal.tolist())

    # Require chronological tail to cover classes present in base fit; never use random stratified CV
    if len(y_cal) >= 2 and cal_classes == base_classes and len(cal_classes) >= 2:
        method = (
            "isotonic"
            if (pref_method == "isotonic" and allow_iso and len(y_cal) >= min_iso)
            else fallback_method
        )
        base_idx = np.arange(n_base)
        cal_idx = np.arange(n_base, len(y_arr))
        cal = CalibratedClassifierCV(
            estimator=base,
            method=method,
            cv=[(base_idx, cal_idx)],
            ensemble=True,
        )
        cal.fit(x_stack, y_arr)
        return cal, f"chronological_{method}(base={n_base},cal={len(y_cal)})"

    logger.warning(
        "Chronological calibration tail (n=%d) lacks full class support; fitting uncalibrated base model.",
        len(y_cal),
    )
    base.fit(x_stack[:n_base], y_base)
    return base, f"uncalibrated_chronological_insufficient_cal(base={n_base},cal={len(y_cal)})"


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
        self.chronological_split_info: dict[str, Any] = {}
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
        """Fit TF-IDF features and three classification heads with strict chronological calibration."""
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

        # Sort strictly in chronological order so calibration only uses future-relative-to-base tail
        order = sorted(range(n), key=lambda i: (raw_records[i].timestamp, raw_records[i].record_id))
        ord_norm = [norm_records[i] for i in order]
        ord_raw = [raw_records[i] for i in order]
        ord_iss = [str(issue_labels[i]) for i in order]
        ord_sev = [str(severity_labels[i]).upper() for i in order]
        ord_act = [int(actionable_labels[i]) for i in order]

        cal_frac = float(
            self.model_cfg.get("level1_baseline", {}).get("calibration", {}).get("calibration_fraction", 0.20)
        )
        cal_frac = min(max(cal_frac, 0.10), 0.40)

        if n >= 4:
            cut = _choose_chronological_cut(n, cal_frac, [ord_iss, ord_sev, ord_act])
        else:
            cut = n

        base_norm, base_raw = ord_norm[:cut], ord_raw[:cut]
        cal_norm, cal_raw = ord_norm[cut:], ord_raw[cut:]

        # Fit feature pipeline strictly on base training prefix (zero calibration-tail IDF leakage)
        x_base = self.feature_pipeline.fit_transform(base_norm, base_raw)
        if cal_norm:
            x_cal = self.feature_pipeline.transform(cal_norm, cal_raw)
            x_stack = sparse.vstack([x_base, x_cal], format="csr")
        else:
            x_stack = x_base

        self.issue_head, c_issue = _fit_calibrated_head(
            x_stack, np.asarray(ord_iss), cut, self.model_cfg, self.seed
        )
        self.severity_head, c_sev = _fit_calibrated_head(
            x_stack, np.asarray(ord_sev), cut, self.model_cfg, self.seed
        )
        self.action_head, c_act = _fit_calibrated_head(
            x_stack, np.asarray(ord_act, dtype=np.int64), cut, self.model_cfg, self.seed
        )
        self.calibration_notes = {
            "issue_head": c_issue,
            "severity_head": c_sev,
            "action_head": c_act,
        }
        self.chronological_split_info = {
            "n_total": n,
            "n_base": cut,
            "n_cal": n - cut,
            "max_base_ts": base_raw[-1].timestamp.isoformat(),
            "min_cal_ts": cal_raw[0].timestamp.isoformat() if cal_raw else None,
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
        from feedback_engine.security import resolve_trusted_model_artifact

        fpath = resolve_trusted_model_artifact(path, enforce_trusted_root=False)
        if not fpath.exists():
            raise ModelNotTrainedError(f"Trained model artifact not found at: {fpath}")
        loaded = joblib.load(fpath)
        if not isinstance(loaded, cls):
            raise ValueError(
                f"Invalid artifact object type {type(loaded).__name__}; expected Level1ClassifierBundle."
            )
        return loaded
