# Voice-of-Store Engine — Level 2 Handoff Report

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

- **Project:** ZENITH'26 RT-05 — Turning Store Chatter Into Action: The Voice-of-Store Engine
- **Repository:** `Feedback_engine` (`https://github.com/AdhityaSreenivas/Feedback_engine`)
- **Level 1 Frozen Baseline (`main`):** `fe22206` ([LEVEL1_SIGNOFF.md](verification/LEVEL1_SIGNOFF.md))
- **Active Development Branch:** `level2/overnight-build`
- **Model Quality Classification Status:** **`NOT EVALUATED — NO VALID RT-05 LABELS`**
- **Current Recommendation:** **`RETAIN_TFIDF_BASELINE`** (`google/muril-base-cased` remains **`EXPERIMENTAL_CANDIDATE_ONLY`**, opt-in disabled by default)

---

## A. Current Project Status

| Iteration | Branch / Commit | Summary of Completed Work |
|---|---|---|
| Level 1 Frozen Baseline | `main` (`fe22206`) | Frozen 7-stage statistical & rule/ML pipeline (`Polars`/`DuckDB` ingestion, text normalisation, identity-aware exact dedup, `vol=1` safety policy gate with clause negation & quote/denial retention, 3-head TF-IDF + LogisticRegression classifier with chronological Platt calibration, hierarchical Gamma-Poisson + NegBin + max-CUSUM + Besag-Clifford MC + Benjamini-Yekutieli FDR, 5-team routing, ReportLab regional PDF brief). |
| Iteration 1 | `level2/overnight-build` (`b70c7ac`) | Verified frozen Level 1 family construction, statistical checks, and recorded reproducible sign-off in [LEVEL1_SIGNOFF.md](verification/LEVEL1_SIGNOFF.md). |
| Iteration 2 | `level2/overnight-build` (`4532e84`) | Built 7-page operational Streamlit dashboard (`Regional Overview`, `Weekly Action Brief`, `Team Work Queues`, `Safety & Policy Review Centre`, `Issue Investigation & Evidence Drill-Down`, `Store & Issue Trends`, `Regional PDF Export`) over real Level 1 outputs. |
| Iteration 3 | `level2/overnight-build` (`04f5264`) | Hardened routing-config error visibility (`UNASSIGNED (Routing Config Problem)`), dedup `DUPLICATE_CANDIDATE` corroboration warnings, `html.escape` XSS guards, schema hints, 10 business-behavior tests, `AppTest` navigation/local-load verification, 40k synthetic capacity benchmark, and [USER_GUIDE.md](dashboard/USER_GUIDE.md). |
| Iteration 4 | `level2/overnight-build` (`1d75490`) | Implemented lazy, opt-in frozen `google/muril-base-cased` encoder (`FrozenMuRILEncoder`, `mean_pool_hidden_states`), separated `[muril]` optional dependency extra in `pyproject.toml`, added mocked unit suite, and built/ran Apple M4 CPU & MPS benchmark ([benchmark_muril.py](../scripts/benchmark_muril.py)). |
| Iteration 5 | `level2/overnight-build` (this handoff) | Audited annotation readiness (`0` valid RT-05 rows), built leakage-free model comparison harness (`scripts/evaluate_model_candidates.py` & `src/feedback_engine/evaluation/model_comparison.py`), implemented objective promotion decision gate, and authored this handoff document. |

### Demo Mode vs. Real-Data Workflows
- **Demo Mode (`SYNTHETIC_DEV_ONLY`):** Active by default on dashboard launch. Runs the frozen Level 1 pipeline deterministically over synthetic multi-channel fixtures (`239` records across `6` stores covering safety triggers, denials/negations, cross-channel copies, and unverified duplicate candidates) with persistent `SYNTHETIC DEMONSTRATION DATA` notices on every view.
- **Real / Local Evaluation Mode:** Supports uploaded browser bytes (`CSV`, `Parquet`, `NDJSON`) cleanly cleaned after temporary parsing, or local filesystem paths, alongside an existing config directory (`configs/`) and trained `.joblib` artifact. Rejects remote URLs, missing required columns, empty datasets, unknown `store_id`s, missing `.joblib` files, and unmapped taxonomy categories without falling back to dummy numbers.

### Outstanding Dependencies on Organiser Round 2 Data
The repository is currently code-ready and tested on `SYNTHETIC_DEV_ONLY` fixtures, **pending release of Round 2 organiser assets**:
1. Organiser `~40,000`-record multi-channel feedback dataset (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript`).
2. Authoritative `store_master` metadata (`store_id`, `region`, `store_size`, optional `store_format`/`city_tier`).
3. Organiser `~30`-class operational taxonomy and severity encoding (to replace placeholder `PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2` entries in [configs/taxonomy.yaml](../configs/taxonomy.yaml) and team mappings in [configs/department_routing.yaml](../configs/department_routing.yaml)).
4. Genuine human-reviewed RT-05 annotations (`issue_type`, `severity`, `actionable`) — currently **`0` labelled rows** exist in `data/annotations/`.
5. Official `evaluate.py` script (`configs/eval.yaml`: `official_evaluator.evaluate_py_path`).

---

## B. How to Run

### 1. Environment Setup
```bash
cd Feedback_engine
python3.11 -m venv .venv
source .venv/bin/activate

# Core Level 1 pipeline + dev tests (no PyTorch/Transformers required)
pip install -e ".[dev]"

# Optional Level 2 UI dashboard only
pip install -e ".[dashboard]"

# Optional Level 2 MuRIL encoder (without upgrading core packages)
pip install --upgrade-strategy only-if-needed -e ".[muril]"
```

### 2. Launch Dashboard (Demo Mode by Default)
```bash
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py
```
- **Demo Mode:** Starts directly in `Demo Mode (SYNTHETIC_DEV_ONLY)` and caches the pipeline workspace across filter changes.
- **Local / Uploaded Data Mode:** Switch **Operational Data Mode** in the sidebar to `Uploaded / Local Data Mode`, upload `feedback` + `store_master` files (or enter local filesystem paths), set `Config Directory` (`configs`) and `Trained Level 1 Model (.joblib)`, and click **Process & Load Workspace**. Required schemas and troubleshooting steps are detailed in [USER_GUIDE.md](dashboard/USER_GUIDE.md).

### 3. Run MuRIL CPU / MPS Throughput Benchmark
*(Note: set `HF_HUB_DISABLE_XET=1` on initial download if `hf_xet` stalls on `pytorch_model.bin` / `model.safetensors` transfer.)*
```bash
HF_HUB_DISABLE_XET=1 .venv/bin/python scripts/benchmark_muril.py \
  --device cpu \
  --n-records 64 \
  --batch-sizes 1 4 8 16 \
  --repeats 5 \
  --max-length 160
```

### 4. Check Annotation Readiness & Run Model Candidate Comparison
```bash
# 1. Verify whether genuine RT-05 annotations exist (exits 2 cleanly when none exist)
.venv/bin/python scripts/evaluate_model_candidates.py --mode check-data

# 2. Validate end-to-end software execution on SYNTHETIC_DEV_ONLY fixtures (NOT real RT-05 accuracy)
.venv/bin/python scripts/evaluate_model_candidates.py --mode synthetic-software-test

# 3. Real TF-IDF vs Frozen MuRIL evaluation (once genuine human-reviewed RT-05 CSV arrives)
.venv/bin/python scripts/evaluate_model_candidates.py --mode evaluate \
  --annotations-file path/to/rt05_annotations.csv \
  --feedback-file path/to/raw_feedback.parquet \
  --store-master path/to/store_master.csv \
  --json-out outputs/model_comparison_report.json
```

**Accepted Annotation Schemas (Compatible with [README_ANNOTATION_HANDBOOK.md](../data/annotations/README_ANNOTATION_HANDBOOK.md)):**
1. Dual-annotated adjudication format matching [annotation_template.csv](../data/annotations/annotation_template.csv): `record_id`, `source_channel`, `store_id`, `raw_text`, `annotator_1_issue`, `annotator_1_severity`, `annotator_1_actionable`, `annotator_2_issue`, `annotator_2_severity`, `annotator_2_actionable`, `adjudicator_issue`, `adjudicator_severity`, `adjudicator_actionable`, `adjudication_notes`, `needs_adjudication`, `provenance_tag` (joined with `--feedback-file` by `record_id` for `timestamp`, or carrying `timestamp` directly).
2. Resolved flat format: `record_id`, `source_channel`, `store_id`, `timestamp`, `raw_text`, `issue_type`, `severity`, `actionable`, `provenance_tag`.
*(Rows carrying `SYNTHETIC*`, `SENTIMENT*`, `LANGUAGE_ID*`, `LID*`, or `SUPPORT_INTENT*` provenance tags or sentiment labels are rejected automatically in `--mode evaluate`.)*

### 5. Run Full Automated Test Suite
```bash
.venv/bin/pytest -v -ra
```

---

## C. Model Comparison & Efficiency Evidence

### Annotation Availability Audit
Inspecting `data/annotations/`, `data/raw/DATASET_MANIFEST.yaml`, and `src/feedback_engine/annotation/`:
- `data/annotations/annotation_template.csv` contains headers only (`0` labelled rows).
- Public datasets listed in [DATASET_MANIFEST.yaml](../data/raw/DATASET_MANIFEST.yaml) (`L3Cube-HingCorpus/HingLID`, `L3Cube-MahaSent-MD`, `DravidianCodeMix`, `Bitext Customer Support`, `Customer Support on Twitter`) provide language-ID, sentiment, or support-intent labels — **never** RT-05 operational issue taxonomy, severity, or actionability ground truth. `STAR-IL-Corpus` remains `QUARANTINED` due to missing license confirmation.
- Consequently, supervised RT-05 classification accuracy for **both** TF-IDF and MuRIL is explicitly:
  **`NOT EVALUATED — NO VALID RT-05 LABELS`**.

### Measured Hardware Efficiency Benchmarks (`Apple M4`, 10 cores, `16 GiB` RAM)

| Candidate / Mode | Feature & Model Architecture | Classification Quality (Real RT-05) | Measured CPU Inference Speed | Latency / Record | Peak Process RSS | Disk Artifact Size | Default Status |
|---|---|---|---|---|---|---|---|
| **Level 1 Baseline** (`level1_tfidf_logreg`) | Char 3–5 + Word 1–2 TF-IDF + channel/numeric metadata + 3 LogisticRegression heads (`sigmoid` Platt cal) | **Not Evaluated** (`0` real labels; `40k` run was `SYNTHETIC_DEV_ONLY`) | **`31,871 rec/s`** (`1.2551s` inference on 40k synthetic batch; `16.6196s` full L1 7-stage pipeline) | `~0.031 ms` (40k batch) | `832.52 MB` (full 40k pipeline) | `141 KB` (`141,232 B` dev joblib) | **Production Default (`enabled`)** |
| **MuRIL CPU** (`level2_frozen_muril_logreg`) | Frozen `google/muril-base-cased` (`Apache-2.0`, 768-d `attention_mask_mean`) + LogisticRegression heads | **Not Evaluated** (`0` real labels) | **`91.41 rec/s`** best (`batch_size=4`); `67.15` (`bs=1`), `71.28` (`bs=8`), `44.87` (`bs=16`) on 64 multilingual texts (`max_length=160`) | `10.94 ms` (`bs=4` median) | `1013.05 MB` (`2.3321s` cached load) | `97 KB` linear heads + `953 MB` HF cache | **Experimental Opt-In (`enabled: false`)** |
| **MuRIL MPS (Apple GPU, optional)** | Same frozen `google/muril-base-cased` on verified MPS (`max abs diff = 1.19e-07` vs CPU) | **Not Evaluated** (`0` real labels) | **`186.33 rec/s`** (`bs=4`); `110.38` (`bs=1`), `132.96` (`bs=8`), `88.85` (`bs=16`) | `5.37 ms` (`bs=4` median) | `619.36 MB` (`1.4199s` load) | Same (`97 KB` heads + HF cache) | **Optional Accelerator** |

*Note on synthetic validation:* `evaluate_model_candidates.py --mode synthetic-software-test` verified that both TF-IDF and frozen `google/muril-base-cased` train, calibrate strictly on disjoint chronological tails, tune `C` identically on `chrono_val`, and emit complete per-category/confusion/severity/calibration/bootstrap CI metrics across `chrono_test` and `heldout_test` without leakage. Because dev fixtures are synthetic, synthetic F1/AUC figures are intentionally excluded from model selection.

### Adoption Recommendation
- **Decision:** **`RETAIN_TFIDF_BASELINE`**; keep `google/muril-base-cased` as **`EXPERIMENTAL_CANDIDATE_ONLY`**.
- **Justification:** No genuine RT-05 labels exist to establish any accuracy gain or verify `HIGH` severity recall preservation, while unbucketed CPU MuRIL throughput (`91.41 rec/s` optimal vs `31,871 rec/s` for TF-IDF) would take ~7.3 minutes just for `40,000` embeddings on M4 CPU. Promotion to controlled integration requires real Round 2 label evidence passing all criteria in `recommend_model_decision()`.

---

## D. Known Limitations & Technical Risks
1. **Unverified RT-05 Accuracy & Thresholds:** No organiser Round 2 corpus, ~30-class taxonomy, or human-reviewed RT-05 labels are available; `configs/taxonomy.yaml` remains `PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2` and `evaluate.py` is not attached.
2. **Unbucketed Dynamic Padding Throughput Penalty:** In `scripts/benchmark_muril.py`, sorting is preserved (`raw` order), so mixing `12.5%` long reviews (`>160` tokens) with `~24`-token reviews slows `batch_size=16` (`44.87 rec/s`) relative to `batch_size=4` (`91.41 rec/s`). Length-bucketed encoding (restoring input indices) has not been added yet.
3. **macOS `arm64` OpenMP (`libomp`) Coexistence:** On macOS Apple Silicon, PyTorch bundles `torch/lib/libomp.dylib` while LightGBM links Homebrew `/opt/homebrew/opt/libomp/lib/libomp.dylib`. Importing `lightgbm` before multi-threaded `BertModel` CPU forward passes (or running multi-threaded `LGBMClassifier()` after multi-threaded `torch` ops) segfaults unless `torch` initializes first (implemented in `scripts/evaluate_model_candidates.py`), `LGBMClassifier` uses `n_jobs=1`, or models run in separate processes.
4. **Hugging Face Hub `hf_xet` Transfer Stall:** `hf-xet 1.8.0` hung downloading `953 MB` weights on this host unless `HF_HUB_DISABLE_XET=1` was set.
5. **Browser Visual QA & Deferred Modules:** Live Chrome DOM screenshots in Iteration 3 were blocked by host Chrome DevTools remote debugging unavailability (verified instead via `streamlit.testing.v1.AppTest` and headless Uvicorn startup). Level 3 semantic incident association (`src/feedback_engine/dedup/association.py`) and MuRIL fine-tuning remain disabled/unimplemented.

---

## E. Next Development Milestones (Grounded in Current Codebase)
1. **Milestone 1 — Round 2 Schema & Taxonomy Swap:** Replace `configs/taxonomy.yaml` and `configs/department_routing.yaml` with the organiser ~30-class schema and verify zero `UNASSIGNED (Routing Config Problem)` errors in `dashboard/view_models.py` / `evaluation/runner.py`.
2. **Milestone 2 — Pilot Human Annotation & Adjudication:** Label a stratified multi-channel, multi-store pilot set using [annotation_template.csv](../data/annotations/annotation_template.csv) + `load_and_adjudicate_annotations()`, verify Cohen's kappa and `needs_adjudication == 0`, and confirm timestamps are linked.
3. **Milestone 3 — Real Baseline vs. MuRIL Gate:** Run `scripts/evaluate_model_candidates.py --mode evaluate` across chronological and leave-store-out splits; inspect per-category F1 on rare classes, `HIGH` severity recall, `actionability` Brier/ECE calibration, and paired bootstrap CIs before acting on `recommend_model_decision()`.
4. **Milestone 4 — Inference Optimization (Conditional Only on Milestone 3 Pass):** If real RT-05 data justifies MuRIL operationally, add length-sorted micro-batching inside `FrozenMuRILEncoder.encode_with_metadata` (preserving exact output order) and evaluate MPS/INT8/hybrid routing (e.g., MuRIL cascade only for low-confidence or multilingual/short-text slices).
5. **Milestone 5 — Official Evaluator Binding:** Configure `official_evaluator.evaluate_py_path` in `configs/eval.yaml` and verify end-to-end Round 2 scoring.
