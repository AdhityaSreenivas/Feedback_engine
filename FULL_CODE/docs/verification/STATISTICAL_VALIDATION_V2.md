# Feedback Engine — Statistical Validation v2: Production Threshold, Mixed Alternatives & False Discovery Analysis

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Provenance & Scope Notice:** Every experiment, table, confidence interval, and runtime number in this validation report was generated using **`SYNTHETIC_DEV_ONLY`** parametric Monte Carlo simulations via [`scripts/run_statistical_validation_v2.py`](../../scripts/run_statistical_validation_v2.py). This campaign validates **Stage 5 statistical surveillance** (`src/feedback_engine/anomaly/`) independently of ML text-classifier accuracy, is distinct from the `40,000`-record pipeline capacity benchmark ([`docs/PRE_ROUND2_READINESS_REPORT.md`](../PRE_ROUND2_READINESS_REPORT.md)), and **does not establish unseen Round 2 organiser accuracy (`NOT EVALUATED — NO VALID RT-05 LABELS`)**.

---

## 1. Exact Production Configuration Evaluated

Inspected directly in [`configs/stats.yaml`](../../configs/stats.yaml), [`configs/exposure.yaml`](../../configs/exposure.yaml), [`src/feedback_engine/evaluation/runner.py`](../../src/feedback_engine/evaluation/runner.py), and [`src/feedback_engine/routing/escalation.py`](../../src/feedback_engine/routing/escalation.py):

| Component | Exact Configured Setting | Role in Validation v2 |
|---|---|---|
| **Primary Decision Threshold** | `multiple_testing.fdr_alpha: 0.05` (`escalation_gates.high_q_threshold: 0.05`) | Primary cutoff `q_BY <= 0.05` evaluated across all 33 scenarios |
| **Secondary Watchlist / Diagnostic Thresholds** | `watchlist_alpha: 0.15` (`medium_q_threshold: 0.15`), plus strict `0.01` diagnostic | Reported alongside `0.05` without tuning thresholds |
| **Operational Escalation Volume Gate** | `min_independent_actionable_reports: 2`, `actionability_threshold_tau: 0.65` | Gated comparison (`q_BY <= 0.05` and `count >= 2`) tracked separately |
| **Multiple-Testing Procedure & Family** | `fdr_method: "BY"` over complete pre-defined `M = \|S\| × \|I\|` family | Fixed store × issue grid formed before viewing horizon counts |
| **P-Value Combination** | `combination_method: "bonferroni_min_2"` | `p_comb = min(1.0, 2.0 * min(p_cusum, p_burst_horizon))` |
| **Sequential Monte Carlo Calibration** | `monte_carlo_null_simulations: 400`, Besag–Clifford `h = 25`, `max_mc_budget = max(400, 2 * ceil(2 * M * H_M / 0.05))` | Adaptive rank-1 BY reachability through `M = 1,200` (`max_mc_budget = 736,102`) |
| **Gamma–Poisson Baseline & Guard Band** | `guard_band_days: 3`, `fixed_horizon_days: 14`, `prior_estimation_method: "empirical_bayes_moments"`, `default_prior: (0.5, 5.0)`, `weekday_factor` bounds `[0.25, 3.0]` | Excludes 3-day guard band and 14-day horizon from history & weekday estimation |
| **Cold-Start & Exposure Proxy** | `exposure_field: "store_size"` (`is_proxy: true`), `min_history_days: 7`, hierarchy `region_format -> store_format -> global_prior` | Explicitly stress-tested across `3.4x–17x` size ratios & `2`-day cold-start stores |
| **Burst & Drift Detectors** | NegBin posterior predictive (`rolling_window_days: [2, 3]`), Poisson LLR CUSUM (`shift_multiplier_kappa: 3.5`, `min_mu0: 0.005`) | Unchanged frozen Level 1 detector equations |

---

## 2. Separation of Statistical Estimands

For each configuration, $B$ completely independent outer datasets $d = 1, \dots, B$ are simulated using disjoint `SeedSequence`-spawned streams. In dataset $d$, $M = M_0 + M_1$ hypotheses are tested simultaneously, producing $V_d$ false discoveries, $S_d$ true discoveries, and $R_d = V_d + S_d$ total discoveries:

| Estimand | Exact Mathematical Definition | Confidence Interval Method | Notes |
|---|---|---|---|
| **Empirical FDR** | $\frac{1}{B}\sum_{d=1}^B \frac{V_d}{\max(R_d, 1)}$ | $1.96 \times \text{SE}$ across independent datasets $d=1\dots B$ (clipped $[0,1]$) | Under global null ($M_1 = 0$), $\frac{V_d}{\max(R_d,1)} \equiv \mathbb{I}(V_d \ge 1) \equiv \text{FWER}$. |
| **Empirical FWER** | $\frac{1}{B}\sum_{d=1}^B \mathbb{I}(V_d \ge 1)$ | Exact 95% Binomial Wilson CI across $B$ datasets | Diverges sharply from FDR under moderate/dense mixed alternatives. |
| **Per-Hypothesis False-Alert Rate** | $\frac{\sum_{d=1}^B V_d}{B \cdot M_0}$ | Cluster-robust 95% SE CI over dataset rates $V_d / M_0$ | Avoids anti-conservative binomial CIs when BY induces within-dataset dependence. |
| **Precision (Pooled / Dataset PPV)** | Pooled $\frac{\text{TP}}{\max(\text{TP}+\text{FP}, 1)}$; Dataset $\text{mean}_{R_d > 0}(S_d / R_d)$ | Direct counts reported | Pooled precision can exceed 0.99 while FWER exceeds 0.30 in dense alternatives. |
| **Recall / Detection Rate / Missed Rate** | $\text{Recall} = \frac{\text{TP}}{B \cdot M_1}$, $\text{Missed} = 1 - \text{Recall}$ | Cluster-robust 95% SE CI over per-dataset recall $S_d / M_1$; Wilson CI per group | Identical numerators/denominators for recall and detection rate. |
| **Detection Delay (Days)** | First day $t \ge \text{onset}$ where prefix $[0..t]$ crosses $(0.05 R_d)/(M H_M)$ | Mean, median, and `p90` across detected TPs | Uses analytical rolling-window Bonferroni bound first, then binary-search prefix MC (`<=25`/`12`/`10` samples per dense trial). |

---

## 3. Root-Cause Investigation & Targeted Empirical Bayes Defect Fix

Following Validation v2 Step 8 ("Investigate any unexpected result"), early stress probes revealed severe false-discovery inflation on unmodified code in [`src/feedback_engine/anomaly/baseline.py`](../../src/feedback_engine/anomaly/baseline.py) despite valid oracle p-value calibration (`OraclePrior` global-null FWER = `0.0100`, `OracleLambda` = `0.0000` on `N=100` `M=100` high-rate seeds):

1. **Defect A — Hierarchy Shadowing (`estimate_empirical_bayes_priors`):** When a fine stratum (`rf:region:store_format` or `fmt:store_format`) had `< 2` stores (e.g., a single express store in `South`), legacy code wrote the dummy fallback `(default_alpha=0.5, default_beta=5.0)` into `priors[rf_key]`. Because [`build_gamma_posterior`](../../src/feedback_engine/anomaly/baseline.py#L200-L237) checks `rf_key` before `fmt_key` and `global`, single-store strata were pinned to `0.10/day` instead of borrowing strength from `store_format` or `global`. Small `n = 2..4` strata also suffered 1–3 df sample-variance collapse.
2. **Defect B — Mean-Corrupting Clipping & Unbounded Prior Precision:** Legacy code clipped `beta_0 = clip(mean_r / var_r, 0.5, 50.0)` and independently clipped `alpha_0 = clip(mean_r * beta_0, 0.1, 25.0)`. Whenever `mean_r > 0.5` and `beta_0 = 50.0`, `alpha_0` truncated to `25.0`, halving expected baseline rates (`alpha_0 / beta_0 <= 0.50` even on `1.5/day` traffic) while attaching pseudo-exposure `beta_0 = 50.0`. Worse, assigning `beta_0 = 25..50` whenever finite-sample Poisson noise pushed `var_between <= 0` gave cold-start stores (`2` history days) 25–50 days of spurious certainty.
3. **Defect C — Sub-Day Calendar Boundary Mismatch (`runner.py:140`):** `daily_total_hist` checked datetime `rec.timestamp < history_end_excl` rather than `rec.timestamp.date() < history_end_excl.date()`, potentially admitting records on the first guard-band date whose wall-clock hour preceded `max_ts.hour`.

**Minimal Targeted Resolution (Leaving All Frozen Detectors, Combination, Besag–Clifford MC, and BY Intact):**
- In [`estimate_empirical_bayes_priors`](../../src/feedback_engine/anomaly/baseline.py#L90-L157): omit undersized `rf:`/`fmt:` strata (`< min_stratum_stores = 5`) so `build_gamma_posterior` falls back cleanly through `store_format -> global`; use exposure-weighted Pearson Chi-Square between-cell moments subtracting expected Poisson sampling noise; bound precision at `max_beta = max(default_beta, 10.0)` (defaulting `var_between <= 1e-9` to `default_beta = 5.0`); and apply mean-preserving caps preserving `alpha_0 / beta_0 == mean_r`.
- In [`run_level1_pipeline`](../../src/feedback_engine/evaluation/runner.py#L138-L141): align `daily_total_hist` strictly on `rec.timestamp.date() < history_end_excl.date()`.

### Matched-Seed Before vs. After Defect Comparison (`q_BY <= 0.05`)

| Scenario (`M`) | Legacy `baseline.py` (`B`, `SeedSequence`) | Fixed `baseline.py` (`B`, Same Base Seed) | Impact |
|---|---|---|---|
| `GN-M100-HIGHRATE` (`Gamma(6,6)`) | `B=200`: **FDR=FWER=`0.1550`** `[0.1114, 0.2116]`, `FP=37`, `PH_FAR=0.001850` *(initial 100-seed probe: `0.2000`)* | `B=500`: **FDR=FWER=`0.0040`** `[0.0011, 0.0145]`, `FP=2`, `PH_FAR=0.000040` | **`46x` PH-FAR reduction; FWER `0.1550 -> 0.0040`** |
| `GN-M300-COLDSTART` (`20%` `2d` stores) | `B=200`: FDR=FWER=`0.0350` `[0.0171, 0.0705]`, `FP=7`, `PH_FAR=0.000117` *(80-seed un-capped probe: `0.0875`)* | `B=500`: FDR=FWER=`0.0120` `[0.0055, 0.0259]`, `FP=6`, `PH_FAR=0.000040` | **`2.9x` PH-FAR reduction** |
| `MX-M300-COLDSTART` (`20%` `2d` + 10 incidents) | `B=100`: FDR=`0.0260`, FWER=`0.1800` `[0.1170, 0.2667]`, `FP=19`, `PH_FAR=0.000655` | `B=200`: FDR=`0.0058`, FWER=`0.0450` `[0.0239, 0.0833]`, `FP=9`, `PH_FAR=0.000155` | **`4.2x` PH-FAR & `4.0x` FWER reduction** |
| `GN-M300-OVERDISP-CELL` (`Gamma(0.25,1.5)`) | `B=200`: FDR=FWER=`0.0200` (`FP=5`), `PH_FAR=0.000083` *(initial 80-seed un-capped probe: `0.0875`)* | `B=500`: FDR=FWER=`0.0260` `[0.0153, 0.0440]`, `FP=15`, `PH_FAR=0.000100` | Controlled strictly `< 0.05` across `500` trials |
| Readiness v1 Benchmark (`M=40`, `20` seeds, `q<=0.15`) | Reported: `Prec=0.8889`, `FDR=0.0750`, `FWER=0.2000`, `Det=1.0` | Re-verified: `Prec=0.9091`, `FDR=0.0583`, `FWER=0.1500`, `Det=1.0`, `Delay=4.0d` | Improved precision & FDR with zero recall loss |

---

## 4. Direct Marginal Null Calibration (`27,500` Draws Across `M = 300..1,200`)

Evaluating `calibrate_horizon_pvalues_with_details` (`n_simulations=400`, Besag–Clifford `h=25`, `fdr_alpha=0.05`) directly on exact Gamma–Poisson trajectories confirms every individual test p-value and `bonferroni_min_2` combination remains strictly super-uniform ($\mathbb{P}(p \le u) \le u$) across all tail cutoffs:

| Diagnostic ID (`Budget M`, `max_mc_budget`) | Posterior $(\alpha, \beta, w_s, \mu_{\text{day}})$ | Draws (`Total MC`) | $\le 0.05$ (`95% CI`) | $\le 0.01$ (`95% CI`) | $\le 0.002$ (`95% CI`) | $\le 0.0005$ (`95% CI`) |
|---|---|---|---|---|---|---|
| `MCAL-MOD-M300` (`300`, `150,784`) | `(3.0, 20.0, 1.0, 0.150)` | `5,000` (`2.74M`) | `0.02620` `[0.0221, 0.0310]` | `0.00560` `[0.0039, 0.0081]` | `0.00080` `[0.0003, 0.0021]` | `0.00040` `[0.0001, 0.0015]` |
| `MCAL-SPARSE-M300` (`300`, `150,784`) | `(0.6, 30.0, 0.5, 0.010)` | `10,000` (`5.16M`) | `0.01850` `[0.0160, 0.0213]` | `0.00610` `[0.0048, 0.0078]` | `0.00060` `[0.0003, 0.0013]` | `0.00010` `[0.0000, 0.0006]` |
| `MCAL-HIGH-M300` (`300`, `150,784`) | `(12.0, 20.0, 2.0, 1.200)` | `5,000` (`2.59M`) | `0.02740` `[0.0232, 0.0323]` | `0.00620` `[0.0044, 0.0088]` | `0.00060` `[0.0002, 0.0018]` | `0.00000` `[0.0000, 0.0008]` |
| `MCAL-MOD-M750` (`750`, `431,878`) | `(3.0, 20.0, 1.0, 0.150)` | `2,500` (`1.60M`) | `0.03360` `[0.0272, 0.0414]` | `0.00800` `[0.0052, 0.0123]` | `0.00160` `[0.0006, 0.0041]` | `0.00040` `[0.0001, 0.0023]` |
| `MCAL-MOD-M1200` (`1,200`, `736,102`) | `(3.0, 20.0, 1.0, 0.150)` | `2,500` (`1.24M`) | `0.02720` `[0.0215, 0.0343]` | `0.00320` `[0.0016, 0.0063]` | `0.00040` `[0.0001, 0.0023]` | `0.00040` `[0.0001, 0.0023]` |

---

## 5. Global-Null Full-Family Evaluations (`10` Regimes, `7,500` Datasets)

All scenarios use complete a priori $M = |S| \times |I|$ grids, weekday variation (`[0.70, 0.78, 0.85, 0.95, 1.15, 1.52, 1.05]`), mixed store sizes (`500 / 3,000 / 8,500` sq ft), `21` historical + `3` guard + `14` horizon days, and Empirical Bayes estimation from pre-horizon history only. Under global null, `FDR == FWER` identically.

| Scenario | $M$ | $B$ | `FP` | Primary `FDR = FWER @ 0.05` (`95% Wilson CI`) | Per-Hyp FAR @ `0.05` (`95% Cluster CI`) | `FWER @ 0.01` | `FWER @ 0.15` | Null `p_comb <= 0.05` | Time (`MC Sims`) |
|---|---:|---:|---:|---|---|---|---|---|---|
| `GN-M100-MOD` | `100` | `1,000` | `9` | `0.0090` `[0.0047, 0.0170]` | `0.000090` `[0.000031, 0.000149]` | `0.0010` | `0.0270` | `0.03853` (`100k`) | `31.1s` (`55.6M`) |
| `GN-M300-MOD` | `300` | `1,000` | `13` | `0.0130` `[0.0076, 0.0221]` | `0.000043` `[0.000020, 0.000067]` | `0.0010` | `0.0240` | `0.03875` (`300k`) | `110.6s` (`184.1M`) |
| `GN-M750-MOD` | `750` | `1,000` | `11` | `0.0100` `[0.0054, 0.0183]` | `0.000015` `[0.000005, 0.000024]` | `0.0000` | `0.0200` | `0.03947` (`750k`) | `284.7s` (`473.5M`) |
| `GN-M1200-MOD` | `1,200` | `1,000` | `8` | `0.0080` `[0.0041, 0.0157]` | `0.000007` `[0.000002, 0.000011]` | `0.0000` | `0.0140` | `0.03871` (`1.20M`) | `443.5s` (`769.3M`) |
| `GN-M300-SPARSE` | `300` | `1,000` | `2` | `0.0020` `[0.0005, 0.0073]` | `0.000007` `[0.000000, 0.000016]` | `0.0000` | `0.0040` | `0.04064` (`300k`) | `71.5s` (`166.0M`) |
| `GN-M100-HIGHRATE` | `100` | `500` | `2` | `0.0040` `[0.0011, 0.0145]` | `0.000040` `[0.000000, 0.000095]` | `0.0000` | `0.0320` | `0.03722` (`50k`) | `33.0s` (`27.6M`) |
| `GN-M300-OVERDISP-CELL` | `300` | `500` | `15` | `0.0260` `[0.0153, 0.0440]` | `0.000100` `[0.000044, 0.000156]` | `0.0000` | `0.0540` | `0.03529` (`150k`) | `54.2s` (`99.1M`) |
| `GN-M300-COLDSTART` | `300` | `500` | `6` | `0.0120` `[0.0055, 0.0259]` | `0.000040` `[0.000008, 0.000072]` | `0.0000` | `0.0260` | `0.04111` (`150k`) | `57.2s` (`92.8M`) |
| `GN-M300-CORR-CELL` | `300` | `500` | `4` | `0.0080` `[0.0031, 0.0204]` | `0.000027` `[0.000001, 0.000053]` | `0.0000` | `0.0200` | `0.04157` (`150k`) | `55.4s` (`94.8M`) |
| `GN-M300-DAILY-OVERDISP-MISSPEC`* | `300` | `500` | `29` | **`0.0560`** `[0.0390, 0.0797]` | `0.000193` `[0.000123, 0.000264]` | `0.0120` | `0.1140` | `0.05403` (`150k`) | `59.1s` (`119.3M`) |

\* **Model-Misspecification Scope Finding:** All 9 Gamma–Poisson global-null configurations (including correlated store/category latent factors, 20% 2-day cold-start stores, sparse rates, high rates, and `Gamma(0.25, 1.5)` heterogeneity) strictly satisfy `FWER = FDR <= 0.0260` at `q_BY <= 0.05`. `GN-M300-DAILY-OVERDISP-MISSPEC` intentionally injects **day-to-day NegBin count noise ($\phi = 2.0$)** outside the constant-$\lambda$ Gamma–Poisson model; marginal tail rate inflates to `0.05403` at `0.05` (`0.00145` vs `0.0005` — nearly `3x`), pushing global-null FWER to `0.0560`.

---

## 6. Mixed-Alternative Matrix at Primary Threshold `q_BY <= 0.05` (`23` Regimes)

### 6.1 Family Size (`M = 40..1,200`) × Alternative Density

*(Baseline DGP: `Gamma(1.5, 10.0)`, weekday variation, mixed store exposure; `14d` hist for `MX-M40-BRIDGE`, `21d` hist for `M >= 100`. Gated operational rejection `count >= 2` yielded identical `FDR` to pure `q_BY <= 0.05` across all 23 configurations.)*

| Scenario | $M$ | $M_1$ | $B$ | `TP / FP / FN / TN` | `FDR @ 0.05` (`95% CI`) | `FWER @ 0.05` (`95% Wilson CI`) | `PH-FAR @ 0.05` (`95% CI`) | Prec (dsPPV) | Recall / Det (`95% CI`) | Missed | Delay (Mean/Med/p90) | Secondary `@0.01` / `@0.15` (`FDR`, `R`) |
|---|---:|---:|---:|---|---|---|---|---|---|---|---|---|
| `MX-M40-BRIDGE` | `40` | `2` | `200` | `316 / 4 / 84 / 7,596` | `0.0092` `[0.0001, 0.0182]` | `0.0200` `[0.0078, 0.0503]` | `0.000526` `[0.000014, 0.001038]` | `0.9875` (`0.9904`) | `0.7900` `[0.7493, 0.8307]` | `0.2100` | `2.90 / 2.00 / 7.00d` | `0.0050`, `0.6725` / `0.0308`, `0.8500` |
| `MX-M100-SMALL` | `100` | `3` | `200` | `461 / 3 / 139 / 19,397` | `0.0042` `[0.0000, 0.0089]` | `0.0150` `[0.0051, 0.0432]` | `0.000155` `[0.000000, 0.000329]` | `0.9935` (`0.9958`) | `0.7683` `[0.7336, 0.8031]` | `0.2317` | `2.19 / 1.00 / 6.00d` | `0.0000`, `0.6850` / `0.0203`, `0.8067` |
| `MX-M100-MOD` | `100` | `10` | `200` | `1,686 / 8 / 314 / 17,992` | `0.0043` `[0.0014, 0.0073]` | `0.0400` `[0.0204, 0.0769]` | `0.000444` `[0.000142, 0.000747]` | `0.9953` (`0.9957`) | `0.8430` `[0.8267, 0.8593]` | `0.1570` | `2.88 / 2.00 / 7.00d` | `0.0013`, `0.7560` / `0.0158`, `0.8905` |
| `MX-M100-DENSE` | `100` | `25` | `200` | `4,385 / 21 / 615 / 14,979` | `0.0046` `[0.0025, 0.0066]` | `0.0950` `[0.0617, 0.1436]` | `0.001400` `[0.000775, 0.002025]` | `0.9952` (`0.9954`) | `0.8770` `[0.8671, 0.8869]` | `0.1230` | `2.63 / 2.00 / 6.00d` | `0.0009`, `0.8044` / `0.0194`, `0.9312` |
| `MX-M300-SMALL` | `300` | `5` | `200` | `704 / 4 / 296 / 58,996` | `0.0043` `[0.0000, 0.0088]` | `0.0200` `[0.0078, 0.0503]` | `0.000068` `[0.000002, 0.000134]` | `0.9944` (`0.9956`) | `0.7040` `[0.6755, 0.7325]` | `0.2960` | `2.61 / 2.00 / 7.00d` | `0.0018`, `0.6000` / `0.0217`, `0.7700` |
| `MX-M300-MOD` | `300` | `30` | `200` | `4,934 / 37 / 1,066 / 53,963` | `0.0071` `[0.0047, 0.0094]` | **`0.1600`** `[0.1157, 0.2171]` | `0.000685` `[0.000449, 0.000921]` | `0.9926` (`0.9929`) | `0.8223` `[0.8117, 0.8330]` | `0.1777` | `2.91 / 2.00 / 7.00d` | `0.0017`, `0.7415` / `0.0170`, `0.8760` |
| `MX-M300-DENSE` | `300` | `60` | `200` | `10,260 / 47 / 1,740 / 47,953` | `0.0045` `[0.0032, 0.0057]` | **`0.2200`** `[0.1682, 0.2824]` | `0.000979` `[0.000714, 0.001244]` | `0.9954` (`0.9955`) | `0.8550` `[0.8487, 0.8613]` | `0.1450` | `2.79 / 2.00 / 7.00d` | `0.0009`, `0.7718` / `0.0141`, `0.9038` |
| `MX-M750-SMALL` | `750` | `10` | `200` | `1,371 / 10 / 629 / 147,990` | `0.0066` `[0.0026, 0.0106]` | `0.0500` `[0.0274, 0.0896]` | `0.000068` `[0.000027, 0.000108]` | `0.9928` (`0.9934`) | `0.6855` `[0.6657, 0.7053]` | `0.3145` | `3.00 / 2.00 / 7.00d` | `0.0022`, `0.6085` / `0.0156`, `0.7485` |
| `MX-M750-MOD` | `750` | `75` | `200` | `12,076 / 60 / 2,924 / 134,940` | `0.0048` `[0.0036, 0.0060]` | **`0.2650`** `[0.2087, 0.3302]` | `0.000444` `[0.000334, 0.000555]` | `0.9951` (`0.9952`) | `0.8051` `[0.7981, 0.8121]` | `0.1949` | `2.92 / 2.00 / 7.00d` | `0.0012`, `0.7081` / `0.0137`, `0.8601` |
| `MX-M750-DENSE`† | `750` | `150` | `100` | `12,619 / 55 / 2,381 / 59,945` | `0.0043` `[0.0033, 0.0053]` | **`0.4800`** `[0.3846, 0.5768]` | `0.000917` `[0.000707, 0.001126]` | `0.9957` (`0.9957`) | `0.8413` `[0.8354, 0.8471]` | `0.1587` | `2.86 / 2.00 / 7.00d` | `0.0008`, `0.7583` / `0.0120`, `0.8917` |
| `MX-M1200-SMALL` | `1,200` | `15` | `200` | `2,075 / 13 / 925 / 236,987` | `0.0055` `[0.0024, 0.0086]` | `0.0600` `[0.0347, 0.1019]` | `0.000055` `[0.000024, 0.000086]` | `0.9938` (`0.9945`) | `0.6917` `[0.6755, 0.7078]` | `0.3083` | `2.91 / 2.00 / 7.00d` | `0.0005`, `0.5973` / `0.0157`, `0.7453` |
| `MX-M1200-MOD`† | `1,200` | `100` | `100` | `7,923 / 43 / 2,077 / 109,957` | `0.0053` `[0.0037, 0.0068]` | **`0.3400`** `[0.2546, 0.4372]` | `0.000391` `[0.000274, 0.000508]` | `0.9946` (`0.9947`) | `0.7923` `[0.7843, 0.8003]` | `0.2077` | `2.97 / 2.00 / 7.00d` | `0.0005`, `0.7071` / `0.0143`, `0.8490` |
| `MX-M1200-DENSE`† | `1,200` | `200` | `60` | `10,041 / 35 / 1,959 / 59,965` | `0.0035` `[0.0022, 0.0047]` | **`0.4000`** `[0.2857, 0.5263]` | `0.000583` `[0.000373, 0.000793]` | `0.9965` (`0.9965`) | `0.8367` `[0.8306, 0.8429]` | `0.1633` | `2.67 / 2.00 / 7.00d` | `0.0003`, `0.7519` / `0.0112`, `0.8853` |

† Compute-bounded below `B = 200` (`4.62B`, `4.97B`, and `6.00B` MC draws respectively; exact 95% Wilson FWER and MC SE CIs reported).
Note that empirical **FDR stays strictly controlled (`0.0035–0.0092`, well below `0.05`) even as empirical FWER climbs to `0.22–0.48` on dense matrices** — a fundamental mathematical property of BY FDR vs. Bonferroni FWER control. Notice also at `0.15`, precision remains high under strong signals, while FWER rises cleanly (`0.8833` in `MX-M1200-DENSE`).

---

## 7. Incident Strength, Mechanism & Operational Stress Regimes (`M = 300`, `B = 200`)

| Scenario (`M=300, B=200`) | $M_1$ | `TP / FP / FN / TN` | `FDR @ 0.05` (`95% CI`) | `FWER @ 0.05` (`95% CI`) | `PH-FAR @ 0.05` | Prec | Recall (`95% CI`) | Missed | Delay (Mean/Med) | `@0.01` / `@0.15` (`FDR`, `R`) |
|---|---:|---|---|---|---|---|---|---|---|---|
| `MX-M300-STRONG-BURST` | `10` | `1,635 / 6 / 365 / 57,994` | `0.0033` `[0.0006, 0.0061]` | `0.0300` `[0.0138, 0.0639]` | `0.000103` | `0.9963` | `0.8175` `[0.8001, 0.8349]` | `0.1825` | `1.01 / 1.00d` | `0.0005`, `0.7540` / `0.0118`, `0.8630` |
| `MX-M300-STRONG-GRADUAL` | `10` | `1,418 / 12 / 582 / 57,988` | `0.0074` `[0.0033, 0.0116]` | `0.0600` `[0.0347, 0.1019]` | `0.000207` | `0.9916` | `0.7090` `[0.6888, 0.7292]` | `0.2910` | `5.22 / 6.00d` | `0.0015`, `0.5825` / `0.0197`, `0.7790` |
| `MX-M300-WEAK` *(weak-only)* | `10` | `493 / 5 / 1,507 / 57,995` | **`0.0056`** `[0.0005, 0.0107]` | `0.0250` `[0.0107, 0.0572]` | `0.000086` | `0.9900` | `0.2465` `[0.2250, 0.2680]` | **`0.7535`** | `3.65 / 2.00d` | `0.0010`, `0.1435` / `0.0163`, `0.3075` |
| `MX-M300-STRATIFIED` *(4+4+4)* | `12` | `1,446 / 9 / 954 / 57,591` | `0.0049` `[0.0017, 0.0081]` | `0.0450` `[0.0239, 0.0833]` | `0.000156` | `0.9938` | `0.6025` `[0.5822, 0.6228]` | `0.3975` | `3.04 / 2.00d` | `0.0005`, `0.5112` / `0.0215`, `0.6704` |
| `MX-M300-SPARSE` | `10` | `1,800 / 7 / 200 / 57,993` | `0.0035` `[0.0009, 0.0061]` | `0.0350` `[0.0171, 0.0705]` | `0.000121` | `0.9961` | `0.9000` `[0.8855, 0.9145]` | `0.1000` | `2.43 / 2.00d` | `0.0005`, `0.8500` / `0.0087`, `0.9285` |
| `MX-M300-HIGHRATE` | `10` | `1,360 / 13 / 640 / 57,987` | `0.0082` `[0.0038, 0.0125]` | `0.0650` `[0.0384, 0.1080]` | `0.000224` | `0.9905` | `0.6800` `[0.6580, 0.7020]` | `0.3200` | `2.52 / 2.00d` | `0.0015`, `0.6195` / `0.0169`, `0.7215` |
| `MX-M300-COLDSTART` | `10` | `1,343 / 9 / 657 / 57,991` | `0.0058` `[0.0020, 0.0097]` | `0.0450` `[0.0239, 0.0833]` | `0.000155` | `0.9933` | `0.6715` `[0.6493, 0.6937]` | `0.3285` | `3.05 / 2.00d` | `0.0000`, `0.5745` / `0.0295`, `0.7460` |
| `MX-M300-OVERDISP-CELL` | `10` | `1,564 / 25 / 436 / 57,975` | `0.0134` `[0.0083, 0.0185]` | `0.1200` `[0.0820, 0.1723]` | `0.000431` | `0.9843` | `0.7820` `[0.7620, 0.8020]` | `0.2180` | `2.68 / 2.00d` | `0.0028`, `0.7035` / `0.0315`, `0.8295` |
| `MX-M300-CORR-SHOCKS` | `15` | `2,430 / 24 / 570 / 56,976` | `0.0090` `[0.0053, 0.0126]` | `0.1100` `[0.0738, 0.1609]` | `0.000421` | `0.9902` | `0.8100` `[0.7940, 0.8260]` | `0.1900` | `2.75 / 2.00d` | `0.0016`, `0.7327` / `0.0312`, `0.8590` |
| `MX-M300-DAILY-OVERDISP-MISSPEC`* | `10` | `1,415 / 52 / 585 / 57,948` | **`0.0314`** `[0.0223, 0.0404]` | **`0.2150`** `[0.1637, 0.2770]` | `0.000897` | `0.9646` | `0.7075` `[0.6867, 0.7283]` | `0.2925` | `2.87 / 2.00d` | `0.0163`, `0.6280` / **`0.0626`**, `0.7655` |

### Stratified Breakdown Inside `MX-M300-STRATIFIED` (`M=300`, `B=200`, `4` Burst + `4` Gradual + `4` Weak)

| Incident Group | `TP / Total` | Recall (`95% Wilson CI`) | Missed-Incident Rate | Mean / Median Delay |
|---|---|---|---|---|
| `strong` (`sudden_burst + gradual_drift`) | `1,213 / 1,600` | `0.7581` `[0.7365, 0.7785]` | `0.2419` | `2.95 / 2.00d` |
| `sudden_burst` | `645 / 800` | `0.8063` `[0.7774, 0.8321]` | `0.1937` | `1.01 / 1.00d` |
| `gradual_drift` | `568 / 800` | `0.7100` `[0.6776, 0.7404]` | `0.2900` | `5.15 / 6.00d` |
| `weak` (`weak_burst + weak_drift`) | `233 / 800` | `0.2913` `[0.2608, 0.3237]` | `0.7087` | `3.53 / 2.00d` |
| `weak_burst` | `99 / 412` | `0.2403` `[0.2016, 0.2838]` | `0.7597` | `1.18 / 1.00d` |
| `weak_drift` | `134 / 388` | `0.3454` `[0.2998, 0.3940]` | `0.6546` | `5.26 / 6.00d` |

*(Isolated `weak`-only FDR is directly bounded in `MX-M300-WEAK`: `0.0056 [0.0005, 0.0107]`, showing conservative FDR holds even when near-boundary weak incidents miss ~75% of subtle alerts.)*

---

## 8. Statistical Assumptions Verification Summary

| Assumption / Invariant | Verification Method & Code Path | Observed Outcome |
|---|---|---|
| Individual horizon p-values valid under null | `MCAL-*` (`N=2,500–10,000`) & `3.0M+` simulated nulls in `GN-*` / `MX-*` | Strictly super-uniform (`p_comb <= 0.05` around `0.0185–0.0416`, `<= 0.0005` around `0.0000–0.00078`) on well-specified GP data. |
| Adaptive Besag–Clifford calibration | [`multiple_testing.py`](../../src/feedback_engine/anomaly/multiple_testing.py) (`h=25`, `N1=400`, `2x` BY budget) | Scales to `max_mc_budget = 736,102` (`M=1,200`) with zero Type-I inflation. |
| Complete pre-defined hypothesis family | [`runner.py`](../../src/feedback_engine/evaluation/runner.py#L112-L115), [`test_hardening_regression.py`](../../tests/test_hardening_regression.py) | Strict `|S| × |I|` family locked prior to inspecting counts. |
| Valid BY inputs & cross-cell dependence | `GN-M300-CORR-CELL`, `MX-M300-CORR-SHOCKS`, EB defect fix + [`test_statistical_anomaly.py`](../../tests/test_statistical_anomaly.py) | Post-EB-fix BY inputs strictly valid across correlated cells (`FDR=0.0080–0.0090`); broken pre-fix EB clipping/shadowing repaired and covered by unit tests. |
| Overlapping rolling-window dependence | Joint MC null + analytical `min(1, n_win * min_bp)` bound over `[2, 3]`d windows & `bonferroni_min_2` | Empirically verified super-uniform across `27,500` targeted tail draws. |
| Historical baseline excludes current horizon | `test_guard_band_and_horizon_excluded_from_baseline_and_weekday_estimates` | Horizon spikes cause `0.0` change in `expected_rate_daily` across all `(store, issue)` hypotheses. |
| Three-day guard band preserved | [`runner.py#L130-L141`](../../src/feedback_engine/evaluation/runner.py#L130-L141) + sub-day boundary regression test | Fixed partial-day weekday check (`rec.timestamp.date() < history_end_excl.date()`); 30 guard-day spikes leave baselines invariant. |
| Consistent exposure weight application | `w_s * gamma_{d(t)}` verified identically across `baseline.py`, `detectors.py`, `multiple_testing.py`, `runner.py` | Express (`500` sq ft) through flagship (`8,500` sq ft) stores calibrated uniformly without flagship false-alarm bias. |

---

## 9. Runtime, Resource Footprint, Reproducibility & Honest Limitations

### Runtime & Hardware Metadata
- **Host / Dependencies:** `macOS-26.5.2-arm64-arm-64bit` (`arm64`, `10` CPU cores), Python `3.11.18`, `numpy 2.4.6`, `scipy 1.17.1`, `polars 2.2.0`, `pyyaml 6.0.4`.
- **Campaign Totals (`outputs/benchmarks/stat_v2/statistical_validation_v2_summary.json`):** `33` scenarios + `5` marginal diagnostics = **`11,760` independent outer datasets**, **`29,997,859,014` (`~30.00` billion) Monte Carlo trajectories**, **`3,659.23s` summed execution wall-time** (8 worker processes per scenario; individual scenario peak RSS **`139.9–198.7 MiB`** via `resource.getrusage`).
- **Distinction from 40k Benchmark:** These simulations run purely on Stage 5 count tensors (`store × issue × day`) to test statistical error rates up to `B = 1,000` datasets; end-to-end text ingestion + MuRIL/TF-IDF + classification + PDF timing at `40,000` records is benchmarked separately in [`docs/PRE_ROUND2_READINESS_REPORT.md`](../PRE_ROUND2_READINESS_REPORT.md).
- **Exact Reproduction Command:**
  ```bash
  .venv/bin/python scripts/run_statistical_validation_v2.py --workers 8 --out-dir outputs/benchmarks/stat_v2
  ```
  All dataset seeds are deterministically spawned from scenario `base_seed` values (`30100–41600`, full seed bounds archived per scenario in `statistical_validation_v2_summary.json`).

### Remaining Limitations & Inconclusive Conclusions
1. **Compute-Bounded Large/Dense Mixed Replications:** While all principal global-null families up to `M=1,200` reached `B = 1,000` (`443.5s` for `GN-M1200-MOD`), ultra-dense alternative sweeps ran `B = 100` (`MX-M750-DENSE`, `MX-M1200-MOD`) and `B = 60` (`MX-M1200-DENSE`, `401.7s`, `6.00B` draws). Exact 95% CIs are wider for FWER on `MX-M1200-DENSE` (`[0.2857, 0.5263]`), though FDR precision remains tight (`0.0035 [0.0022, 0.0047]`).
2. **Sensitivity to Intra-Day Overdispersion:** As demonstrated in `GN/MX-M300-DAILY-OVERDISP-MISSPEC` (`phi = 2.0`), real feedback exhibiting severe day-to-day burstiness beyond stationary Poisson conditional variance will inflate FWER (`0.0560` null, `0.2150` mixed) and borderline FDR (`0.0626` at `0.15`); Round 2 deployment should audit `validate_historical_baseline` Poisson deviance before relying on tight asymptotics.
3. **Unmeasured Real-World Interactions:** Real-world classifier misclassification leakage across categories, unverified `DUPLICATE_CANDIDATE` burst dynamics, and unseen Round 2 organiser store footfall distributions (`exposure_weight` vs `store_size` proxy) remain **`NOT EVALUATED — NO VALID RT-05 LABELS`**.
