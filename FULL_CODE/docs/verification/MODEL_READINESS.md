# Model, Calibration & Annotation Readiness Verification

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Model Evaluation Status:** **`NOT EVALUATED — NO VALID RT-05 LABELS`**  
> Real classification accuracy (`TF-IDF + LogisticRegression` vs experimental `Frozen MuRIL`) cannot be measured until genuine human-annotated RT-05 Round 2 operational datasets arrive. All quantitative figures in this audit verify **software execution, calibration plumbing, split leakage isolation, throughput, and provenance enforcement** (`SYNTHETIC_DEV_ONLY` only).

---

## 1. Production Default Verification (`level1_tfidf_logreg`)

Verified directly against [`configs/model.yaml`](../../configs/model.yaml), [`pyproject.toml`](../../pyproject.toml), and `scripts/evaluate_model_candidates.py`:

- **Active Default Classifier:** `level1_baseline.classifier_type = "logistic_regression"` (`Char 3–5 + Word 1–2 TF-IDF` + channel/length/numeric/truncation/entity features -> 3 separate calibrated Logistic Regression heads: `issue_head`, `severity_head`, `action_head`).
- **Experimental Opt-In Model:** `level2_muril.enabled = false` (`google/muril-base-cased`, Apache-2.0, frozen `attention_mask_mean` 768-dim embeddings). `torch` and `transformers` remain isolated strictly in optional extras (`[muril]` / `[level2]`) and out of `[project.dependencies]`, `[dashboard]`, and `[dev]`.
- **Policy Decoupling Preserved:** Deterministic safety policy guardrails (`guardrail.py`) operate in parallel with ML predictions; `pred_severity` and `pred_issue` are never overwritten in `PredictionOutput`.

---

## 2. Annotation Pipeline & Pilot Validation (`SYNTHETIC_DEV_ONLY`)

Verified both against repository state (`inspect_annotation_readiness`) and an isolated `24`-record + cross-store duplicate bridge end-to-end pilot test ([`tests/test_annotation_and_model_readiness.py`](../../tests/test_annotation_and_model_readiness.py)):

| Workflow Capability | Verified Outcome |
|---|---|
| **Repo RT-05 Label Audit (`--mode check-data`)** | Returns `NOT EVALUATED — NO VALID RT-05 LABELS` (`total_valid_rt05_rows = 0`; template header-only at `data/annotations/annotation_template.csv`) |
| **PII-Free Batch Export (`export_records_for_annotation`)** | Exports eligible non-copy records (`24 / 25`); strips `reporter_id`, `message_id`, and PII columns; refuses overwrite (`FileExistsError`) |
| **Label Hygiene Validation** | Explicitly rejects sentiment terms (`"negative"`), unknown taxonomy IDs, invalid severities, missing required columns, and duplicate `record_id` submissions |
| **Dual Independent Annotator Agreement & IAA** | Tracks `annotator_1_*` vs `annotator_2_*`, preserves all `3 / 24` disagreements (`PENDING_ADJUDICATION`, `raw_agreement = 0.875`, Cohen's $\kappa$ computed) rather than silently overriding |
| **Adjudication Gate (`prepare_evaluation_ready_annotations`)** | Blocks export whenever unresolved disagreements or missing labels exist; exports `.parquet`/`.csv` cleanly after all disagreements resolve to `ADJUDICATED` |
| **Synthetic Evaluation Guardrail (`--mode evaluate`)** | Strictly rejects `SYNTHETIC_DEV_ONLY` adjudicated pilot exports (exit code `2`, `EVAL_STATUS_NO_LABELS`) so synthetic batches can never pose as organiser ground truth |
| **Split & Calibration Isolation (`audit_split_integrity`)** | Verified `zero_group_leakage = true`, `zero_store_leakage = true`, `disjoint_from_base_train = true`, `disjoint_from_val_and_test = true`, `strictly_post_base_chronology = true`, and cross-store duplicate bridge exclusion |

---

## 3. Software Comparison Harness Wiring (`--mode synthetic-software-test`)

Running `scripts/evaluate_model_candidates.py --mode synthetic-software-test` executed **both** `level1_tfidf_logreg` (production default) and `level2_frozen_muril_logreg` (experimental opt-in) end-to-end on identical `SYNTHETIC_DEV_ONLY` splits (`230` records, `6` stores, chronological `107 / 25 / 21`, held-out `S-04, S-05` warm-up `54` / test `23`):

- **Split Leakage Checks:** All 5 booleans `true` (`train_val_disjoint`, `train_test_disjoint`, `val_test_disjoint`, `heldout_store_disjoint_from_seen_splits`, `heldout_test_disjoint_from_train_val`).
- **Chronological Calibration Tail:** `86` base training rows strictly preceding `21` calibration rows (`2026-11-12` <= `2026-11-13`) on both models.
- **Production Recommendation Guard:** Returned `"recommendation": "RETAIN_TFIDF_BASELINE"` (`"production_default_changed": false`) because `is_genuine_rt05_ground_truth = false`. *(F1/PR-AUC figures observed during synthetic wiring tests are deliberately omitted from accuracy claims because the fixture is synthetic dev data.)*

---

## 4. Offline Frozen MuRIL CPU Throughput Benchmark (`--local-files-only`)

Because `google/muril-base-cased` weights were cached locally, offline CPU throughput was measured empirically on Apple M4 (`10` cores, `16 GiB` RAM, PyTorch `2.15.0` CPU `torch_num_threads=4`, Transformers `5.26.0`, `max_length=160`, `N=128` multilingual corpus, `5` repeats per batch size):

- **Model Load Time:** `0.7741s` (`dim = 768`, `is_frozen_verified = true`, `license = apache-2.0`)
- **Sequence Truncation at `max_length = 160`:** `16 / 128` (`12.5%`) long synthetic reviews hit truncation (`raw_max_tokens = 286`).
- **RSS Memory Footprint:** `364.70 MiB` before load -> `500.91 MiB` post load -> `1167.27 MiB` peak during inference.

| Batch Size | Repeats | Median Pass Time (128 rec) | p95 Pass Time (s) | Median Batch Latency (ms) | Median Per-Record (ms) | Throughput (rec/s) | Peak RSS After (MiB) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | 5 | `1.9175s` | `2.0849s` | `12.686` | `14.980` | `66.75` | `852.25` |
| `8` | 5 | `1.8215s` | `1.8259s` | `114.338` | `14.231` | **`70.27`** | `910.16` |
| `16` | 5 | `2.9248s` | `3.0317s` | `365.892` | `22.850` | `43.76` | `1015.62` |
| `32` | 5 | `2.9338s` | `3.2031s` | `728.937` | `22.921` | `43.63` | `1167.27` |

**Extrapolated Engineering Cost for `40,000` Records (CPU-only):**
- **Frozen MuRIL Embedding Extraction (`batch_size=8` at `70.27 rec/s`):** ~`569s` (~`9.5 minutes`) on Apple M4 CPU **before** fitting or scoring downstream linear heads — vs **~`34.0s`** (`~1,176 rec/s` classifier inference; `326.2 rec/s` full 10-stage pipeline) for the active **Level 1 TF-IDF + Logistic Regression** default, and keeping `torch`/`transformers` optional so core/CI installs remain lightweight.
- **Promotion Rule:** Level 2 Frozen MuRIL remains **disabled by default (`enabled: false`)** until genuine Round 2 human-annotated evaluation proves a meaningful improvement on held-out multilingual & native-script accuracy sufficient to justify the CPU latency and dependency footprint.
