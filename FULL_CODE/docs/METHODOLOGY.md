# Methodology — Algorithms, Guardrails & Statistical Design

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This reference explains the exact implemented algorithms across Feedback Engine's text, policy, machine learning, statistical anomaly, and evaluation modules. Every equation and parameter reflects the verified code in [`src/feedback_engine/`](../src/feedback_engine/).

---

## 1. Channel-Aware Text Normalisation & Feature Extraction

### Derived Normalisation (`src/feedback_engine/normalisation/cleaner.py`)
`raw_text` is kept immutable in `RawRecord`; downstream classifiers and rule extractors consume `norm_text`, formed via:
1. Unicode NFKC normalisation and emoji semantic tokenization (`😡` → `[EMOJI_ANGRY]`, `🐛` → `[EMOJI_PEST]`, `⚠️` → `[EMOJI_WARN]`, etc.).
2. Call-centre boilerplate removal (e.g., `"thank you for calling..."`, `"agent:"`, `"caller:"`).
3. Internal staff shorthand expansion (`frzr` → `freezer`, `chlr` → `chiller`, `oot`/`oos` → `out of stock`, `alrgn` → `allergen`).
4. Lowercasing, elongation collapsing (`3+` repeated letters collapsed to `2` for `e`/`o` or `1` otherwise), and RapidFuzz token repair (`fuzz.ratio >= 88`, min token length `5`) against `CANONICAL_RETAIL_VOCAB` (covering EN/Hinglish/Tamil/Marathi terms such as `badtameezi`, `moongphali`, `karappanpoochi`, `burshi`).

### Feature Matrix (`src/feedback_engine/features/tfidf_features.py`)
`Level1FeaturePipeline` horizontally stacks four sparse blocks into a CSR matrix:
1. Character `3–5`-gram TF-IDF (`sublinear_tf=True`, `max_features=25000`, `min_df=2` in [`configs/model.yaml`](../configs/model.yaml)) — resilient to Hinglish/regional transliteration and typos.
2. Word `1–2`-gram TF-IDF (`sublinear_tf=True`, `max_features=10000`, `min_df=2`).
3. One-hot `source_channel` encoding (`handle_unknown="ignore"`).
4. Seven scaled metadata features: normalized `rating` (`0.0–1.0`), `has_rating`, `min(char_length, 500)/500`, `min(token_length, 100)/100`, `has_numeric_unit` (`+9C`, `25 mins`, `₹...`), `is_truncated` (trailing `...`/`..`/`…`), and capped `asset_entities` count.

---

## 2. Three-Head Classification & Chronological Calibration

Implemented in [`src/feedback_engine/models/classifier.py`](../src/feedback_engine/models/classifier.py):
- **Separate Targets:** Three independent `LogisticRegression` estimators (`C=2.0`, `class_weight="balanced"`, `max_iter=1000`; configurable `lightgbm` option) predict `issue_type`, `pred_severity`, and `actionable`.
- **Chronological Calibration Separation:** Rather than random k-fold CV (which leaks future phrasing into calibration), training data sorted chronologically is partitioned into an early fit prefix (`(1 - 0.20)` = `80%`) and a disjoint `20%` chronological calibration tail via `_choose_chronological_cut()`. When all base classes appear in the tail, `CalibratedClassifierCV(..., method="sigmoid", ensemble=True)` fits Platt scaling strictly on the tail indices (`allow_isotonic: false`, `min_samples_for_isotonic: 1000` in [`configs/model.yaml`](../configs/model.yaml)). If a tail lacks full class support on tiny fixtures, calibration logs a warning and preserves the uncalibrated base model cleanly.

---

## 3. Parallel Safety Policy Guardrail (`volume = 1`)

Implemented in [`src/feedback_engine/policy/guardrail.py`](../src/feedback_engine/policy/guardrail.py) using [`configs/safety_lexicons.yaml`](../configs/safety_lexicons.yaml):
- Runs independently of ML classifier counts on four categories: `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct`.
- Splits feedback on punctuation and contrastive markers (`but`, `yet`, `however`, `par`, `lekin`, `aana`, `pan`).
- Matches exact hazard phrases, stem regexes, and optional fuzzy token matches (`fuzz.ratio >= 88`).
- **Clause-Aware Negation vs. Quoted Denials:**
  - Single-clause negations (*"no expired items and no allergen contamination"*) or hypotheticals (*"what if..."*) without unnegated hazard clauses set `negation_suppressed = True` and `policy_flag = False`.
  - Quoted denials containing denial markers (*"staff claimed no allergen risk, par..."*) set `is_quoted_or_denial = True` and keep `policy_flag = True` when active hazard terms appear.
- Any active policy match forces `Disposition.HIGH_SAFETY_REVIEW`, `final_severity = SeverityLevel.HIGH`, `verification_status = VerificationStatus.UNVERIFIED`, and `requires_human_review = True` at **`volume = 1`**, while keeping ML `pred_severity` unmutated.

---

## 4. Exposure-Aware Statistical Surveillance (`src/feedback_engine/anomaly/`)

Why statistical modeling? Comparing raw complaint counts across stores conflates store footfall with operational reliability, while reacting to random single-day variation triggers false alarms.

### Fixed A Priori Hypothesis Family
Defined deterministically in [`src/feedback_engine/evaluation/runner.py`](../src/feedback_engine/evaluation/runner.py) **before** examining current-horizon counts:
$$\mathcal{H} = S_{\text{master}} \times \mathcal{I}_{\text{taxonomy}}, \qquad M = |S_{\text{master}}| \cdot |\mathcal{I}_{\text{taxonomy}}|$$
Every store in `store_master` × every category in [`configs/taxonomy.yaml`](../configs/taxonomy.yaml) is included—even zero-activity cells—eliminating post-hoc selection bias.

### Store Exposure & Weekday Adjustment (`baseline.py`)
- **Relative Store Exposure Weight:** From `store_master` proxy `store_size` (unless explicit `exposure_weight` is supplied):
  $$w_s = \frac{E_s}{\frac{1}{|S|} \sum_{j \in S} E_j}$$
- **Normalized Weekday Factors:** Pre-horizon counts separated from the horizon by a **`guard_band_days = 3`** gap estimate day-of-week factors $\gamma_d$ (`d \in \{0..6\}`), clipped to `[0.25, 3.0]` and normalized strictly so $\frac{1}{7}\sum_{d=0}^6 \gamma_d = 1.0$.

### Hierarchical Empirical Bayes Gamma–Poisson Model (`baseline.py`)
1. Method-of-moments computes Gamma priors $(\alpha_0, \beta_0)$ over the complete historical grid along a three-level cold-start hierarchy: `(region_format, issue_type)` → `(store_format, issue_type)` → `(global, issue_type)` (falling back to `(0.5, 5.0)` when fewer than 2 rates exist; `mean_r / var_r` clipped to `[0.5, 50.0]` and `mean_r * beta_0` to `[0.1, 25.0]`).
2. Over pre-horizon days $t \in [t_{\text{start}}, t_{\text{hist\_end}})$, with observed eligible high-confidence count sum $Y_{s,i}^{\text{hist}} = \sum y_{s,i,t}$ and exposure sum $\tilde{E}_s^{\text{hist}} = \sum w_s \gamma_{d(t)}$, the conjugate Gamma posterior is:
   $$\alpha_{s,i} = \alpha_0 + Y_{s,i}^{\text{hist}}, \qquad \beta_{s,i} = \beta_0 + \tilde{E}_s^{\text{hist}}$$
   Expected daily rate on day $t$ is:
   $$\hat{\mu}_{s,i,t} = w_s \gamma_{d(t)} \frac{\alpha_{s,i}}{\beta_{s,i}}$$
   Stores with fewer than `min_history_days = 7` pre-horizon days retain `cold_start_status = True`.

### Dual Anomaly Detectors (`detectors.py`)
Evaluated daily over the **`fixed_horizon_days = 14`** horizon:
1. **Sudden Burst Detector — Exact Negative Binomial Posterior Predictive:**
   For rolling windows $W \in [2, 3]$ days with window exposure $E_W = \sum_{t \in W} w_s \gamma_{d(t)}$ and observed count $C_W$:
   $$Y_W \mid \text{history} \sim \text{NegBin}\!\left(r = \alpha_{s,i},\; p = \frac{\beta_{s,i}}{\beta_{s,i} + E_W}\right)$$
   Upper-tail burst p-value is evaluated identically via `scipy.stats.nbinom.sf(C_W - 1, r, p)`, accounting for posterior rate uncertainty (avoiding overconfident Poisson plug-in tails on low-volume express stores).
2. **Gradual Drift Detector — Poisson Likelihood-Ratio CUSUM (Lucas, 1985):**
   With $\mu_{0,t} = \max(\hat{\mu}_{s,i,t}, 0.005)$ (`min_mu0`), shift multiplier $\kappa = 3.5$, reference value:
   $$k_t = \frac{(\kappa - 1)\mu_{0,t}}{\ln \kappa}$$
   and daily recursion $S_0 = 0$, $S_t = \max(0,\, S_{t-1} + y_{s,i,t} - k_t)$, the horizon test statistic is $S_{\max} = \max_{t \in \text{horizon}} S_t$.

### Besag–Clifford Adaptive Monte Carlo, Dependence Combination & BY FDR (`multiple_testing.py`)
1. **Adaptive Maximum Simulation Budget:** Scaled automatically for family size $M$ and Benjamini–Yekutieli rank-1 boundary ($H_M = \sum_{j=1}^M \frac{1}{j}$):
   $$N_{\max} = \max\!\left(N_1,\; 2 \cdot \left\lceil \frac{2 M H_M}{\alpha} \right\rceil\right), \qquad N_1 = 400, \;\alpha = 0.05$$
2. **Besag–Clifford (1991) Sequential Stopping (`h = 25`):** Stage 1 simulates $N_1 = 400$ Gamma–Poisson trajectories jointly for overlapping rolling bursts and max-CUSUM. If CUSUM exceedance count reaches $c \ge 25$, sampling stops cleanly with $p_{\text{cusum}} = (1 + c)/(N_1 + 1)$. Otherwise chunked continuation runs until either $c = 25$ at step $L_{25}$ ($p_{\text{cusum}} = 25 / L_{25}$) or $N_{\max}$ exhaustion ($(1 + c)/(N_{\max} + 1)$).
3. **Dependence-Valid P-Value Combination:** Combining dependent rolling-burst and CUSUM statistics via Bonferroni doubling (avoiding invalid Fisher independence assumptions across overlapping days):
   $$p_{\text{comb}} = \min\!\left(1.0,\; 2 \cdot \min(p_{\text{cusum}},\, p_{\text{burst\_horizon}})\right)$$
4. **Multiple-Testing Control Scope & Threshold Audit (`high_q_threshold` vs. `medium_q_threshold`):**
   - Benjamini–Yekutieli FDR (`scipy.stats.false_discovery_control(..., method="by")`) yields adjusted $q_{\text{BY}}$ across the pre-defined $M$ hypotheses **strictly per fixed 14-day reporting horizon**.
   - **Strict Tier Separation (`routing/escalation.py`):**
     - `HIGH_OPERATIONAL` (`q_BY <= 0.05`, `high_q_threshold = 0.05` aligned with `fdr_alpha = 0.05`): carries the validated `5%` per-horizon BY FDR control guarantee under Gamma–Poisson assumptions.
     - `MEDIUM_OPERATIONAL` (`0.05 < q_BY <= 0.15`, `medium_q_threshold = 0.15` aligned with `watchlist_alpha = 0.15`): permissive secondary screening tier for operational triage (**NOT `5%` BY FDR controlled** — nominal `15%` level).
   - **Limitations of Repeated Fixed-Horizon Monitoring:** Running non-overlapping `14`-day fixed horizons across `26` consecutive biweekly cycles (one year) without sequential alpha-spending accumulates empirical annual false-alert risk (`0.2250` yearly FWER `[0.1595, 0.3076]` at `M=100`, matching $1 - (1 - 0.0093)^{26}$). Continuous multi-week streams would require sequential online FDR (`LORD++` / `SAFFRON`), which remains outside frozen Level 1 scope.
5. **Historical Dispersion Monitoring (`baseline.py` & `evaluation/runner.py`):**
   - Out-of-sample pre-horizon temporal pairs `(observed_count, expected_daily_rate)` are collected over the trailing `30%` pre-horizon window (`runner.py:187-231`) and evaluated via `validate_historical_baseline()`.
   - When signal volume suffices (`n_obs >= 20`, `total_expected >= 10.0`), `pearson_dispersion = sum((y - mu)^2) / sum(mu) >= 1.25` sets `dispersion_status = "FAILED_OVERDISPERSION_ASSUMPTION"` (`assumptions_valid = False`), emitting explicit UI/PDF/summary warnings (and raising `ValueError` when `fail_on_overdispersion=True`).

---

## 5. Escalation Dispositions & Deterministic Five-Team Routing

Implemented in [`src/feedback_engine/routing/escalation.py`](../src/feedback_engine/routing/escalation.py) and [`dispatcher.py`](../src/feedback_engine/routing/dispatcher.py):
- **`HIGH_SAFETY_REVIEW`:** Every policy-flagged record at `vol = 1` (`requires_human_review = True`, `UNVERIFIED`).
- **`OPERATIONAL_ESCALATION`:** Non-policy `(store_id, issue_type)` group meeting **all** statistical and operational gates: `by_adjusted_q <= 0.15` (strictly separating **`HIGH`: `q_BY <= 0.05`, validated `5%` BY FDR** from **`MEDIUM`: `0.05 < q_BY <= 0.15`, permissive `15%` screening — NOT `5%` FDR controlled**), `indep_count >= 2` (`min_independent_actionable_reports`), and `mean(actionability_prob) >= 0.65`.
- **`WATCHLIST`:** Non-suppressed items below statistical/volume thresholds with `any(actionability_prob >= 0.50)` and non-noise category.
- **`SUPPRESSED`:** Low-actionability / `General_Praise_Noise` items (`action_prob < 0.50`).
- **Five Owning Teams:** `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR` mapped via [`configs/department_routing.yaml`](../configs/department_routing.yaml). Unmapped categories are blocked at runner entry (`ValueError`) and highlighted explicitly in the dashboard (`UNASSIGNED`).

---

## 6. Leakage-Free Evaluation Splits (`src/feedback_engine/evaluation/splits.py`)

`build_leakage_free_splits()` partitions records along two orthogonal axes:
- **20% Stratified Leave-Store-Out Holdout:** Reserves complete stores from ML label training/tuning while allowing unlabelled warm-up events (`allow_unlabelled_heldout_warmup: true`).
- **Chronological Partitioning (`70% / 15% / 15%`):** Splits seen stores chronologically into `train`, `val`, and `test`, further subdividing `train` into an earlier base-training slice and a post-base chronological calibration tail (`split_chronological_calibration()`).
- **Group Bridge Exclusion:** Any copy-linked provenance group (`copy_provenance_id`, `message_id`, `(source_record_id, ingestion_provenance)`, or `metadata["group_id"]`) spanning train and held-out stores is excluded via `excluded_cross_store_bridge_ids` so duplicate texts never leak across evaluation folds.
