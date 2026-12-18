# Model Card — Feedback Engine Classifiers

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This Model Card documents both predictive models in **Feedback Engine — Voice-of-Store Intelligence Platform**: the production default **Level 1 Baseline (`Level1ClassifierBundle`)** and the optional experimental **Level 2 Multilingual Encoder Candidate (`FrozenMuRILEncoder`)**.

---

## 1. Model Overview

| Attribute | Level 1 Baseline (Production Default) | Level 2 Experimental Candidate (`[muril]`) |
|---|---|---|
| **Identifier / Version** | `level1_tfidf_logreg` / `level1-char-tfidf-v1` | `level2_frozen_muril_logreg` / `level2-muril-frozen-v1` |
| **Source Implementation** | [`src/feedback_engine/models/classifier.py`](../src/feedback_engine/models/classifier.py) & [`tfidf_features.py`](../src/feedback_engine/features/tfidf_features.py) | [`src/feedback_engine/features/muril_encoder.py`](../src/feedback_engine/features/muril_encoder.py) & [`model_comparison.py`](../src/feedback_engine/evaluation/model_comparison.py) |
| **Architecture** | Char `3–5` + Word `1–2` TF-IDF (`35k` max features) + channel one-hot + `7` numeric metadata scalars → 3 separate `LogisticRegression` heads (`C=2.0`, `class_weight="balanced"`; `LGBMClassifier` option) | Frozen `google/muril-base-cased` (`Apache-2.0`, `768`-d float32 attention-mask-weighted mean pooling, `max_length=160`) + metadata + LogisticRegression comparison heads |
| **Activation Status** | **Enabled & Default** (`level2_muril.enabled: false`) | **Disabled by Default** (`EXPERIMENTAL_CANDIDATE_ONLY`, opt-in) |
| **Real RT-05 Quality Status** | **`NOT EVALUATED — NO VALID RT-05 LABELS`** | **`NOT EVALUATED — NO VALID RT-05 LABELS`** |
| **Adoption Recommendation** | **`RETAIN_TFIDF_BASELINE`** | Hold behind Round 2 `recommend_model_decision()` gate |

---

## 2. Model Purpose, Inputs & Outputs

Both architectures target three independent multi-task outputs (explicitly decoupling operational urgency from incident actionability):
1. **`issue_type` (`issue_head`):** Multi-class assignment into configured operational categories ([`configs/taxonomy.yaml`](../configs/taxonomy.yaml), currently `10` dev placeholder classes pending Round 2 `~30`-class release). Runtime enforces strict match against `configs/taxonomy.yaml`.
2. **`pred_severity` (`severity_head`):** Classifier severity estimate (`LOW`, `MEDIUM`, `HIGH`). **Never overwritten** by deterministic Stage 2 safety policy overrides (safety alerts set separate `final_severity = HIGH` in [`escalation.py`](../src/feedback_engine/routing/escalation.py)).
3. **`actionable` (`action_head` → `actionability_prob`):** Calibrated probability `P(actionable)` that a feedback record describes an inspectable operational fault rather than generic praise or vague noise.

**Inputs:** `NormalizedRecord.norm_text`, `source_channel`, optional numeric `rating` (`0–5`), length/truncation markers, numeric-unit flags, and `asset_entities`. Original `RawRecord.raw_text` is kept separate and unmodified.

---

## 3. Training Data Provenance & Leakage Controls

- **Current Repository State:** No genuine human-reviewed RT-05 labelled dataset has been released yet (`0` rows in `data/annotations/annotation_template.csv`).
- **Synthetic Training Boundaries:** Models trained during `make demo` (`outputs/demo/demo_level1_model.joblib`) or `run_level1.py --mode dev-fixture` fit strictly on synthetic fixtures tagged `SYNTHETIC_DEMO_ONLY` / `SYNTHETIC_DEV_ONLY` for integration testing. These artifacts **must never** be reported as real RT-05 accuracy or deployed to production.
- **Public Sentiment Rejection:** Sentiment labels (`positive`/`negative`/`neutral`) from external corpora are programmatically rejected as training targets (`SENTIMENT_LABEL_AS_ISSUE` in [`readiness.py`](../src/feedback_engine/ingestion/readiness.py) & [`annotation/workflow.py`](../src/feedback_engine/annotation/workflow.py)).
- **Holdout Enforcement:** `Level1ClassifierBundle.fit()` raises `ValueError` if any `heldout_store_ids` record enters supervised training; `build_leakage_free_splits()` excludes cross-store duplicate bridge groups.

---

## 4. Calibration & Evaluation Methodology

- **Chronological Platt Scaling:** Training data sorted by timestamp splits earliest base rows (`80%`) from a strictly subsequent chronological calibration tail (`20%`) via `_choose_chronological_cut()`. When tail class support matches base classes, `CalibratedClassifierCV(..., method="sigmoid", ensemble=True)` fits Platt scaling strictly on the tail (`allow_isotonic: false`, `min_samples_for_isotonic: 1000`).
- **Evaluation Gate (`scripts/evaluate_model_candidates.py`):** Evaluates candidate models across unseen future windows (`chrono_test`) and unseen stores (`heldout_test`), comparing macro F1, rare-class F1, `HIGH` severity recall, `actionability` Brier/ECE calibration error, and paired bootstrap confidence intervals before recommending promotion (`recommend_model_decision()`).

---

## 5. Hardware & Throughput Benchmarks (Synthetic Inputs Only)

Observed on Apple M4 (`10` CPU cores, `16 GiB` RAM, macOS `arm64`):
- **Level 1 TF-IDF Baseline (`40,000` synthetic records):**
  - `27,886.9 rec/s` (`1.4344s` inference) in Phase 3 audit (`FINAL_SYSTEM_AUDIT.md`) and `31,871 rec/s` (`1.2551s`) in pre-audit check (`LEVEL2_HANDOFF.md`), with `~141 KB` artifact size (`dev` bundle) and no PyTorch runtime dependency.
- **Frozen `google/muril-base-cased` (`64` multilingual texts, `max_length=160`, recorded in [`docs/LEVEL2_HANDOFF.md`](LEVEL2_HANDOFF.md)):**
  - CPU best: `91.41 rec/s` (`batch_size=4`, median latency `10.94 ms/rec`, `1013.05 MB` peak RSS) — unbucketed dynamic padding reduces `batch_size=16` throughput (`44.87 rec/s`).
  - MPS (optional Apple GPU): `186.33 rec/s` (`batch_size=4`, `max abs diff = 1.19e-07` vs. CPU).

---

## 6. Intended Use, Out-of-Scope Use & Limitations

- **Intended Use:** Offline/internal retail feedback routing, incident surveillance pre-triage, software validation, and model comparison research once organiser RT-05 annotations arrive.
- **Out-of-Scope Use:**
  - Fully autonomous HR disciplinary action, automated store shutdowns, or unverified legal determinations without human evidence review.
  - Treating `google/muril-base-cased` as validated or production-ready prior to Round 2 evaluation.
  - Deploying uploaded `.joblib` artifacts from untrusted users (strictly blocked by [`security.py`](../src/feedback_engine/security.py)).
- **Key Risks & Bias Considerations:**
  1. Taxonomy mismatch until Round 2 `~30`-category schema is supplied (`PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2`).
  2. Potential performance skew across low-resource regional languages (`ta`, `mr`, Romanized variants) unmeasurable until adjudicated human labels arrive.
  3. On macOS Apple Silicon, running Homebrew `libomp` (`LightGBM`) in the same process before multi-threaded PyTorch requires initializing `torch` first or setting `n_jobs=1` (`LEVEL2_HANDOFF.md`).
