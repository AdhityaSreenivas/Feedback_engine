# Post-Build Validation Sprint Report

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

- **Branch & Audit Scope:** Branch `validation-sprint-post-build` created cleanly from verified `main` (`7ee11c1`). **`main` remains unmodified at `7ee11c1`** pending final branch review and explicit merge approval.
- **Workstream Commit Map (Strictly Linear atop `7ee11c1`):**
  1. **Workstream 1 — Policy Guardrail Review Preparation:** `dfb5da2` (`feat(validation): prepare two-reviewer blinded guardrail packet and human-eval CLI`)
  2. **Workstream 2 — Statistical Threshold & Dispersion Audit:** `4b56850` (`audit(stats): separate 0.05 FDR vs 0.15 screening tiers and surface dispersion diagnostics`)
  3. **Workstream 3 — Round 2 Data Cutover Rehearsal:** `fac0c63` (`test(round2): rehearse config-only cutover, partial exposure warnings, and fail-closed probes`)
  4. **Workstream 4 — Release & Documentation Integrity:** Recorded on this sprint's final documentation/verification commit atop `fac0c63`.

> **Provenance & Real-Data Boundary Disclosure:** Zero human safety annotations and zero genuine organiser Round 2 `RT-05` datasets or labels were created, altered, or fabricated during this sprint. All throughput benchmarks, cutover rehearsals, and statistical audits used deterministic `SYNTHETIC_DEV_ONLY`, `SYNTHETIC_DEMO_ONLY`, `SYNTHETIC_DEV_ONLY_MOCK_ORGANISER_SCHEMA`, or `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW` fixtures.

---

## 1. Release Classification Summary

| Evaluation Domain | Current Classification | Verified Basis & Hard Boundaries |
|---|---|---|
| **Software Engineering, Packaging & Scale** | **`PASS` (`fac0c63`)** | Clean Python `3.11.18` venv (`[dev,dashboard]`, zero `torch`/`transformers`): **`129 passed, 7 skipped in 59.21s`**, `pip check` clean, `make demo && make clean-demo` verified. Full `[muril]` `.venv`: **`136 passed in 48.77s`** (`90%` combined branch coverage across `5,150` stmts / `1,684` branches). Isolated uninstrumented `40k × 25 × 30`: **`22.4727s` median (`1,779.94 rec/s`, `1,222.59 MiB` RSS)** on `fac0c63`. |
| **Security & Dependency Vulnerability Audit** | **`HARDENED / SINGLE-OPERATOR SCOPE`** | `pip-audit --path .venv/lib/python3.11/site-packages --desc` found **`No known vulnerabilities found`** across installed external wheels (`feedback-engine 0.1.0` skipped as local editable non-PyPI package). Residual operational limits (no built-in multi-user RBAC, trusted-root `joblib` write protection, local filesystem mode, regex PII scope) explicitly documented in [`SECURITY_PRIVACY.md`](../SECURITY_PRIVACY.md). |
| **Policy Guardrail v2 Human Validation (QG1)** | **`BLOCKED_PENDING_HUMAN_REVIEW`** | `0` completed human annotations across the blinded two-reviewer 128-case packet ([`data/annotations/qg1_reviewer_packet/`](../../data/annotations/qg1_reviewer_packet/)); [`evaluate_policy_guardrail_human_review.py`](../../scripts/evaluate_policy_guardrail_human_review.py) fails closed with exit `2`. All 7 proposed Gate-1 structural/lexicon fixes remain **unmerged**. |
| **Statistical Surveillance Calibration** | **`CONDITIONAL PASS` (`4b56850`)** | Production `q_BY <= 0.05` tier (`HIGH_VALIDATED_5PCT_BY_FDR`) explicitly separated across code, PDF, and Streamlit UI from `0.05 < q_BY <= 0.15` (`MEDIUM_PERMISSIVE_SCREENING_15PCT` — **not** 5% FDR controlled). `validate_historical_baseline()` emits Pearson dispersion statuses (`PASS_CONDITIONAL_POISSON`, `WARNING_ELEVATED_DISPERSION` `>= 1.15`, `FAILED_OVERDISPERSION_ASSUMPTION` `>= 1.25`) + UI/PDF/runner warnings. Repeated unadjusted horizons accumulate multi-week FWER (`0.2250` @ `26` horizons). `configs/stats.yaml` thresholds & formulas remain frozen. |
| **Round 2 Cutover Schema Portability** | **`REHEARSED ON MOCK SCHEMA` (`fac0c63`)** | Isolated temporary mock 28-class schema swap (`transaction_count` exposure, alias remapping, `8 × 28 = 224` hypotheses) exited `0` (`READY_FOR_INGESTION_AND_BASELINE_SCORING`) via [`rehearse_round2_cutover.py`](../../scripts/rehearse_round2_cutover.py); 6 fail-closed negative probes verified. |
| **Real Organiser RT-05 Accuracy & `evaluate.py`** | **`NOT EVALUATED — NO VALID RT-05 LABELS`** | Organiser `~40k` corpus, `~30`-class taxonomy, adjudicated labels (`0` rows), and `evaluate.py` are not yet released (`RETAIN_TFIDF_BASELINE`). |

---

## 2. Workstream-by-Workstream Technical Record

### Workstream 1 — Policy Guardrail Review Preparation (`dfb5da2`)
- **Gap Closed:** Legacy [`policy_guardrail_independent_review_blinded.csv`](../../data/annotations/policy_guardrail_independent_review_blinded.csv) sorted cases sequentially by domain (`16` positive then `16` negative per domain) and exposed `policy_domain_candidate`, risking expectancy bias during human review.
- **Artifacts Added / Updated:**
  - [`src/feedback_engine/annotation/guardrail_review.py`](../../src/feedback_engine/annotation/guardrail_review.py): Exports independently seeded, domain-shuffled packets for two reviewers (`seed=101`, `seed=202`, IDs `R1-001..128` and `R2-001..128`), strips domain codes and candidate answers (`reviewer_expected_trigger`, `reviewer_severity_assessment`, `reviewer_human_review_warranted`, `reviewer_id`, `annotation_timestamp`, `reviewer_confidence`, `reviewer_notes` strictly blank), keeps [`adjudicator_case_key.csv`](../../data/annotations/qg1_reviewer_packet/adjudicator_case_key.csv) server/adjudicator-only, merges paired submissions with Cohen's kappa (`adjudicate`), and computes overall + per-domain + per-language Precision, Recall, F1, Accuracy, `95%` Wilson CIs, and owner-routing accuracy (blocking `"AUTO"` / `"SYNTHETIC*"` reviewer IDs and failing closed when incomplete).
  - [`scripts/evaluate_policy_guardrail_human_review.py`](../../scripts/evaluate_policy_guardrail_human_review.py): Reproducible CLI verifying reviewer readiness (`EXIT_CODE=2`, `BLOCKED_PENDING_HUMAN_REVIEW`, `completed_adjudicated_cases=0`, `human_grounded_metrics=null` until human labels arrive).
  - [`data/annotations/README_POLICY_GUARDRAIL_REVIEW_HANDBOOK.md`](../../data/annotations/README_POLICY_GUARDRAIL_REVIEW_HANDBOOK.md): Updated with two-reviewer packet workflow & CLI usage; all 7 proposed structural/lexicon fixes in Gate 1 remain unmerged (`git diff main -- src/feedback_engine/policy/ configs/safety_lexicons.yaml` empty).

### Workstream 2 — Statistical Threshold & Dispersion Audit (`4b56850`)
- **Audit Scope:** Inspected every reference to `high_q_threshold` (`0.05`) and `medium_q_threshold` (`0.15`) in `configs/stats.yaml` (frozen untouched), `routing/escalation.py`, `evaluation/runner.py`, `reporting/regional_brief.py`, `dashboard/{data_loader,view_models,views}.py`, `scripts/run_level1.py`, `METHODOLOGY.md`, `USER_GUIDE.md`, and `STATISTICAL_CALIBRATION_AUDIT.md`.
- **Implementation Changes:**
  - `routing/escalation.py`: Enriches `EscalationItem.statistical_evidence` with `escalation_q_tier` (`HIGH_VALIDATED_5PCT_BY_FDR` vs `MEDIUM_PERMISSIVE_SCREENING_15PCT`), `validated_5pct_by_fdr`, `fdr_tier_label`, `threshold_applied`, `baseline_dispersion_status`, and `baseline_assumptions_valid` while leaving routing thresholds (`0.05` / `0.15`) untouched.
  - `anomaly/baseline.py` (`validate_historical_baseline()`): Computes ratio-of-sums `pearson_dispersion = sum((obs - pred)^2) / max(sum(pred), 1e-9)`, per-row `pearson_chi2_dispersion`, and tiered `dispersion_status` (`INSUFFICIENT_HISTORY` when `n_obs < 20` or `total_expected < 10.0`; `PASS_CONDITIONAL_POISSON` when `< 1.15`; `WARNING_ELEVATED_DISPERSION` in `[1.15, 1.25)`; `FAILED_OVERDISPERSION_ASSUMPTION` at `>= 1.25`).
  - `evaluation/runner.py` & UI/PDF surfaces: Surfacing `"statistical_status"`, `"statistical_warnings"`, optional `fail_on_overdispersion=True` strict gate, explicit Streamlit Overview/Action Brief/PDF tier labels distinguishing **Validated 5% BY FDR (`q_BY <= 0.05`)** from **Permissive Screening (`0.05 < q_BY <= 0.15`, not 5% FDR controlled)**, and red/amber banners if baseline dispersion assumption fails.

### Workstream 3 — Round 2 Data Cutover Rehearsal (`fac0c63`)
- **Audit & Hardening:**
  - [`src/feedback_engine/routing/dispatcher.py`](../../src/feedback_engine/routing/dispatcher.py): Enforces non-empty `owning_functions` and verifies every `policy_domain_priority` entry maps inside `policy_domain_routing`.
  - [`src/feedback_engine/ingestion/readiness.py`](../../src/feedback_engine/ingestion/readiness.py): Emits explicit `PARTIAL_ALTERNATIVE_EXPOSURE_COLUMN` warnings whenever unconfigured exposure candidates (`transaction_count`, `footfall_count`, `store_size`) are only partially populated across `store_master` (avoiding silent mixed-unit fallback).
  - [`scripts/round2_preflight.py`](../../scripts/round2_preflight.py): Reports `stale_routing_keys` (`issue_to_owner` entries absent from active `taxonomy.yaml`).
  - [`scripts/rehearse_round2_cutover.py`](../../scripts/rehearse_round2_cutover.py) & [`tests/test_round2_integration_rehearsal.py`](../../tests/test_round2_integration_rehearsal.py): Rehearsed an isolated config-only 28-class organiser replacement (`Mock_Organiser_Cat_01..28`, `transaction_count` exposure, alias mappings, `8 × 28 = 224` hypotheses) returning `preflight_exit_code = 0` (`READY_FOR_INGESTION_AND_BASELINE_SCORING`, `inputs_preserved_read_only = true`, `model_compatible = true`), plus 6 fail-closed negative probes (`incomplete_routing` exit `2`, missing required `timestamp` column, `UNKNOWN_STORE_ID` + `INVALID_TIMESTAMP`, `INCONSISTENT_EXPOSURE_MEASURE`, `Mixed provenance violation`, and default `allow_synthetic=False` rejection).

### Workstream 4 — Clean-Env, Scale, Vulnerability & Doc Verification
- **Clean Virtual Environment Check (`[dev,dashboard]`, no repo caches, no PyTorch):** `python3.11 -m venv` + `pip install -e ".[dev,dashboard]"` -> `pip check` clean, `torch` absent, `transformers` absent -> **`129 passed, 7 skipped in 59.21s`** -> `make demo && make clean-demo` clean.
- **Full `.venv` Suite (`[muril]` included, on `fac0c63`):** **`136 passed in 48.77s`**, **`90%` combined statement+branch coverage** (`5,150` stmts / `346` missed, `1,684` branches / `276` missed).
- **Dependency Audit (`pip-audit`):** Scanned `.venv/lib/python3.11/site-packages` via PyPI advisory database -> **`No known vulnerabilities found`** (`feedback-engine 0.1.0` skipped as local editable package).
- **Uninstrumented `40,000 × 25 × 30` Verification (`fac0c63`, 3 isolated fresh subprocesses, zero `tracemalloc`, unreduced `400` MC sims, uncontended Apple M4 16 GiB RAM):**
  - Median Scoring Wall: **`22.4727s`** (`[21.7312s, 22.7043s]`), **`1,779.94 rec/s`** (`[1,761.78, 1,840.67]`)
  - Median Total w/ Chronological Training: **`31.5803s`** (`[31.4911s, 31.8714s]`)
  - Median Peak RSS: **`1,222.59 MiB`** (`[1,075.53, 1,268.88]`)
  - `seed=42` Un-Traced `stage_timed` (`22.35s`): `statistical_detection` `6.9968s` (`15,514,029` MC draws), `policy_checks` `5.4125s`, `classification` `3.5525s`, `schema_validation` `3.1102s`, `normalisation` `1.8286s`, `dashboard_preparation` `0.6212s`, `deduplication` `0.5839s`, `pdf_generation` `0.1226s`, `routing` `0.0782s`, `ingestion` `0.0436s`.
  *(Historical cross-scale baseline matrix `1k..40k × 40 × 30` remains archived in [`FINAL_40K_PERFORMANCE.md`](FINAL_40K_PERFORMANCE.md).)*

---

## 3. Remaining External Blockers & Operational Deployment Constraints

1. **Human Guardrail Review:** Two independent human reviewers and one adjudicator must score [`reviewer_1_blinded.csv`](../../data/annotations/qg1_reviewer_packet/reviewer_1_blinded.csv) and [`reviewer_2_blinded.csv`](../../data/annotations/qg1_reviewer_packet/reviewer_2_blinded.csv) before running [`evaluate_policy_guardrail_human_review.py`](../../scripts/evaluate_policy_guardrail_human_review.py) and before merging any of the 7 queued lexical/structural Gate-1 fixes.
2. **Organiser Round 2 Release:** Real `~40k` RT-05 data, ~30-class taxonomy, human labels (`0` rows today), real footfall/transaction counts (`store_size` remains a proxy until swapped via config), and unmodified `evaluate.py`.
3. **Single-Operator Deployment Boundary:** Streamlit has no built-in multi-user auth/RBAC; reverse-proxy SSO/TLS authentication, host-path upload disablement, write-protected trusted `.joblib` directories, and regex PII redaction limits apply whenever deployed beyond local single-operator environments.
