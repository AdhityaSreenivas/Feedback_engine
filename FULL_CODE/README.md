> **Start here for RT-05.** The RT-05 submission, its setup, results and demo are in the
> [root README](../README.md). The code is in [`src/feedback_engine/r5/`](src/feedback_engine/r5/README.md),
> the dashboard entry is `r5_app.py`, the detector command is `detect.py`, tests are in
> [`tests/r5/`](tests/r5/README.md), documents in [`docs/r5/`](docs/r5/README.md), settings in
> [`configs/r5/`](configs/r5/README.md), scripts in [`scripts/r5/`](scripts/r5/README.md), and saved results in
> [`experiments/r5/`](experiments/r5/README.md), and hosting in [`deploy/`](deploy/README.md).
> A map for AI reviewers is in [AGENTS.md](AGENTS.md).
>
> **The rest of this file** describes the earlier **pre-R5** Feedback Engine (Level 1/2 system with synthetic
> demo data and the old channel and taxonomy schema), kept for history. Commands below that assume the
> repository root now run from `FULL_CODE/`, with the virtual environment at `../.venv`.

<div align="center">

![Feedback Engine — Voice-of-Store Intelligence Platform](docs/assets/social_preview.png)

# Feedback Engine

**Turning Store Chatter Into Action — The Voice-of-Store Intelligence Platform**

[![CI](https://github.com/AdhityaSreenivas/Feedback_engine/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/AdhityaSreenivas/Feedback_engine/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Streamlit 1.35+](https://img.shields.io/badge/Dashboard-Streamlit_1.35%2B-FF4B4B?logo=streamlit&logoColor=white)

*A multilingual Voice-of-Store intelligence platform turning noisy retail feedback across reviews, app ratings, store-staff chat, and call transcripts into `volume = 1` safety triage alerts, exposure-adjusted anomaly signals, five-team work queues, and 1-page regional action briefs.*

[Quick Start](#installation-and-quick-start) · [Project Description](#project-description) · [Judging Scorecard](#judging-and-verification-scorecard-rt-05) · [How It Works](#how-it-works) · [Methodology](docs/METHODOLOGY.md) · [Dashboard Showcase](#dashboard-showcase) · [Evaluation](#evaluation-and-validation) · [Documentation](docs/PROJECT_OVERVIEW.md)

</div>

---

## Project Description

Multi-format retail networks receive tens of thousands of feedback signals every reporting cycle across four disconnected channels—**public web reviews**, **mobile app ratings**, **internal store-staff chat (`staff_whatsapp`)**, and **call-centre transcripts**—mixed across **English, Hinglish, Hindi, Marathi, and Tamil**, complete with operational shorthand (`frzr`, `chlr`, `wshrm`), typos, emojis, and truncated snippets. Conventional sentiment dashboards fail retail operations in three costly ways: (1) they conflate non-actionable customer venting with diagnosable faults, (2) they rank issues by raw volume—so high-footfall flagship stores drown out sharp outbreaks in smaller express outlets, and (3) they force urgent `volume = 1` physical hazards, undeclared allergens, pest contamination, or staff misconduct to wait behind statistical volume thresholds or get buried in unrouted spreadsheets.

**Feedback Engine** is a PyTorch-free-core, deterministic, and statistically calibrated **Voice-of-Store Intelligence Platform** (`ZENITH'26 RT-05`) that turns noisy 4-channel feedback directly into prioritized operational action while keeping every escalation traceable to immutable source evidence:

- **Zero-Loss Multilingual Normalisation & Identity-Aware Deduplication:** Preserves `raw_text` byte-for-byte while repairing typos/shorthand (`rapidfuzz`), isolating confirmed duplicate re-ingestions (`CONFIRMED_DUPLICATE`) and forwards (`CROSS_CHANNEL_COPY`) from genuine multi-witness corroboration (`INDEPENDENT_IDENTICAL`) and unverified repeat candidates (`DUPLICATE_CANDIDATE`).
- **Parallel `Volume = 1` Policy Guardrail (`guardrail.py`):** Evaluates `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct` independently of ML volume counts with clause-aware directional negation suppression, quoted-denial retention, policy-domain routing overrides, and mandatory `UNVERIFIED` human-triage hold.
- **Separated Three-Head Operational ML + Chronological Calibration (`classifier.py`):** Predicts `issue_type`, operational `pred_severity`, and `P(actionable)` independently using Char `3–5` + Word `1–2` TF-IDF + metadata scalars calibrated strictly on a chronological `20%` training tail (`sigmoid`), while keeping frozen `google/muril-base-cased` strictly opt-in behind identical leakage-free split harnesses.
- **Exposure-Normalized Multi-Detector Surveillance (`anomaly/`):** Evaluates the complete pre-defined `store × category` hypothesis grid over a 14-day horizon using hierarchical Empirical Bayes Gamma–Poisson baselines (`store_size`/exposure weighted + weekday adjusted + 3-day guard band), exact Negative Binomial predictive burst tails, Poisson LLR-CUSUM drift detection, adaptive Besag–Clifford (`h = 25`) sequential Monte Carlo calibration, and Benjamini–Yekutieli FDR control (`q_BY <= 0.05`).
- **Closed-Loop Five-Team Operations Control Room & Print-Ready Briefs:** Dispatches deterministic queues to `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, and `HR` across a 7-page Streamlit UI and 1:1 reconciled 1-page ReportLab regional PDF briefs—verified across **`136/136` passing tests** (`90%` branch coverage; clean PyTorch-free `[dev,dashboard]` install `129 passed, 7 skipped`), **`22.47s` median** uninstrumented `40k × 25 × 30` CPU scoring at `fac0c63` (**`1,779.94 rec/s`**; Gate 3 scaling matrix `21.83s`–`27.15s`), and **`22.46B`** Monte Carlo calibration draws under Gate 2, while keeping human safety validation explicitly **`BLOCKED_PENDING_HUMAN_REVIEW`** and real Round 2 `RT-05` classifier accuracy explicitly **`NOT EVALUATED — NO VALID RT-05 LABELS`** until official organiser labels arrive.

| Project Attribute | Verified Details |
|---|---|
| **Project Category** | Retail Operational Intelligence / Multilingual NLP & Statistical Monitoring (`ZENITH'26 RT-05`) |
| **Application Type** | Batch CLI Pipeline + Local Operations Control Room (`Streamlit`) + Regional Brief Generator (`ReportLab`) |
| **Language / Package** | Python `>= 3.11` (`feedback-engine` v`0.1.0` in `pyproject.toml`, local PyTorch-free core + `[muril]` opt-in) |
| **Release Classification (`validation-sprint-post-build`)** | **Engineering Gates & Mock Cutover Rehearsal: `PASS`** · **Statistical Calibration: `CONDITIONAL PASS`** · **Human Guardrail Review: `BLOCKED_PENDING_HUMAN_REVIEW`** · **Real RT-05 Accuracy: `NOT EVALUATED — NO VALID RT-05 LABELS`** |
| **Verified Software & Scale Baselines** | **`136 / 136`** `[muril]` tests passing (`90%` combined branch coverage across `5,150` stmts / `1,684` branches); **`129 passed, 7 skipped`** clean `[dev,dashboard]` install; **`22.47s` median** uninstrumented `40,000 × 25 × 30` scoring on `fac0c63` (**`1,779.94 rec/s`**, `1,222.59 MiB` RSS); **`22.46B`** statistical calibration MC draws; `pip-audit` `0` known external CVEs |
| **Real Organiser Evaluation Status** | **`NOT EVALUATED — NO VALID RT-05 LABELS`** — awaiting organiser Round 2 `~40k` corpus, `~30`-class taxonomy, human labels (`0` rows today), and `evaluate.py` (isolated mock 28-class config-only swap verified via `scripts/rehearse_round2_cutover.py`) |

---

## Judging and Verification Scorecard (`RT-05`)

Every row below maps core `RT-05` engineering requirements directly to implemented modules, measured repository artifacts, and explicit verification boundaries:

| Evaluation Dimension | Engineered Implementation | Verified Evidence (`SYNTHETIC_*` / Code Audits) | Deep-Dive Artifact | Boundary / Remaining Work |
|---|---|---|---|---|
| **Multilingual & Noisy 4-Channel Ingestion** | Immutable `raw_text`, NFKC, shorthand (`frzr`/`chlr`), emojis, typo repair (`rapidfuzz >= 88`), 50 MiB / 100k fail-closed caps | `363` demo + `40k` scale inputs accepted (`0` silent drops); tz-aware timestamps canonicalized | [`cleaner.py`](src/feedback_engine/normalisation/cleaner.py), [`loader.py`](src/feedback_engine/ingestion/loader.py) | Unseen Round 2 regional slang tested upon organiser release |
| **Cross-Channel Dedup & Corroboration Integrity** | 72h identity-aware exact/copy graph separating `CONFIRMED_DUPLICATE` / `CROSS_CHANNEL_COPY` / `INDEPENDENT_IDENTICAL` / `DUPLICATE_CANDIDATE` | `5/5` dedup semantics enforced end-to-end; UI warns explicitly on anonymous candidates | [`exact.py`](src/feedback_engine/dedup/exact.py), [`DATA_FLOW.md`](docs/architecture/DATA_FLOW.md) | Semantic clustering (`association.py`) stays disabled stub (`L3`) |
| **`Volume = 1` Safety & Compliance Guardrail** | Parallel clause-aware Gate v2 over `physical_safety`, `allergens`, `hygiene`, `staff_misconduct`; always `UNVERIFIED` | **Gate 1:** Frozen 56 (`F1=1.00`), Dev 22 (`F1=1.00`), Set 3 (`P=0.875, R=1.00`); **128-case two-reviewer blinded packet** (`55/55` TP routing; 7 root causes traced unmerged) | [`POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](docs/verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md), [`POLICY_GUARDRAIL_V2.md`](docs/verification/POLICY_GUARDRAIL_V2.md) | `0` human annotations completed yet (`BLOCKED_PENDING_HUMAN_REVIEW`; CLI `evaluate_policy_guardrail_human_review.py` exits `2`) |
| **Classification Without Sentiment Conflation** | Char `3–5` + Word `1–2` TF-IDF + 7 metadata scalars -> 3 chronological Platt-calibrated heads; opt-in `FrozenMuRILEncoder` | Sentiment labels blocked (`validate_not_sentiment_label`); leakage audit verified (`0` cross-split copies); MuRIL `70.27–91.41` CPU rec/s | [`MODEL_READINESS.md`](docs/verification/MODEL_READINESS.md), [`LEVEL2_HANDOFF.md`](docs/LEVEL2_HANDOFF.md) | **Zero real RT-05 labels** (`RETAIN_TFIDF_BASELINE`) |
| **Exposure-Normalised Anomaly & Drift Control** | Complete a priori `S × K` grid; hierarchical EB Gamma–Poisson (`3d` guard) + NegBin burst + Poisson CUSUM + Besag–Clifford MC + BY FDR | **Gate 2 (`CONDITIONAL PASS`, `22.46B` MC sims):** `0.0020–0.0190` GP null FWER & `0.0025–0.0203` GP mixed FDR at **`q_BY <= 0.05`** (`HIGH` 5% BY FDR explicitly separated from `0.05–0.15` screening + `validate_historical_baseline()` dispersion warnings; `8/8` scenarios pass) | [`STATISTICAL_CALIBRATION_AUDIT.md`](docs/verification/STATISTICAL_CALIBRATION_AUDIT.md), [`STATISTICAL_VALIDATION_V2.md`](docs/verification/STATISTICAL_VALIDATION_V2.md) | Extra-Poisson daily dispersion (`pearson_dispersion >= 1.25` / `VMR >= 1.25`) invalidates conditional-Poisson bounds; fixed 14d horizon FDR |
| **Production Batch Speed & Memory Headroom** | Pre-compiled rule prefilters, bounded fuzzy cache (`5.4x` lossless guardrail opt), Polars/NumPy vectorized pipeline | **Gate 3 (`PASS`, M4 CPU, zero tracing):** **`22.4727s` median (`1,779.94 rec/s`, `1,222.59 MiB` RSS)** on `fac0c63` (`40k × 25 × 30`); historical scaling matrix `21.83s` (`750` hyp.) to `27.15s` (`40k × 40 × 30`, `1,200` hyp.) | [`FINAL_40K_PERFORMANCE.md`](docs/verification/FINAL_40K_PERFORMANCE.md), [`POST_BUILD_VALIDATION_SPRINT.md`](docs/verification/POST_BUILD_VALIDATION_SPRINT.md) | Measured on `16 GiB` M4 (`SYNTHETIC_DEV_ONLY`); scaling >100k needs batching |
| **Operational Control Room & Executive PDFs** | 7-page Streamlit app + 5 deterministic functional queues + shared `build_regional_summary()` ReportLab PDF & CSV exports | `136/136` `[muril]` / `129 passed, 7 skipped` clean tests incl. `AppTest`; 1:1 count/trend/`NEW_THIS_WEEK` agreement across UI/CSV/PDF (`South` & `West`) | [`DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md), [`USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) | Single-operator/local VPC scope (no multi-user RBAC) |

### Key Architectural Trade-Offs (And Why Alternatives Were Rejected)

- **Calibrated Sparse TF-IDF Default vs. Always-On Transformers:** Char/Word TF-IDF + Logistic Regression with strict chronological Platt calibration (`sigmoid`) runs on CPU in `~3.26s` scoring (`40k` records) with zero PyTorch dependency in CI or runtime, while frozen `google/muril-base-cased` (`~9.5 min` estimated CPU extraction at `40k`) stays gated behind `level2_muril.enabled: false` until real RT-05 labels justify neural overhead.
- **Exact Identity-Aware Deduplication vs. Lossy Deletion or Loose Near-Dedup:** Deleting duplicate texts erases corroboration, while fuzzy MinHash merging can collapse truncated short complaints (`"cold"`/`"bad"`). Keeping every `RawRecord` intact and separating `CONFIRMED_DUPLICATE` / `CROSS_CHANNEL_COPY` from `INDEPENDENT_IDENTICAL` and `DUPLICATE_CANDIDATE` preserves witness proof cleanly.
- **Conjugate Gamma–Poisson + NegBin + CUSUM + BY FDR vs. Raw Volume or Plug-In Z-Scores:** Raw complaint volume systematically blinds small express stores (`450 sq ft` vs `10,000 sq ft` flagships), and plug-in Poisson tails over-fire on low-rate cold-start stores. Hierarchical empirical Bayes pooling, exact `scipy.stats.nbinom.sf` predictive tails, Poisson LLR-CUSUM, Besag–Clifford (`h=25`) sequential MC, and Benjamini–Yekutieli FDR handle unequal exposure, sudden spikes, gradual drifts, and arbitrary cross-category dependence together.
- **Parallel Deterministic Policy Gate (`vol = 1`) vs. Pure Statistical or ML Severity Thresholds:** Acute electrical hazards, allergen omissions, pest contamination, or misconduct must immediately trigger `HIGH_SAFETY_REVIEW` (`UNVERIFIED`, immutable ML `pred_issue`) even at count `1`, decoupled from statistical sample-size gates.

---

## Table of Contents

- [Project Description](#project-description)
- [Judging and Verification Scorecard (`RT-05`)](#judging-and-verification-scorecard-rt-05)
- [Problem](#the-problem)
- [Solution](#the-solution)
- [How It Works](#how-it-works)
- [Architecture and Engineering Depth](#architecture-and-engineering-depth)
- [Key Capabilities](#key-capabilities)
- [Dashboard Showcase](#dashboard-showcase)
- [Technology Stack](#technology-stack)
- [Installation and Quick Start](#installation-and-quick-start)
- [Demonstration Guide](#demonstration-guide)
- [Evaluation and Validation](#evaluation-and-validation)
- [Repository Structure](#repository-structure)
- [Limitations and Roadmap](#limitations-and-roadmap)
- [Security and Privacy](#security-and-privacy)
- [Documentation Navigation](#documentation-navigation)
- [Contributing and Citations](#contributing-acknowledgements-and-citation)

---

## The Problem

Retail networks generate feedback every hour across four distinct channels—public web reviews, mobile app ratings, internal store-staff chat (`staff_whatsapp`), and call-centre transcripts—spanning English, Hinglish, Hindi, Marathi, Tamil, abbreviations, typos, emojis, and truncated snippets.

Reading messages one by one fails to reveal collective operational dynamics:
- **Fragmented signals hide emerging failures:** One Tamil app review noticing melted ice cream, one English web review complaining about warm milk, and one Hinglish staff message (`"frzr #2 garam ho rha h"`) all point to the same emerging cold-chain failure—yet sit invisibly inside separate spreadsheets.
- **Raw counts penalise large stores and blind small ones:** A `10,000 sq ft` flagship store naturally collects far more daily comments than a `450 sq ft` express store. Ranking issues by raw volume buries acute small-outlet outbreaks while drowning flagship teams in routine chatter.
- **Sentiment is not operational diagnosis:** *"Worst shopping trip ever!"* carries high negative sentiment but almost zero actionable operational guidance, whereas *"UPI QR failed twice on counter 1"* points cleanly to `Billing_POS_Failure` (`Digital` queue).
- **Volume thresholds fail safety hazards:** An exposed live electrical wire, allergen cross-contamination, or staff misconduct must surface immediately at `volume = 1`, without waiting for statistical burst significance.

---

## The Solution

Feedback Engine reads raw four-channel feedback, preserves original text byte-for-byte, removes confirmed duplicates while keeping corroboration provenance intact, flags safety hazards independently at `volume = 1`, classifies **issue category**, **severity**, and **actionability** separately, detects emerging store-level anomalies relative to historical exposure, routes prioritized queues to five owning departments, and exports 1-page weekly regional PDF briefs.

### What Makes Feedback Engine Different?

1. **Classification ≠ Sentiment Polarity:** Predicts domain issue type, operational severity (`pred_severity`), and `P(actionable)` independently—sentiment corpora are explicitly blocked as RT-05 labels.
2. **One Angry Review ≠ Systemic Anomaly:** Isolated sub-threshold operational feedback sits cleanly on `WATCHLIST` or `SUPPRESSED` rather than triggering store-wide `OPERATIONAL_ESCALATION`.
3. **Exposure-Normalised Surveillance:** Store size (`w_s = E_s / mean(E)`) and normalized weekday patterns (`gamma_d`) calibrate expected feedback volume before scoring spikes or slow CUSUM drifts.
4. **Independent Safety Gate (`volume = 1`):** Physical safety, allergen, hygiene, and misconduct rules trigger `HIGH_SAFETY_REVIEW` at count `1` with clause-aware negation suppression and quoted-denial retention.
5. **Automated Output ≠ Confirmation:** All safety triggers start as `VerificationStatus.UNVERIFIED` until reviewed; unresolved anonymous duplicate repeats (`DUPLICATE_CANDIDATE`) are visibly separated from verified independent reports.
6. **End-to-End Provenance:** Every escalation links directly back to immutable `supporting_record_ids`, `raw_text`, `norm_text`, classifier confidence, dedup status, and `q_BY` / `CUSUM` statistics.

---

## How It Works

Feedback Engine executes a seven-stage deterministic and statistically calibrated pipeline across validated records:

```mermaid
flowchart TD
    A["4-Channel Feedback & Store Master\n(CSV, Parquet, NDJSON)"] --> B["Stage 1A: Validation & Ingestion\n(loader.py + security.py)"]
    B --> C["Stage 1B: Normalisation\n(cleaner.py: NFKC, Shorthand, Fuzzy Repair)"]
    C --> D["Stage 1C: Identity-Aware Exact Dedup\n(exact.py: 72h Copy & Reporter Tracking)"]
    C --> E["Stage 2: Parallel Policy Guardrail\n(guardrail.py: Vol=1 Safety Override)"]
    C --> F["Stage 3: 3-Head Baseline Classifier\n(classifier.py: Issue, Pred Severity, Actionability)"]
    D --> G["Stages 4-5: Statistical Anomaly Engine\n(Gamma-Poisson, NegBin, CUSUM, Besag-Clifford MC, BY FDR)"]
    F --> G
    E --> H["Stage 6: 4-Way Disposition & 5-Team Routing\n(escalation.py + dispatcher.py)"]
    G --> H
    D --> H
    F --> H
    H --> I["Operational Control Room\n(Streamlit App: 7 Interactive Views)"]
    H --> J["Stage 7: 1-Page Regional Briefs\n(regional_brief.py: ReportLab PDF)"]
```

1. **Ingestion & Validation ([`loader.py`](src/feedback_engine/ingestion/loader.py), [`security.py`](src/feedback_engine/security.py)):** Enforces file limits (`50 MiB`, `100,000` rows), coerces channel aliases, normalizes mixed timezones to naive UTC, and persists immutable `raw_text` into Parquet/DuckDB with explicit schemas.
2. **Normalisation ([`cleaner.py`](src/feedback_engine/normalisation/cleaner.py)):** Keeps `raw_text` untouched while building `norm_text` via NFKC normalization, call boilerplate stripping, WhatsApp shorthand expansion, emoji tokens, RapidFuzz (`>= 88`) domain typo repair, and script/code-mix detection.
3. **Identity-Aware Exact Deduplication ([`exact.py`](src/feedback_engine/dedup/exact.py)):** Collapses confirmed re-ingestions (`CONFIRMED_DUPLICATE`) and explicit copies (`CROSS_CHANNEL_COPY`) while keeping independent distinct users (`INDEPENDENT_IDENTICAL`) and retaining unverified same-channel repeats conservatively (`DUPLICATE_CANDIDATE`).
4. **Parallel Safety Policy Guardrail ([`guardrail.py`](src/feedback_engine/policy/guardrail.py)):** Evaluates physical safety, allergens, hygiene, and staff misconduct independently at `volume = 1`, handling single-clause negation vs. quoted staff denials without overwriting classifier `pred_severity`.
5. **Three-Head ML Classifier ([`classifier.py`](src/feedback_engine/models/classifier.py)):** Scores Char `3–5` + Word `1–2` TF-IDF + metadata features with chronological Platt-calibrated heads for `issue_type`, `pred_severity`, and `P(actionable)`. Opt-in frozen `google/muril-base-cased` sits alongside as a gated Level 2 evaluation candidate.
6. **Exposure-Aware Anomaly Detection ([`anomaly/`](src/feedback_engine/anomaly/)):** Evaluates the complete pre-defined `store_master × taxonomy` family across a fixed 14-day reporting horizon using hierarchical Gamma–Poisson baselines, rolling Negative Binomial burst tails, Poisson LLR CUSUM, Besag–Clifford sequential Monte Carlo calibration, Bonferroni combination, and Benjamini–Yekutieli (BY) FDR control.
7. **Disposition, 5-Team Routing & Reporting ([`escalation.py`](src/feedback_engine/routing/escalation.py), [`regional_brief.py`](src/feedback_engine/reporting/regional_brief.py), [`app.py`](src/feedback_engine/dashboard/app.py)):** Assigns `HIGH_SAFETY_REVIEW`, `OPERATIONAL_ESCALATION`, `WATCHLIST`, or `SUPPRESSED`; routes deterministically to `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, or `HR`; and renders both interactive dashboard views and 1-page landscape PDF briefs.

<details>
<summary><strong>Technical Component & Contract Diagram (for Engineers and Architects)</strong></summary>

```mermaid
flowchart LR
    RAW["RawRecord + StoreMasterRecord\n(contracts/schemas.py)"] --> NORM["NormalizedRecord\n(norm_text, cues, is_truncated)"]
    NORM --> DED["DeduplicationResult\n(eligible_for_counting, dedup_status)"]
    NORM --> POL["PolicyAlert\n(policy_flag, final_severity=HIGH, UNVERIFIED)"]
    NORM --> FEAT["Level1FeaturePipeline\n(Char 3-5, Word 1-2, Channel, 7 Meta Scalars)"]
    FEAT --> PRED["PredictionOutput\n(pred_issue, pred_severity, actionability_prob)"]
    PRED --> WARM["Warmup Filter\n(action_prob >= 0.65 & issue_conf >= 0.35)"]
    DED --> WARM
    WARM --> BASE["GammaPosterior\n(alpha_post, beta_post, w_s, gamma_d)"]
    BASE --> SIG["AnomalySignal\n(burst_horizon_p, cusum_p, p_comb, q_BY)"]
    SIG --> ESC["EscalationItem\n(4-way Disposition + 5 Owning Functions)"]
    POL --> ESC
    ESC --> DASH["DashboardWorkspace -> FilteredView"]
    ESC --> PDF["ReportLab 1-Page Regional PDF"]
```

</details>

---

## Architecture and Engineering Depth

### Ingestion, Normalisation & Identity-Aware Deduplication
- **Fail-Closed Parsing:** [`read_tabular_file`](src/feedback_engine/ingestion/loader.py) enforces `50 MiB` byte size and `100,000` row caps prior to loading CSV (`try_parse_dates=False`), Parquet (lazy row scan), or NDJSON, preventing silent truncation. Mixed UTC `Z` / offset timestamps convert cleanly to naive UTC (`validate_raw_records`).
- **Dedup Without Corroboration Loss:** Simply deleting identical strings erases real multi-customer incidents. [`deduplicate_exact`](src/feedback_engine/dedup/exact.py) separates verified duplicate ingestion keys (`CONFIRMED_DUPLICATE`) and explicit copies (`CROSS_CHANNEL_COPY`) from verified distinct reporters (`INDEPENDENT_IDENTICAL`) and unverified anonymous repeats (`DUPLICATE_CANDIDATE`).

### Parallel Policy Guardrails & Three-Head ML Classifier
- **Safety Policy Gate:** Driven by [`configs/safety_lexicons.yaml`](configs/safety_lexicons.yaml), [`evaluate_policy_guardrail`](src/feedback_engine/policy/guardrail.py) splits clauses around punctuation and contrastive markers (`but`, `yet`, `par`, `lekin`, `aana`, `pan`) so genuine clean praise (*"no expired items"*) suppresses alerts while multi-clause reports or quoted denials (*"staff claimed no allergen risk, par..."*) escalate at `vol = 1`.
- **Separate Baseline Heads & Calibration:** [`Level1ClassifierBundle`](src/feedback_engine/models/classifier.py) fits Char `3–5` + Word `1–2` TF-IDF + metadata ([`tfidf_features.py`](src/feedback_engine/features/tfidf_features.py)) into three independent `LogisticRegression` (or optional `LGBMClassifier`) models. Platt scaling (`sigmoid`, `allow_isotonic: false`) calibrates strictly on a chronological `20%` training tail via `_choose_chronological_cut()` rather than random CV.
- **Optional MuRIL Candidate (`google/muril-base-cased`):** [`FrozenMuRILEncoder`](src/feedback_engine/features/muril_encoder.py) is lazy-imported, frozen, CPU-first, hardcoded to `trust_remote_code=False`, and disabled by default (`level2_muril.enabled: false`).

### Exposure-Aware Statistical Surveillance (`src/feedback_engine/anomaly/`)
Because store customer traffic varies by >20x across formats (`express` vs. `flagship`), the statistical layer evaluates feedback relative to historical baseline expectations across the full pre-defined hypothesis family $\mathcal{H} = S_{\text{master}} \times \mathcal{I}_{\text{taxonomy}}$ (`M` pairs fixed in [`runner.py`](src/feedback_engine/evaluation/runner.py) before observing horizon data):
- **Conjugate Gamma–Poisson Baseline ([`baseline.py`](src/feedback_engine/anomaly/baseline.py)):** Normalized store exposure proxy $w_s = E_s / \bar{E}$ (`store_size`) and clipped normalized weekday factors $\gamma_d$ combine with hierarchical empirical Bayes method-of-moments priors (`region_format` → `store_format` → `global`) separated from the horizon by `guard_band_days = 3`.
- **Negative Binomial Posterior Predictive Bursts ([`detectors.py`](src/feedback_engine/anomaly/detectors.py)):** Rather than overconfident plug-in Poisson bounds on small stores, rolling windows $W \in [2, 3]$ integrate Gamma rate uncertainty via $Y_W \sim \text{NegBin}(r = \alpha_{s,i},\, p = \beta_{s,i}/(\beta_{s,i} + E_W))$.
- **Poisson LLR CUSUM & Besag–Clifford Monte Carlo ([`multiple_testing.py`](src/feedback_engine/anomaly/multiple_testing.py)):** Daily Poisson CUSUM ($\kappa = 3.5$, $\mu_{0,\min} = 0.005$) detects multi-day gradual drift alongside sudden spikes. Horizon max-CUSUM p-values calibrate via Besag–Clifford (`h = 25`) sequential stopping with adaptive budget scaled to $2 \lceil 2 M H_M / \alpha \rceil$, combined safely with rolling bursts via $p_{\text{comb}} = \min(1, 2 \min(p_{\text{cusum}}, p_{\text{burst\_h}}))$ and adjusted via Benjamini–Yekutieli (BY) FDR **per fixed 14-day reporting horizon**.

### Five-Team Routing ([`configs/department_routing.yaml`](configs/department_routing.yaml))
Every operational category maps deterministically to `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, or `HR` with tiered SLA targets in [`escalation.py`](src/feedback_engine/routing/escalation.py) and [`dispatcher.py`](src/feedback_engine/routing/dispatcher.py). Unmapped categories fail validation in runner entry and trigger explicit `UNASSIGNED (Routing Config Problem)` alerts in the dashboard.

For mathematical details and derivations, see [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md).

---

## Key Capabilities

| Capability | Status | Details & Evidence |
|---|---|---|
| **Multi-Channel Ingestion & Validation** | Implemented | `online_review`, `app_rating`, `staff_whatsapp`, `call_transcript` from CSV/Parquet/NDJSON ([`loader.py`](src/feedback_engine/ingestion/loader.py)) |
| **Multilingual & Noisy Text Normalisation** | Implemented | EN, Hinglish, Hindi, Marathi, Tamil cues, shorthand, emojis, typo repair ([`cleaner.py`](src/feedback_engine/normalisation/cleaner.py)) |
| **Identity-Aware Deduplication** | Implemented | Distinguishes confirmed duplicates/copies, distinct identical users, and anonymous candidates ([`exact.py`](src/feedback_engine/dedup/exact.py)) |
| **Independent `Vol=1` Safety Policy Gate** | Implemented | Physical safety, allergens, hygiene, misconduct with negation & quoted-denial handling ([`guardrail.py`](src/feedback_engine/policy/guardrail.py)) |
| **Separate Issue / Severity / Actionability ML** | Implemented | Char/Word TF-IDF + LogisticRegression/LightGBM + chronological Platt calibration ([`classifier.py`](src/feedback_engine/models/classifier.py)) |
| **Exposure-Normalised Anomaly & Drift Engine** | Implemented | Gamma–Poisson, NegBin, Poisson CUSUM, Besag–Clifford MC, BY FDR over `|S| x |I|` ([`anomaly/`](src/feedback_engine/anomaly/)) |
| **Five-Team Work Queues & Evidence Drill-Down** | Implemented | Deterministic routing (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`) & provenance view ([`view_models.py`](src/feedback_engine/dashboard/view_models.py)) |
| **7-View Streamlit Control Room & PDF Briefs** | Implemented | Cached Demo Mode + session-isolated local/upload mode + ReportLab PDF export ([`app.py`](src/feedback_engine/dashboard/app.py), [`regional_brief.py`](src/feedback_engine/reporting/regional_brief.py)) |
| **Round 2 Validator & Dual-Review Annotation** | Implemented | Non-destructive schema audit, dual-annotator kappa, adjudication gate, leakage-free splits ([`workflow.py`](src/feedback_engine/annotation/workflow.py), [`readiness.py`](src/feedback_engine/ingestion/readiness.py)) |
| **Frozen `google/muril-base-cased` Encoder** | Experimental Opt-In | Optional `[muril]` extra; disabled by default pending real RT-05 evaluation ([`muril_encoder.py`](src/feedback_engine/features/muril_encoder.py)) |
| **Semantic Incident Clustering (`multilingual-e5-small`)** | Planned / Disabled Stub | Raises `RuntimeError` until Levels 1–2 validate on Round 2 data ([`association.py`](src/feedback_engine/dedup/association.py)) |
| **Real RT-05 Accuracy & Official `evaluate.py`** | Blocked (External Data Pending) | Awaiting organiser Round 2 `~40k` corpus, `~30`-class taxonomy, human labels, and official evaluator |

---

## Dashboard Showcase

The **Voice-of-Store Operations Control Room** ([`src/feedback_engine/dashboard/app.py`](src/feedback_engine/dashboard/app.py)) presents pipeline outputs without fabricating numbers across seven interactive pages, driven globally by sidebar filters (`Date Window`, `Region`, `Store`, `Owning Team`, `Issue Category`, `Disposition`, `Channel`, `Search`):

| Dashboard Page | Operational Purpose & Grounded Outputs |
|---|---|
| **1. Regional Overview** | KPI strip, 5-team escalation breakdown, exposure-normalized top emerging issues, baseline pre-horizon deviance, and guarded Week-over-Week comparisons (shown only when >=10 days span two non-empty 7d slices). |
| **2. Weekly Action Brief** | Unified priority feed explicitly tagging **Policy Guardrail (`vol=1`)** vs. **Statistical Anomaly (`Gamma-Poisson + CUSUM + NegBin + BY`)** vs. **Watchlist**, plus formula-safe CSV export. |
| **3. Team Work Queues** | Actionable SLA-sorted queues for `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, and `HR`, with red-flagged **`UNASSIGNED (Routing Config Problem)`** alert banners if any mapping is missing. |
| **4. Safety & Policy Review Centre** | Immediate human-triage view for `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct` triggers (`UNVERIFIED` until human inspection), displaying matched evidence spans & quoted/denial context. |
| **5. Issue Investigation & Evidence Drill-Down** | Side-by-side `raw_text`, `norm_text`, channel, classifier probabilities, `dedup_status` (explicit warning on `DUPLICATE_CANDIDATE`), and full statistical evidence (`q_BY`, `cusum_max_stat`, burst `p`). |
| **6. Store & Issue Trends** | Store rankings normalized by exposure weight `w_s`, daily emerging timelines, and complete store × category anomaly tables. |
| **7. Regional PDF Export** | Selects Region + Reporting Period End and downloads the 1-page landscape brief rendered directly by [`build_regional_summary()`](src/feedback_engine/reporting/regional_brief.py) and [`export_regional_brief_pdf()`](src/feedback_engine/reporting/regional_brief.py). |

> **Verification & Visual Capture Note:** Live UI views and all seven control-room pages were verified via headless `streamlit.testing.v1.AppTest` ([`tests/test_dashboard.py`](tests/test_dashboard.py), [`tests/test_security_privacy.py`](tests/test_security_privacy.py) within the `136`-test suite) and live Chrome DevTools inspection (`outputs/demo/`, `363`-record bundle), confirming matching KPIs (`363 / 8 / 108 / 2 / 42 / 35`), safety `UNVERIFIED` badges, and 1:1 PDF export reconciliation. See [`docs/dashboard/USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) and [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) for details.

---

## Technology Stack

Selected directly from [`pyproject.toml`](pyproject.toml) and verified repository imports:

| Responsibility | Package(s) | Engineering Rationale |
|---|---|---|
| **Language** | Python `>= 3.11` | Native `tomllib`, modern typing, fast `ast`/ISO datetime handling |
| **Data Ingestion & Storage** | `polars`, `duckdb`, `pyarrow` | Fast zero-copy columnar reads (`CSV`/`Parquet`/`NDJSON`) and embedded local SQL analytics |
| **Data Contracts & Config** | `pydantic`, `pyyaml` | Strict schema boundaries between stages and `yaml.safe_load` configuration |
| **Text Processing** | `rapidfuzz` | Bounded fuzzy typo repair and safety lexicon matching across noisy retail tokens |
| **Machine Learning** | `scikit-learn`, `lightgbm`, `scipy` | Fast sparse Char/Word TF-IDF + LogisticRegression/LightGBM + chronological calibration (`CalibratedClassifierCV`) |
| **Statistical Surveillance** | `numpy`, `scipy` | Exact Negative Binomial survival (`nbinom.sf`), vectorized Gamma–Poisson CUSUM MC, Benjamini–Yekutieli FDR |
| **Operations UI** | `streamlit` (`[dashboard]`, `altair`, `pandas`) | Single-operator interactive control room without heavy frontend boilerplate |
| **Reporting** | `reportlab` | Deterministic 1-page landscape PDF briefs with XML-escaped tables |
| **Testing & CI** | `pytest`, `pytest-cov`, GitHub Actions | Branch-coverage tracking and isolated PyTorch-free CI checks |
| **Optional Multilingual Encoder** | `transformers`, `torch` (`[muril]`) | Strictly opt-in frozen `google/muril-base-cased` candidate for Round 2 A/B benchmarking |

---

## Installation and Quick Start

Core installation (`Level 1` + tests + dashboard) requires **zero PyTorch or Transformer weights** and uses isolated per-repo virtual environments (`.venv`).

### 1. Prerequisites & Clone

```bash
# Python >= 3.11 and Git required
git clone https://github.com/AdhityaSreenivas/Feedback_engine.git
cd Feedback_engine
```

### 2. Automated Non-Destructive Setup (macOS / Linux)

```bash
# Default: creates .venv cleanly and installs core pipeline + pytest + Streamlit dashboard (no torch)
make setup

# Smallest footprint: core Level 1 pipeline + pytest only (no Streamlit, no torch)
make setup-core

# Optional: also install PyTorch + Transformers for MuRIL evaluation & benchmarks
make setup-muril
```

<details>
<summary><strong>Manual Setup Equivalent (macOS / Linux venv activation)</strong></summary>

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip

# Core + tests + dashboard (without torch/transformers)
pip install -e ".[dev,dashboard]"

# Optional MuRIL runtime only when benchmarking google/muril-base-cased
pip install --upgrade-strategy only-if-needed -e ".[muril]"
```

</details>

### 3. Run Pipeline, Launch Dashboard & Run Tests

```bash
# Run deterministic end-to-end synthetic demo + PDF briefs (outputs/demo/)
make demo

# Launch Voice-of-Store Operations Control Room (starts in Demo Mode by default)
make dashboard
# Direct command: .venv/bin/streamlit run src/feedback_engine/dashboard/app.py

# Run test suite (MuRIL torch unit tests skip cleanly if [muril] is omitted)
make test

# Run tests with coverage
make test-cov
```

Direct CLI scoring on external datasets once trained artifacts exist:

```bash
.venv/bin/python scripts/run_level1.py --mode dataset \
  --feedback-file path/to/feedback.parquet \
  --store-master path/to/store_master.csv \
  --model-artifact path/to/trained_level1.joblib \
  --output-dir outputs/run_dataset
```

---

## Demonstration Guide

> **Synthetic Demonstration Notice:** All records produced by `make demo` carry provenance **`SYNTHETIC_DEMO_ONLY`** (`seed=42`). They exist exclusively for reproducible engineering validation and dashboard walkthroughs—they do **not** represent organiser Round 2 feedback or real-world classifier accuracy.

1. Run `make demo && make validate-data` to generate **`363` synthetic records** across `8` stores (`4` channels, `EN`/`Hinglish`/`HI`/`MR`/`TA`, noise & truncation), train `demo_level1_model.joblib`, run the Level 1 pipeline, verify Round 2 readiness (`READY_FOR_PIPELINE`), and export 1-page PDF briefs for `South` (`4,658 B`) and `West` (`4,548 B`) with explicit `SYNTHETIC_DEMO_ONLY` warning banners.
2. Launch `make dashboard`, switch to **`Uploaded / Local Data Mode` -> `Local Filesystem Paths`**, explicitly select **`demo_level1_model.joblib`** (especially if another `.joblib` exists locally), and load `outputs/demo/demo_feedback.parquet` + `outputs/demo/demo_store_master.csv` to explore:
   - **Planted safety triggers (`vol = 1`, `UNVERIFIED`):** exposed live wire spark (`DEMO-REC-0352` at `DEMO-ST-02`, ML `Cold_Chain_Failure` overridden to `Store Ops`), quoted-denial peanut allergen (`DEMO-REC-0353`), cashier abuse/bribery (`DEMO-REC-0354`), and clean-negation suppression guardrail (`DEMO-REC-0355`).
   - **Small-store burst vs. multi-day drift (`OPERATIONAL_ESCALATION`):** `DEMO-ST-04` (`450 sq ft` express store cold-chain failure burst → `Supply Chain`, `q_BY = 1.64e-05`) and `DEMO-ST-06` (`3,000 sq ft` standard store gradual POS CUSUM drift → `Digital`, `M = 16.85`, `q_BY = 1.79e-04`).
   - **All 5 dedup dispositions:** `UNIQUE` (`359`), `CONFIRMED_DUPLICATE` (`1`), `CROSS_CHANNEL_COPY` (`1`), `INDEPENDENT_IDENTICAL` (`1`), and anonymous `DUPLICATE_CANDIDATE` (`1`).
3. Clean generated demo artifacts safely (`rm -rf outputs/demo` only) with `make clean-demo`.

Full walkthrough & release guide: [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md), [`docs/PRE_ROUND2_RELEASE.md`](docs/PRE_ROUND2_RELEASE.md), and [`docs/DEMONSTRATION_GUIDE.md`](docs/DEMONSTRATION_GUIDE.md).

---

## Evaluation and Validation

Every metric below preserves exact dataset provenance, experiment configuration, and explicit scope boundaries:

- **Automated Test Suite & Branch Coverage (`validation-sprint-post-build` @ `fac0c63`, with `[muril]` installed):** **`136 passed in 48.77s`** (`0` failed, `0` skipped); combined statement+branch coverage reached **`90%`** across **`5,150` statements** (`346` missed) and **`1,684` branches** (`276` missed) — including `100%` on `config.py`, `escalation.py`, `dev_fixtures.py`, `models/infer.py`; `99%` on `schemas.py`, `exact.py`, `cleaner.py`, `regional_brief.py`; `98%` on `detectors.py`; `96%` on `baseline.py`, `multiple_testing.py`; `94–95%` on `runner.py`, `splits.py`, `loader.py`; and `91%` on `guardrail.py`.
- **PyTorch-Free Core, Clean Install & `pip-audit` Check (`fac0c63`):** Core + dashboard dependencies exclude `torch` and `transformers`; verified in an isolated fresh Python `3.11.18` venv (`pip install -e ".[dev,dashboard]"`) with `pip check` clean, `torch`/`transformers` absent, **`129 passed, 7 skipped in 59.21s`** (optional `[muril]` `torch` tests skipped cleanly via `pytest.importorskip("torch")`), and `make demo && make clean-demo` passing. `pip-audit --path .venv/lib/python3.11/site-packages --desc` found **`No known vulnerabilities found`** across installed external packages (`feedback-engine 0.1.0` excluded as local editable non-PyPI package).
- **Quality Gate 1 & Two-Reviewer Blinded Packet (`scripts/run_policy_challenge.py --all-suites`, [`POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](docs/verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md)):**
  - Frozen 56-case regression `F1: 0.6897 -> 1.0000` (`32/0/0/24`, `0` routing errors); v2 Context Dev (`N = 22`) `F1 = 1.0000` (`10/0/0/12`); Set 3 untuned candidate (`N = 48`) `Precision = 0.8750 [0.7193, 0.9503]`, `Recall = 1.0000 [0.8794, 1.0000]`, `F1 = 0.9333` ([`POLICY_GUARDRAIL_V2.md`](docs/verification/POLICY_GUARDRAIL_V2.md)).
  - **128-case Multilingual/Adversarial Blinded Packet (`32` per domain × `EN`/`HI`/`Hinglish`/`MR`/`TA`/`Tanglish`/typos/emojis):** Two-reviewer shuffled packet (`data/annotations/qg1_reviewer_packet/`) holds `0` completed human annotations (**`BLOCKED_PENDING_HUMAN_REVIEW`**; [`evaluate_policy_guardrail_human_review.py`](scripts/evaluate_policy_guardrail_human_review.py) exits `2`); unreviewed diagnostic comparison (`P = 0.6707`, `R = 0.8594`, `F1 = 0.7534`, **`55/55` exact owner attribution on TPs**) identified 7 structural/lexicon defects kept unmerged strictly pending SME review.
- **Quality Gate 2 — Statistical Calibration & Overdispersion Audit (`CONDITIONAL PASS`, `q_BY <= 0.05`, [`STATISTICAL_CALIBRATION_AUDIT.md`](docs/verification/STATISTICAL_CALIBRATION_AUDIT.md)):**
  - Across **`22,459,501,996` (`22.46B`) Monte Carlo draws** (`25,700` scenario datasets, `3,120` repeated-horizon sweeps, and `136,000` marginal draws, building on Validation v2's `11,760` datasets / `~30.00B` draws), all `11` well-specified GP global-null regimes satisfied **`FDR = FWER = 0.0020–0.0190 <= 0.05`**, all `13` GP/correlated mixed-alternative regimes kept **`FDR = 0.0025–0.0203 <= 0.05`** (strong recall `0.7455–0.9175`), and `scripts/run_incident_challenge.py` passed `8/8` scenarios.
  - **Threshold Separation & Dispersion Envelope (`4b56850`):** `q_BY <= 0.05` (`HIGH_VALIDATED_5PCT_BY_FDR`) is strictly separated from `0.05 < q_BY <= 0.15` (`MEDIUM_PERMISSIVE_SCREENING_15PCT` — **not** 5% BY FDR controlled), and `validate_historical_baseline()` emits Pearson dispersion warnings (`>= 1.15` elevated / `>= 1.25` failed conditional-Poisson assumption) across runner outputs, UI, and PDFs. Repeated unadjusted horizons accumulate `0.2250` yearly cumulative FWER (`26` horizons).
- **Quality Gate 3 & Latest `40,000`-Record Verification (`PASS`, `40,000 × 25 × 30` / `750` hypotheses, Apple M4 `10`-core CPU / `16.0 GiB`, unreduced `400` initial MC sims, `SYNTHETIC_DEV_ONLY`, [`FINAL_40K_PERFORMANCE.md`](docs/verification/FINAL_40K_PERFORMANCE.md)):**
  - **Latest Re-Verification Median (`fac0c63`, `3` isolated subprocesses, zero `tracemalloc`):** **`22.4727s`** scoring (`[21.7312s, 22.7043s]`, **`1,779.94 rec/s`**), **`31.5803s`** including chronological training, **`1,222.59 MiB`** median RSS (`seed=42` stage pass: `statistical_detection` `7.00s` [`15,514,029` MC draws], `policy_checks` `5.41s`, `classification` `3.55s`, `schema_validation` `3.11s`).
  - **Historical Gate 3 Campaign & Lossless Optimization:** Resolved `5.13x` artificial `tracemalloc` distortion (`233.25s` vs `45.44s`), applied `5.4x` lossless prefilter/cache speedup to [`guardrail.py`](src/feedback_engine/policy/guardrail.py) (`28.95s -> 5.37s`, SHA-256 bit-for-bit identical alerts), scoring `21.8347s` median on `40k × 25 × 30` and `27.1544s` (`1,473.1 rec/s`) at stress scale `40,000 × 40 × 30` (`1,200` hypotheses, `34.65M` MC draws).
- **Optional MuRIL Hardware Latency ([`LEVEL2_HANDOFF.md`](docs/LEVEL2_HANDOFF.md)):** `70.27–91.41 rec/s` CPU vs. `186.33 rec/s` Apple MPS GPU (`1,013–1,167 MiB` RSS).
- **Real RT-05 Accuracy:** **`NOT EVALUATED — NO VALID RT-05 LABELS`** — awaiting organiser Round 2 corpus, ~30-class taxonomy, human-adjudicated labels, and official `evaluate.py`.

<details>
<summary><strong>Reproducible Verification Commands (for Evaluators & Judges)</strong></summary>

```bash
# 1. Full test suite with branch coverage (46.8s on M4 CPU)
.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -q

# 2. Policy Guardrail v2 regression, dev, and candidate suites
.venv/bin/python scripts/run_policy_challenge.py --all-suites

# 3. Statistical surveillance quick calibration check (q_BY <= 0.05) + 8/8 scenarios
.venv/bin/python scripts/run_incident_challenge.py
.venv/bin/python scripts/run_statistical_calibration_audit.py --quick

# 4. Uninstrumented 40,000-record synthetic pipeline benchmark (no tracemalloc)
.venv/bin/python scripts/run_final_40k_benchmark.py --mode uninstrumented --skip-scaling
```

</details>

Full benchmark methodology, release summary, and verification tables: [`docs/EVALUATION.md`](docs/EVALUATION.md), [`docs/JUDGE_QA.md`](docs/JUDGE_QA.md), and [`docs/PRE_ROUND2_RELEASE.md`](docs/PRE_ROUND2_RELEASE.md).

---

## Repository Structure

```text
Feedback_engine/
├── .github/
│   ├── workflows/ci.yml              # PyTorch-free CI pipeline (tests, demo, PDF, AppTest)
│   ├── ISSUE_TEMPLATE/               # Bug & feature templates + private security reporting
│   └── pull_request_template.md      # PR quality & frozen-Level-1 checklist
├── configs/                          # Declarative YAML taxonomy, routing, lexicons, exposure, stats, model, eval
├── data/
│   ├── annotations/                  # Dual-annotator handbook, blank template & two-reviewer QG1 packet
│   ├── raw/DATASET_MANIFEST.yaml     # Public corpus license tracking (no raw data committed)
│   └── round2/ROUND2_INTAKE_TEMPLATE.yaml # Tracked Round 2 organiser artifact manifest template
├── docs/
│   ├── assets/                       # Repository social_preview.png asset
│   ├── architecture/                 # SYSTEM_ARCHITECTURE.md & DATA_FLOW.md
│   ├── dashboard/USER_GUIDE.md       # Dashboard workflows & troubleshooting
│   ├── data/ROUND2_DATA_READINESS.md # Round 2 schema audit & annotation prep guide
│   ├── verification/                 # LEVEL1_SIGNOFF, POLICY_GUARDRAIL_V2 & INDEPENDENT_REVIEW, STATISTICAL_VALIDATION_V2 & CALIBRATION_AUDIT, FINAL_40K_PERFORMANCE, POST_BUILD_VALIDATION_SPRINT
│   ├── PRE_ROUND2_RELEASE.md         # Pre-Round-2 competition demo release summary + Gate update
│   ├── ROUND2_DAY_ONE_RUNBOOK.md     # Exact Day-1 organiser intake, cutover & evaluate.py runbook
│   ├── DEMO_WALKTHROUGH.md           # 5-7 min judge script & 2-min fallback playbooks
│   ├── JUDGE_QA.md                   # Grounded technical judge Q&A reference
│   ├── PROJECT_OVERVIEW.md           # Plain-English product overview
│   ├── METHODOLOGY.md                # Full NLP, ML & statistical methodology
│   ├── MODEL_CARD.md                 # Level 1 TF-IDF baseline & Level 2 MuRIL candidate card
│   ├── DATA_CARD.md                  # Channels, languages, schemas, manifest & privacy rules
│   ├── EVALUATION.md                 # Unified tests, Gate 1-3 calibration & 40k synthetic benchmarks
│   ├── DEMONSTRATION_GUIDE.md        # Step-by-step deterministic demo walkthrough
│   ├── FINAL_SYSTEM_AUDIT.md         # Full 8-iteration audit & promotion ledger
│   ├── LEVEL2_HANDOFF.md             # MuRIL decision & Level 2 engineering handoff
│   ├── SECURITY_PRIVACY.md           # Defensive controls & residual risks
│   └── GITHUB_REPOSITORY_METADATA.md # Recommended GitHub About, Topics & banner upload
├── scripts/
│   ├── setup_dev.sh                  # Non-destructive reproducible environment setup
│   ├── generate_demo_data.py         # Deterministic SYNTHETIC_DEMO_ONLY dataset + runner
│   ├── generate_scale_test_data.py   # Deterministic 1k/10k/40k capacity fixture generator
│   ├── benchmark_scale.py            # Legacy tracemalloc stage/memory profiler
│   ├── run_final_40k_benchmark.py    # Quality Gate 3 uninstrumented 40k subprocess benchmark CLI
│   ├── round2_preflight.py           # Non-destructive Day-1 organiser intake preflight CLI
│   ├── rehearse_round2_cutover.py    # Isolated mock-organiser 28-class cutover rehearsal & fail-closed probes
│   ├── evaluate_policy_guardrail_human_review.py # Human-grounded two-reviewer QG1 metric CLI
│   ├── run_level1.py                 # CLI runner (--mode dev-fixture | dataset)
│   ├── run_policy_challenge.py       # Guardrail v1/v2 challenge evaluation CLI
│   ├── run_statistical_calibration_audit.py # Quality Gate 2 calibration & overdispersion audit CLI
│   ├── run_statistical_validation_v2.py # Production q_BY <= 0.05 statistical validation campaign
│   ├── validate_round2_data.py       # Non-destructive Round 2 readiness & split audit CLI
│   ├── evaluate_model_candidates.py  # Leakage-free TF-IDF vs. MuRIL comparison CLI
│   └── benchmark_muril.py            # Frozen MuRIL CPU/MPS latency benchmark script
├── src/feedback_engine/
│   ├── contracts/                    # Typed Pydantic v2 pipeline schemas
│   ├── ingestion/                    # Polars/DuckDB loaders & Round 2 readiness validator
│   ├── normalisation/                # Byte-exact raw_text preservation & multilingual cleaning
│   ├── dedup/                        # Identity-aware exact dedup (+ disabled L3 stub)
│   ├── policy/                       # Independent vol=1 safety/policy guardrail
│   ├── features/                     # TF-IDF feature stack & lazy frozen MuRIL encoder
│   ├── models/                       # Three-head baseline classifier, train & infer
│   ├── anomaly/                      # Gamma-Poisson, NegBin, CUSUM, Besag-Clifford MC & BY
│   ├── routing/                      # 4-way dispositions & 5-team routing dispatcher
│   ├── reporting/                    # 1-page ReportLab regional PDF briefs
│   ├── dashboard/                    # 7-view Streamlit operations control room
│   ├── annotation/                   # Dual-review export, kappa audit & two-reviewer QG1 packet
│   ├── evaluation/                   # Pipeline runner, leakage-free splits, metrics & official_harness.py
│   ├── security.py                   # Upload caps, traversal, URI, CSV formula & PII safeguards
│   └── logging_utils.py              # Reproducible seeding & PII-redacting log filter
├── tests/                            # 136 automated unit, policy, QG1, statistical, Gate 2, scale, UI & security tests
├── AGENTS.md                         # Concise context for AI agents & automated reviewers
├── CONTRIBUTING.md                   # Developer workflow & governance guidelines
├── SECURITY.md                       # Vulnerability disclosure & security boundary links
├── Makefile                          # One-command setup, test, demo & dashboard targets
└── pyproject.toml                    # Dependencies & optional [dev], [dashboard], [muril] extras
```

---

## Limitations and Roadmap

Feedback Engine prioritizes explicit engineering boundaries over speculative claims:
1. **Unreleased Round 2 Dataset & Taxonomy (Blocked Externally):** [`configs/taxonomy.yaml`](configs/taxonomy.yaml) remains a `10`-class dev placeholder (`PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2`) until the organiser ~30-class schema, `40k` dataset, real human labels (`0` today), and `evaluate.py` arrive.
2. **Model Selection Pending Real Evaluation:** `TF-IDF + LogisticRegression` stays the default baseline. Frozen `google/muril-base-cased` stays opt-in (`91.41 rec/s` unbucketed CPU throughput) unless adjudicated RT-05 data justifies integration and micro-batching optimization (`LEVEL2_HANDOFF.md`).
3. **Reporting-Horizon FDR Scope:** Benjamini–Yekutieli FDR controls false discoveries **per fixed 14-day reporting horizon** across the pre-defined `store × taxonomy` family (`M`), not across unbounded sequential weeks (`LORD++` / `SAFFRON` out of Level 1 scope). Seed stride `seed + 100003 + batch_idx * 7919` assumes `M < 7,920`.
4. **Human Triage Dependency & Future Level 3 Clustering:** Automated `HIGH_SAFETY_REVIEW` items are always `UNVERIFIED` pending human verification; semantic incident clustering (`multilingual-e5-small`) remains a disabled Level 3 placeholder ([`association.py`](src/feedback_engine/dedup/association.py)).
5. **macOS Apple Silicon `libomp` Ordering:** Running `LightGBM` and multi-threaded `PyTorch` inside the same `arm64` process requires initializing `torch` before `lightgbm` or using `n_jobs=1` (`evaluate_model_candidates.py` enforces this order).

---

## Security and Privacy

Feedback Engine is hardened for single-operator / local VPC execution without external telemetry (`.streamlit/config.toml` sets `gatherUsageStats = false`, `showErrorDetails = "none"`):
- **Ingress Limits:** Rejects uploads exceeding `50 MiB` or `100,000` rows cleanly (`ValueError`, zero silent truncation), blocks `.joblib`/`.pkl`/`.pt`/archive uploads, and rejects remote URIs (`http://`, `s3://`, etc.).
- **Execution & Artifact Trust:** Parses configs with `yaml.safe_load`, validates trusted `.joblib` bundle paths and object types (`Level1ClassifierBundle`), and locks HuggingFace MuRIL checkpoints to `trust_remote_code=False`.
- **Privacy & Export Safety:** Redacts common email/phone/ID sequences in logs (`SanitizingLogFilter`) and summary tables/PDFs (`mask_pii_for_display`), escapes ReportLab XML, cleans temp files immediately, and neutralizes spreadsheet formula triggers (`'=`, `'+`, etc.) in CSV exports while keeping `RawRecord.raw_text` untouched.

Detailed threat model, trust boundaries, single-operator / reverse-proxy limits (no built-in multi-user auth/RBAC, trusted `.joblib` root write permissions, host local path mode, regex PII scope), and `pip-audit` check (`No known vulnerabilities found` across installed external packages): [`docs/SECURITY_PRIVACY.md`](docs/SECURITY_PRIVACY.md) and [`SECURITY.md`](SECURITY.md). *(Does not claim formal security certification or regulatory accreditation.)*

---

## Documentation Navigation

| Document | Audience & Focus |
|---|---|
| [`docs/verification/POST_BUILD_VALIDATION_SPRINT.md`](docs/verification/POST_BUILD_VALIDATION_SPRINT.md) | **Post-Build Validation Sprint:** Clean-env `129` tests, `fac0c63` 40k check, `pip-audit` & WS1–WS4 release boundaries |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | Unified verification scorecard: `136` tests (`129` clean core), `90%` branch coverage, Gate 1–3 audits & MuRIL benchmarks |
| [`docs/verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](docs/verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md) | **Quality Gate 1:** `128`-case multilingual blinded kit (`BLOCKED_PENDING_HUMAN_REVIEW`) & root causes |
| [`docs/verification/STATISTICAL_CALIBRATION_AUDIT.md`](docs/verification/STATISTICAL_CALIBRATION_AUDIT.md) | **Quality Gate 2 (`CONDITIONAL PASS`):** `22.46B` MC sims, GP calibration & overdispersion failure envelope |
| [`docs/verification/FINAL_40K_PERFORMANCE.md`](docs/verification/FINAL_40K_PERFORMANCE.md) | **Quality Gate 3 (`PASS`):** `21.83s` uninstrumented `40k × 25 × 30` (`1,832 rec/s`), `5.4x` Guardrail opt |
| [`docs/JUDGE_QA.md`](docs/JUDGE_QA.md) | Technical Q&A defense sheet backed by verified Gate 1–3 metrics |
| [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) | Timed 5–7 min judging walkthrough & 2-min fallback script |
| [`docs/PRE_ROUND2_RELEASE.md`](docs/PRE_ROUND2_RELEASE.md) | Pre-Round-2 competition demo release reference, demo load sequence & post-Gate update |
| [`docs/ROUND2_DAY_ONE_RUNBOOK.md`](docs/ROUND2_DAY_ONE_RUNBOOK.md) | Step-by-step Day-1 organiser intake, validation & `evaluate.py` runbook |
| [`docs/verification/POLICY_GUARDRAIL_V2.md`](docs/verification/POLICY_GUARDRAIL_V2.md) | Guardrail v2 error analysis, multilingual rules & 3-suite evaluation (`N = 56, 22, 48`) |
| [`docs/verification/STATISTICAL_VALIDATION_V2.md`](docs/verification/STATISTICAL_VALIDATION_V2.md) | Production `q_BY <= 0.05` null/mixed-alternative MC study (`11,760` datasets, `~30.00B` draws) |
| [`docs/PROJECT_OVERVIEW.md`](docs/PROJECT_OVERVIEW.md) | Executive non-technical overview, business rationale, user journey & maturity |
| [`docs/DEMONSTRATION_GUIDE.md`](docs/DEMONSTRATION_GUIDE.md) | One-command demo setup, planted scenarios & determinism vs. simulation |
| [`docs/dashboard/USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) | Voice-of-Store Streamlit Control Room guide, schemas & troubleshooting |
| [`docs/architecture/SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md) | Component architecture, contracts, configs & fail-closed design |
| [`docs/architecture/DATA_FLOW.md`](docs/architecture/DATA_FLOW.md) | End-to-end record transformations, dedup semantics & export controls |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Complete NLP, ML, policy & statistical formulas (Gamma–Poisson, NegBin, CUSUM, Besag–Clifford MC, BY) |
| [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) | Level 1 baseline vs. experimental frozen MuRIL candidate card |
| [`docs/DATA_CARD.md`](docs/DATA_CARD.md) | Four channels, multilingual scope, `DATASET_MANIFEST.yaml` & privacy rules |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | Automated tests, branch coverage, statistical calibration & 40k synthetic timings |
| [`docs/data/ROUND2_DATA_READINESS.md`](docs/data/ROUND2_DATA_READINESS.md) | Round 2 dataset validation, annotation export & split isolation |
| [`docs/verification/LEVEL1_SIGNOFF.md`](docs/verification/LEVEL1_SIGNOFF.md) | Frozen Level 1 statistical sign-off record (`fe22206`) |
| [`docs/LEVEL2_HANDOFF.md`](docs/LEVEL2_HANDOFF.md) | MuRIL hardware benchmark, decision gate & Round 2 milestones |
| [`docs/SECURITY_PRIVACY.md`](docs/SECURITY_PRIVACY.md) | Security audit findings, trust boundaries & residual risks |
| [`docs/FINAL_SYSTEM_AUDIT.md`](docs/FINAL_SYSTEM_AUDIT.md) | Full 8-iteration audit & `origin/main` promotion ledger |
| [`docs/GITHUB_REPOSITORY_METADATA.md`](docs/GITHUB_REPOSITORY_METADATA.md) | GitHub About description, topics & social preview guidance |
| [`AGENTS.md`](AGENTS.md) | Concise repository context for AI coding agents & reviewers |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Setup, testing, data provenance & PR standards |

---

## Contributing, Acknowledgements and Citation

- Contributions are welcome—please follow the workflow, frozen Level 1 invariants, and strict synthetic-data separation rules in [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Licensing & Third-Party Datasets:** No root repository `LICENSE` file has been published yet. Public dataset references tracked in [`data/raw/DATASET_MANIFEST.yaml`](data/raw/DATASET_MANIFEST.yaml) remain under their upstream terms (`CC BY-NC-SA 4.0`, `CC-BY-4.0`, `CDLA-Sharing-1.0`; `STAR-IL-Corpus` quarantined); `google/muril-base-cased` is distributed by Google under `Apache-2.0`.
- **Citation:** No institutional paper, DOI, or final author citation list has been published yet; `CITATION.cff` is intentionally omitted until final project authorship metadata is confirmed.
