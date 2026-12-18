# QUALITY GATE 2 — Statistical Calibration and Overdispersion Audit

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Gate Verdict:** **`CONDITIONAL PASS`** — Zero implementation defects were found in the frozen Level 1 Stage 5 statistical code, and all **well-specified Gamma–Poisson** global-null and mixed-alternative regimes strictly control `FDR` and `FWER` below the configured production threshold (`q_BY <= 0.05`). Calibration is **conditional on conditional-Poisson daily dispersion**: extra-Poisson day-to-day count overdispersion breaks nominal guarantees in both `NegBin` rolling burst and `Poisson` LLR-CUSUM detectors (even under an exact Oracle rate), inflating `NB2 phi = 2.0` null FWER to `0.0560–0.0780` at moderate rates (`0.15/day`) and `0.7550` at high rates (`1.0/day`), and breaking even mixed-alternative `BY` FDR (`0.1527–0.2258`) under uniform `Linear-VMR >= 1.5`.
>
> **Provenance Notice:** All `39` full-family simulation scenarios (`25,700` datasets), `17` direct marginal/Oracle diagnostics (`136,000` single-hypothesis draws), and `120` one-year (`3,120`-horizon) repeated-testing simulations (`22,459,501,996` total Monte Carlo trajectories; `4,716.09s` wall time) are **`SYNTHETIC_DEV_ONLY`** parametric evaluations executed cleanly via [`scripts/run_statistical_calibration_audit.py`](../../scripts/run_statistical_calibration_audit.py). Real organiser `RT-05` daily arrival dispersion remains **`NOT EVALUATED ON REAL RT-05 DATA`**.

---

## 1. Executive Summary & Gate Decision

1. **Production Thresholds Verified Without Alteration:** Inspected [`configs/stats.yaml`](../../configs/stats.yaml), [`configs/exposure.yaml`](../../configs/exposure.yaml), [`src/feedback_engine/evaluation/runner.py`](../../src/feedback_engine/evaluation/runner.py), [`src/feedback_engine/routing/escalation.py`](../../src/feedback_engine/routing/escalation.py), and [`src/feedback_engine/anomaly/`](../../src/feedback_engine/anomaly/__init__.py). No statistical formulas, priors, detectors, Besag–Clifford stopping rules, Bonferroni combination, or `BY` cutoffs were changed. Primary FDR control runs at **`multiple_testing.fdr_alpha = 0.05`** (`escalation_gates.high_q_threshold = 0.05`), while **`escalation_gates.medium_q_threshold = 0.15`** (`watchlist_alpha = 0.15`) continues to admit `MEDIUM_OPERATIONAL` escalations when `independent_report_count >= 2`.
2. **Well-Specified Gamma–Poisson Calibration (`PASS`):** Across `11` well-specified GP global-null regimes (`M = 100, 300, 750, 1,200`; flat and weekday curves; `17x` exposure heterogeneity; `20%` `2`-day cold-start stores; static store/category latent correlation; sparse `0.0125/d`, moderate `0.15/d`, high `1.0/d`, and rich `60`-day baselines; plus `shape = 4.0` shared same-day store shocks), global-null `FDR == FWER` stayed strictly bounded at **`0.0020–0.0190`** (`q_BY <= 0.05`), with uniform false-alert allocation across Express (`0.000056`), Standard (`0.000053`), and Flagship (`0.000050`) stores. Across all `13` GP/correlated mixed-alternative regimes, empirical FDR stayed **`0.0025–0.0203 <= 0.05`** with strong-incident recall `0.7455–0.9175` (mean delay `2.41–2.88d`).
3. **Exact Reproduction & Diagnosis of `phi = 2.0` Overdispersion (`GN-M300-DAILY-OVERDISP-MISSPEC`):**
   - Exact seed reproduction (`AUD-REPRO-PHI2-500`, `B = 500`, `base_seed = 31000`) matched [`docs/verification/STATISTICAL_VALIDATION_V2.md`](./STATISTICAL_VALIDATION_V2.md) bit-for-bit: `FP = 29`, `28 / 500` datasets rejected, **`FDR = FWER = 0.0560`** (`95%` Wilson CI `[0.0390, 0.0797]`), `PH-FAR = 0.000193`, `119,334,362` MC sims.
   - Independent `B = 2,000` expansion (`AUD-GN-M300-NB2-PHI2-2K`, `base_seed = 61001`, `468,090,141` sims) measured **`FDR = FWER = 0.0580`** (`116 / 2,000`, `95%` Wilson CI `[0.0486, 0.0691]`), with `PH-FAR = 0.000205` (`3.9x` the GP null `0.000053`). Similar inflation appeared at `M = 100` (`0.0660`, `B = 1,000`) and `M = 750` (`0.0780`, `B = 500`).
4. **Root-Cause Proof — Model Misspecification, Not Code Bug:**
   - **Oracle Fixed-$\lambda$ Isolation:** Eliminating EB estimation, weekday estimation, and posterior uncertainty (`alpha = 150,000, beta = 1,000,000` for exact known $\lambda = 0.15/\text{day}$) kept GP tails calibrated (`p_comb <= 0.05 = 0.0260`, `<= 0.0005 = 0.0003`) while `Linear-VMR = 2.0` still exploded (`p_comb <= 0.05 = 0.1236`, `<= 0.0005 = 0.0267` — **`53x` nominal**).
   - **Why `phi = 2.0` Concentrated in Flagship Stores and High-Rate Baselines:** Under the intra-day NegBin2 DGP ($\tilde{\mu}_t \sim \text{Gamma}(\phi, \mu_t/\phi)$, $Y_t \sim \text{Poisson}(\tilde{\mu}_t)$), daily conditional variance is $\text{Var}(Y_t \mid \lambda) = \mu_t + \mu_t^2 / \phi$, so $\text{VMR} = 1 + \mu_t / \phi$. In the 10-store `M=300` panel at `0.15/day` base intensity and `phi = 2.0`, Express stores (`500` sq ft, `w_s = 0.1493`, `mu = 0.0224/d`) stay near Poisson (`PH-FAR = 0.000011`), while Flagship stores (`8,500` sq ft, `w_s = 2.5373`, `mu = 0.3806/d`, Saturday `0.5785/d`) generate **`58.5%` of all false discoveries** (`72 / 123`, `PH-FAR = 0.000600` — **`54x` Express**). At high baseline rate `1.0/day` (`AUD-GN-M100-HIGH-NB2-PHI2`), the exact same `phi = 2.0` lifts `FWER` from `0.0100` (GP) to **`0.7550`** (`PH-FAR = 0.06765` in flagship cells)!
5. **Horizon vs Repeated-Testing Scope:** `q_BY <= 0.05` guarantees per-14-day-horizon FDR control. Over `120` independent simulated years of `26` consecutive non-overlapping 14-day horizons (`M = 100`), GP per-horizon FWER averaged `0.0093` (`[0.0065, 0.0133]`), accumulating cleanly to **`0.2250`** (`[0.1595, 0.3076]`) annual cumulative probability of $\ge 1$ false alert horizon (`0.258` mean FPs/year).

### Gate Verdict Breakdown Against Completion Criteria

| Completion Criterion | Audit Result | Verdict |
|---|---|---|
| 1. Strict global-null `FDR = FWER <= 0.05` at `q_BY <= 0.05` under GP assumptions | `0.0020–0.0190` across all `11` well-specified GP/correlated/cold-start/exposure regimes (`M = 100..1,200`) | **PASS** |
| 2. Mixed-alternative FDR control & practical power at `q_BY <= 0.05` | `FDR = 0.0025–0.0203` (`< 0.05`) across all `13` GP/cluster regimes; strong recall `0.7455–0.9175` | **PASS (GP)** / **CONDITIONAL (VMR)** |
| 3. All 10 pipeline components verified defect-free via Oracle + isolated diagnostics | Zero bugs found; Oracle fixed-$\lambda$ proves `NB2/VMR` inflation is inherent conditional-Poisson misspecification | **PASS** |
| 4. Clear failure envelope quantified across overdispersion strengths & baseline volumes | Bounded cleanly: mild `NB2 phi=5` safe (`0.0230`), `phi=2.0` fails weakly at mod rate (`0.0580–0.0780`) and severely at `1.0/d` (`0.7550`); `VMR >= 1.25` fails (`0.1440–0.9350`), `VMR >= 1.5` breaks mixed FDR (`0.1527`) | **PASS (Quantified)** |
| 5. Overall Production Readiness of Stage 5 Statistics | Production-ready for Gamma–Poisson arrivals with `HIGH` (`q <= 0.05`) gating; requires intake dispersion monitoring (`phi_hat_Pearson <= 1.25`) & stricter caution on `MEDIUM` (`0.05 < q <= 0.15`) + overdispersed high-volume streams | **`CONDITIONAL PASS`** |

---

## 2. Frozen Production Statistical Configuration Audited

Verified directly across [`configs/stats.yaml`](../../configs/stats.yaml), [`configs/exposure.yaml`](../../configs/exposure.yaml), [`src/feedback_engine/evaluation/runner.py`](../../src/feedback_engine/evaluation/runner.py), and [`src/feedback_engine/routing/escalation.py`](../../src/feedback_engine/routing/escalation.py) before running any simulation:

| Parameter / Component | Exact Configured Value | Source Reference | Audit Notes |
|---|---|---|---|
| **Primary BY FDR Threshold** | `fdr_alpha: 0.05` (`high_q_threshold: 0.05`) | [`configs/stats.yaml`](../../configs/stats.yaml#L25-L31) | Triggers `HIGH_OPERATIONAL` SLA (`SeverityLevel.HIGH`) |
| **Secondary Watchlist / Medium Escalation Threshold** | `watchlist_alpha: 0.15` (`medium_q_threshold: 0.15`) | [`configs/stats.yaml`](../../configs/stats.yaml#L26-L32), [`escalation.py`](../../src/feedback_engine/routing/escalation.py#L142-L153) | **Audited Separation:** Admits `OPERATIONAL_ESCALATION` (`MEDIUM_OPERATIONAL`) as a permissive screening tier (`0.05 < q_BY <= 0.15`) when `count >= 2`; **never carries the `5%` BY FDR claim** (`validated_5pct_by_fdr = False` in `statistical_evidence`, distinct UI/PDF labels) |
| **Volume & Actionability Gates** | `min_independent_actionable_reports: 2`, `actionability_threshold_tau: 0.65` | [`configs/stats.yaml`](../../configs/stats.yaml#L29-L33) | Operational gate checked separately alongside pure statistical rejection |
| **Hypothesis Family Definition** | Pre-defined closed grid $M = \|S\| \times \|I\|$ | [`runner.py`](../../src/feedback_engine/evaluation/runner.py#L113-L116) | Includes zero-count pairs; verified permutation & pruning invariant |
| **Horizon, Guard Band, History Split** | `fixed_horizon_days: 14`, `guard_band_days: 3`, `min_history_days: 7` | [`configs/stats.yaml`](../../configs/stats.yaml#L7), [`runner.py`](../../src/feedback_engine/evaluation/runner.py#L129-L135) | Guard band + horizon strictly excluded on calendar date boundary |
| **Baseline Model & EB Moments** | Conjugate Gamma–Poisson; `default_prior: (0.5, 5.0)`, `max_beta = 10.0`, `min_stratum_stores = 5` | [`baseline.py`](../../src/feedback_engine/anomaly/baseline.py#L174-L243) | Hierarchy `region_format -> store_format -> global` with mean-preserving bounds |
| **Weekday Adjustments** | `weekday_factor` bounds `[0.25, 3.0]`, mean strictly `1.0` | [`baseline.py`](../../src/feedback_engine/anomaly/baseline.py#L168-L171) | Estimated strictly on pre-guard-band history |
| **Detectors** | NegBin predictive burst (`rolling_window_days: [2, 3]`), Poisson LLR-CUSUM (`kappa: 3.5`, `min_mu0: 0.005`) | [`detectors.py`](../../src/feedback_engine/anomaly/detectors.py#L1-L131) | Both assume conditional Poisson daily variance $\mu_t$ given $\lambda_{s,i}$ |
| **MC Calibration & Combination** | `monte_carlo_null_simulations: 400`, Besag–Clifford `h=25`, `max_budget = max(400, 2*ceil(2*M*H_M/0.05))`, `bonferroni_min_2` | [`multiple_testing.py`](../../src/feedback_engine/anomaly/multiple_testing.py#L73-L253) | Scales `max_budget` from `13,692` (`M=40`) to `736,102` (`M=1,200`) |
| **Exposure Proxy** | `exposure_field: "store_size"` (`is_proxy: true`) | [`configs/exposure.yaml`](../../configs/exposure.yaml#L1-L29) | Weights normalized to mean `1.0` across stores (`w_s = size / mean(size)`) |

---

## 3. Exact Reproduction & Expansion of `phi = 2.0` (`GN-M300-DAILY-OVERDISP-MISSPEC`)

| Scenario (`M`, `phi_NB2`) | `B` (Datasets) | `FP` / `Datasets >= 1` | `FDR == FWER @ 0.05` (`95% Wilson CI`) | Exact `FDR == FWER`? | `PH-FAR @ 0.05` (`95% CI`) | `@0.01` / `@0.15` FWER | Flagship FP Share (`PH-FAR Flag / Expr`) | `MC Sims` (`Runtime`) |
|---|---:|---:|---|---|---|---:|---:|---|
| `AUD-REPRO-PHI2-500` (`300`, `2.0`, seed `31000`) | `500` | `29` / `28` | **`0.0560`** `[0.0390, 0.0797]` | `True` (`0.056 == 0.056`) | `0.000193` `[0.000123, 0.000264]` | `0.0120` / `0.1140` | `20/29 = 69.0%` (`0.000667 / 0.000044`) | `119.3M` (`63.2s`) |
| `AUD-GN-M300-NB2-PHI2-2K` (`300`, `2.0`, seed `61001`) | `2,000` | `123` / `116` | **`0.0580`** `[0.0486, 0.0691]` | `True` (`0.058 == 0.058`) | `0.000205` `[0.000168, 0.000242]` | `0.0155` / `0.1180` | `72/123 = 58.5%` (`0.000600 / 0.000011`) | `468.1M` (`244.3s`) |
| `AUD-GN-M100-NB2-PHI2` (`100`, `2.0`) | `1,000` | `71` / `66` | **`0.0660`** `[0.0522, 0.0831]` | `True` (`0.066 == 0.066`) | `0.000710` `[0.000539, 0.000881]` | `0.0160` / `0.1100` | `47/71 = 66.2%` (`0.002350 / 0.000133`) | `66.2M` (`44.5s`) |
| `AUD-GN-M750-NB2-PHI2` (`750`, `2.0`)† | `500` | `42` / `39` | **`0.0780`** `[0.0576, 0.1049]` | `True` (`0.078 == 0.078`) | `0.000112` `[0.000077, 0.000147]` | `0.0320` / `0.1440` | `26/42 = 61.9%` (`0.000289 / 0.000010`) | `342.5M` (`146.3s`) |
| `AUD-GN-M100-HIGH-NB2-PHI2` (`100`, `2.0`, **`1.0/d`**) | `1,000` | `1,779` / `755` | **`0.7550`** `[0.7274, 0.7806]` | `True` (`0.755 == 0.755`) | **`0.017790`** `[0.016767, 0.018813]` | `0.4260` / `0.8760` | `1,353/1,779 = 76.1%` (**`0.067650`** / `0.000533`) | `224.1M` (`91.8s`) |

† *`AUD-GN-M750-NB2-PHI2` bounded at `B = 500` for compute budget (`342.5M` draws); exact 95% Wilson CI reported.*

**Key Takeaways:**
- **`0.0560` Is Not Monte Carlo Luck:** Across an independent `B = 2,000` sample (`468.1M` trajectories), `M = 300`, `NB2 phi = 2.0` stabilizes at **`0.0580`** (`[0.0486, 0.0691]`), while `M = 100` (`0.0660 [0.0522, 0.0831]`) and `M = 750` (`0.0780 [0.0576, 0.1049]`) strictly exceed `0.05` across their lower 95% confidence bounds too.
- **Volume-Dependent Non-Invariance of NB2 Misspecification:** Because NB2 daily variance satisfies $\text{Var}(Y_t \mid \lambda) = \mu_t + \mu_t^2 / \phi$, excess dispersion scales quadratically with $\mu_t$. Thus raising baseline count rate from `0.15/day` (`Gamma(1.5, 10)`) to `1.0/day` (`Gamma(6, 6)`) at identical `phi = 2.0` explodes global-null FWER from `0.0660` to **`0.7550`**, while well-specified high-rate GP stays at **`0.0100`** (`AUD-GN-M100-HIGH-GP`).

---

## 4. Deep Root-Cause Diagnostics (All 10 System Components)

### 4.1 Marginal Detector Calibration & Oracle Fixed-$\lambda$ Isolation (`N = 8,000` Draws Each)

Every configuration evaluates `calibrate_horizon_pvalues_with_details` (`n_simulations=400`, Besag–Clifford `h=25`, budget `M=300`, `alpha=0.05`) directly on single hypotheses, separately logging **`p_cusum`**, **`p_burst_horizon`**, and **`p_comb = min(1, 2 * min(p_cusum, p_burst_horizon))`** plus Spearman rank correlation between $-\log_{10}(p_{\text{cusum}})$ and $-\log_{10}(p_{\text{burst\_h}})$:

| Diagnostic ID (`DGP`, $\mu_{\text{day}}$) | $\rho_{\text{Spearman}}$ | `BC Stop` | `@0.05` (`C / B / Comb [95% CI]`) | `@0.01` (`C / B / Comb`) | `@0.002` (`C / B / Comb`) | `@0.0005` (`C / B / Comb [95% CI]`) |
|---|---:|---:|---|---|---|---|
| `MDIAG-GP-MOD` (`Exact GP`, `0.150/d`) | `0.977` | `1.0000` | `0.0485 / 0.0299 / 0.0281` `[0.0247, 0.0320]` | `0.0076 / 0.0064 / 0.0050` | `0.0010 / 0.0000 / 0.0004` | `0.0003 / 0.0000 / 0.0001` `[0.0000, 0.0007]` |
| `MDIAG-GP-FLAGSHIP` (`Exact GP`, `0.319/d`) | `0.967` | `0.9999` | `0.0394 / 0.0264 / 0.0230` `[0.0199, 0.0265]` | `0.0069 / 0.0049 / 0.0047` | `0.0016 / 0.0006 / 0.0009` | `0.0006 / 0.0001 / 0.0004` `[0.0001, 0.0011]` |
| `MDIAG-GP-SPARSE` (`Exact GP`, `0.006/d`) | `1.000` | `0.9999` | `0.0092 / 0.0034 / 0.0088` `[0.0069, 0.0110]` | `0.0083 / 0.0027 / 0.0041` | `0.0011 / 0.0000 / 0.0005` | `0.0003 / 0.0000 / 0.0001` `[0.0000, 0.0007]` |
| `MDIAG-GP-HIGH` (`Exact GP`, `1.200/d`) | `0.883` | `0.9996` | `0.0462 / 0.0428 / 0.0280` `[0.0246, 0.0318]` | `0.0091 / 0.0076 / 0.0066` | `0.0022 / 0.0008 / 0.0018` | `0.0010 / 0.0001 / 0.0004` `[0.0001, 0.0011]` |
| **`MDIAG-ORACLE-LAM-GP`** (`Known lambda`, `0.150/d`) | `0.958` | `0.9998` | `0.0473 / 0.0354 / 0.0260` `[0.0227, 0.0297]` | `0.0096 / 0.0049 / 0.0056` | `0.0021 / 0.0004 / 0.0011` | `0.0005 / 0.0004 / 0.0003` `[0.0001, 0.0009]` |
| **`MDIAG-ORACLE-LAM-NB2-PHI2`** (`Known lambda`, `NB2 phi=2.0`) | `0.967` | `0.9996` | `0.0606 / 0.0511 / 0.0336` `[0.0299, 0.0378]` | `0.0135 / 0.0120 / 0.0107` | `0.0025 / 0.0010 / 0.0020` | `0.0010 / 0.0010 / 0.0006` `[0.0003, 0.0015]` |
| **`MDIAG-ORACLE-LAM-VMR2`** (`Known lambda`, `VMR=2.0`) | `0.989` | `0.9830` | **`0.1776 / 0.1716 / 0.1236`** `[0.1166, 0.1310]` | **`0.0930 / 0.0907 / 0.0815`** | **`0.0503 / 0.0398 / 0.0481`** | **`0.0281 / 0.0398 / 0.0267`** `[0.0234, 0.0305]` |
| `MDIAG-NB2-MOD-PHI5.0` (`NB2 phi=5.0`, `0.150/d`) | `0.976` | `1.0000` | `0.0539 / 0.0364 / 0.0356` `[0.0318, 0.0399]` | `0.0111 / 0.0084 / 0.0071` | `0.0013 / 0.0003 / 0.0008` | `0.0003 / 0.0003 / 0.0001` `[0.0000, 0.0007]` |
| `MDIAG-NB2-MOD-PHI2.0` (`NB2 phi=2.0`, `0.150/d`) | `0.979` | `0.9998` | `0.0596 / 0.0449 / 0.0405` `[0.0364, 0.0450]` | `0.0136 / 0.0135 / 0.0118` | `0.0031 / 0.0019 / 0.0031` | `0.0010 / 0.0019 / 0.0011` `[0.0006, 0.0021]` |
| `MDIAG-NB2-MOD-PHI1.5` (`NB2 phi=1.5`, `0.150/d`) | `0.979` | `0.9996` | `0.0664 / 0.0530 / 0.0461` `[0.0417, 0.0509]` | `0.0185 / 0.0166 / 0.0144` | `0.0034 / 0.0018 / 0.0030` | `0.0010 / 0.0018 / 0.0013` `[0.0007, 0.0023]` |
| `MDIAG-NB2-MOD-PHI0.75` (`NB2 phi=0.75`, `0.150/d`) | `0.983` | `0.9989` | `0.0722 / 0.0600 / 0.0550` `[0.0502, 0.0602]` | `0.0214 / 0.0257 / 0.0192` | `0.0045 / 0.0047 / 0.0060` | `0.0015 / 0.0047 / 0.0020` `[0.0012, 0.0032]` |
| `MDIAG-NB2-FLAGSHIP-PHI2.0` (`NB2 phi=2.0`, `0.319/d`) | `0.967` | `0.9991` | `0.0721 / 0.0573 / 0.0534` `[0.0487, 0.0585]` | `0.0149 / 0.0175 / 0.0149` | `0.0040 / 0.0051 / 0.0037` | `0.0014 / 0.0014 / 0.0013` `[0.0007, 0.0023]` |
| **`MDIAG-NB2-HIGH-PHI2.0`** (`NB2 phi=2.0`, `1.200/d`) | `0.926` | `0.9978` | **`0.1605 / 0.1416 / 0.1151`** `[0.1083, 0.1223]` | **`0.0565 / 0.0610 / 0.0471`** | **`0.0165 / 0.0189 / 0.0187`** | **`0.0060 / 0.0106 / 0.0111`** `[0.0090, 0.0137]` |
| `MDIAG-VMR-MOD-1.25` (`VMR=1.25`, `0.150/d`) | `0.984` | `0.9994` | `0.0771 / 0.0616 / 0.0566` `[0.0518, 0.0619]` | `0.0184 / 0.0225 / 0.0190` | `0.0041 / 0.0036 / 0.0051` | `0.0014 / 0.0036 / 0.0013` `[0.0007, 0.0023]` |
| `MDIAG-VMR-MOD-1.50` (`VMR=1.50`, `0.150/d`) | `0.987` | `0.9988` | `0.0966 / 0.0912 / 0.0786` `[0.0729, 0.0847]` | `0.0267 / 0.0390 / 0.0293` | `0.0069 / 0.0073 / 0.0088` | `0.0024 / 0.0073 / 0.0034` `[0.0023, 0.0049]` |
| `MDIAG-VMR-MOD-2.00` (`VMR=2.00`, `0.150/d`) | `0.993` | `0.9962` | `0.1224 / 0.1196 / 0.1061` `[0.0996, 0.1131]` | `0.0428 / 0.0676 / 0.0544` | `0.0129 / 0.0205 / 0.0221` | `0.0063 / 0.0205 / 0.0114` `[0.0093, 0.0139]` |
| `MDIAG-VMR-MOD-3.00` (`VMR=3.00`, `0.150/d`) | `0.996` | `0.9886` | `0.1613 / 0.1625 / 0.1506` `[0.1430, 0.1586]` | `0.0811 / 0.1124 / 0.0953` | `0.0361 / 0.0585 / 0.0594` | `0.0186 / 0.0585 / 0.0367` `[0.0328, 0.0411]` |

### 4.2 Audit Checklist of All 10 Pipeline & Theoretical Components

1. **Marginal Null Calibration (`p_cusum`, `p_burst_horizon`, `p_comb`):** On exact GP draws (`MDIAG-GP-*` and `ORACLE-LAM-GP`), `p_cusum` closely tracks uniform nominal rates (`0.0394–0.0485` at `0.05`, `0.0003–0.0010` at `0.0005`), `p_burst_horizon` stays super-uniform (`0.0034–0.0428` at `0.05`, `0.0000–0.0004` at `0.0005`), and `p_comb` remains strictly super-uniform across every threshold (`0.0088–0.0281` at `0.05`, `0.0001–0.0004` at `0.0005`). Under daily overdispersion, BOTH detectors lose super-uniformity, with `p_burst_horizon` inflating `2x–3x` more severely in extreme BY tails (`0.0585` vs `0.0186` for `VMR=3.0` at `0.0005`, driving `61 / 123` FPs burst-only vs `40` cusum-only and `22` co-triggered under `NB2 phi=2.0`).
2. **Misspecification vs Implementation Bug:** Confirmed **zero implementation defects** — `MDIAG-ORACLE-LAM-VMR2` (where EB and weekday code paths are bypassed entirely) exhibits the worst tail explosion (`0.0267` vs `0.0114` at `0.0005`), proving that posterior uncertainty actually slightly cushions `VMR=2.0`, whereas the underlying conditional-Poisson daily assumption in `_sample_gamma_poisson_counts` and `negbin_burst_p_value` systematically understates short-window count variance when daily arrivals are overdispersed.
3. **Empirical Bayes Prior Moments & Hierarchical Fallback:** Across moderate (`true=0.1500`), high-rate (`true=1.0000`), and heterogeneous (`corr-cell`, `coldstart`) settings, mean global prior recovery is unbiased (`0.1494–0.1506` and `0.9985`; `eb_beta ~ 6.42–8.97`), and under daily overdispersion (`phi=2.0`, `VMR=2.0`), excess between-cell Pearson residuals slightly reduce `eb_beta` (`8.33 -> 7.50`), conservatively widening priors rather than overfitting. **Subtle Sparse-Baseline Conservatism Observed:** Under ultra-sparse `AUD-GN-M300-SPARSE` (`Gamma(0.5, 40)`, true mean `0.0125/d`), `eb_r` averaged `0.0270`: when an entire rare category produces `0` counts across all 10 stores over 21 history days (`~7.4%` probability per category), `baseline.py:215-218` falls back to `(default_alpha=0.5, default_beta=5.0)` (`0.10/day`), and `alpha_0 < 0.05` clamps to `0.05` (`baseline.py:238-240`). This errs safely on the conservative side (`FWER=0.0020`) while strong sparse bursts still reach `0.9175` recall (`AUD-MX-M300-SPARSE`).
4. **Weekday Factor Estimation & Normalization:** `sum(wf)/7 == 1.0` strictly enforced (`min/max` `[0.25, 3.0]`). Mean $L_\infty$ weekday estimation error drops smoothly with history length (`0.232` at `M=100` `21d`, `0.135` at `M=300` `21d`, `0.081` at `M=300` `60d`, `0.068` at `M=1,200` `21d`), rises modestly under `VMR=2.0` (`0.193`) or shared same-day shocks (`0.235`), and remains flat under `FLAT-WD` (`0.0080` FWER) vs weekday GP (`0.0160`).
5. **Exposure Scaling & Store-Size Heterogeneity:** Under well-specified GP nulls (`AUD-GN-M300-GP`, `17x` size range `500..8,500` sq ft), false-alert rates per hypothesis are **virtually identical** across formats (`Express 0.000056`, `Standard 0.000053`, `Flagship 0.000050`), confirming zero flagship bias. Under `AUD-GN-M300-SMALLSTORE-COLD` (`60%` Express `300–800` sq ft + `20%` `2`-day cold-start), GP null FWER stays `0.0060` (`Express 0.000017`, `Standard 0.000027`, `Flagship 0.000022`, `Cold-start 0.000017`), while mixed-alternative power depends heavily on store count volume (`Express recall 0.328`, `Cold-start 0.452`, `Standard 0.897`, `Flagship 1.000` in `SMALLSTORE-COLD`). Under `NB2` overdispersion, quadratic variance creates a massive flagship tilt (`54x` `PH-FAR` skew at `phi=2.0`).
6. **Guard-Band & Horizon Exclusion:** Verified at calendar-date granularity in [`runner.py`](../../src/feedback_engine/evaluation/runner.py#L130-L141) and [`test_statistical_anomaly.py`](../../tests/test_statistical_anomaly.py#L240-L347) — `3`-day guard band and `14`-day horizon never leak into weekday estimation, EB priors, or posteriors.
7. **Complete Pre-Defined `|S| x |I|` Family:** Verified in [`runner.py`](../../src/feedback_engine/evaluation/runner.py#L113-L116) and [`test_hardening_regression.py`](../../tests/test_hardening_regression.py#L330-L419) — empty cells remain in $M$, preventing selective screening bias.
8. **Adaptive Besag–Clifford MC (`h = 25`) & Rank-1 Reachability:** Verified both analytically (`min_attainable_q_by = 0.0250 <= 0.05` across `M = 40..1,200`, `max_mc_budget = 13,692..736,102`) and via paired `N = 1,500` empirical check comparing adaptive BC (`mean_sims = 495.5`) vs uncensored `12,000`-draw fixed MC (`p <= 0.05`: `0.0500 vs 0.0480`; `p <= 0.01`: `0.0093 vs 0.0100`; `p <= 0.002`: `0.0027 vs 0.0020`). Full-campaign BC early stopping succeeded cleanly (`99.7%–99.99%` global null, `85.4%–99.0%` mixed alternatives, `max_budget_hit <= 0.0003` GP null).
9. **Bonferroni Factor-2 Combination Under Positive Dependence:** Strong positive dependence ($\rho_{\text{Spearman}} \in [0.883, 1.000]$) between `p_cusum` and `p_burst_horizon` validates the conservative factor-`2` guard (`bonferroni_min_2`), preventing `~2x` Type-I inflation while catching both sudden bursts (`burst` co/solo triggered `1,611 / 1,624 = 99.2%` of burst TPs) and gradual drifts (`CUSUM` co/solo triggered `1,419 / 1,491 = 95.2%` of drift TPs in standalone suites).
10. **BY Dependence Robustness vs Overdispersion Residual Diagnostic:** Cross-cell latent correlation (`AUD-GN-M300-CORR-CELL`: `FWER = 0.0080`) and shared contemporaneous same-day store shocks across all 30 categories (`AUD-GN-M300-SHARED-DAY-SHOCK`, `shape=4.0`: `FWER = 0.0190`) remain controlled under `BY` because GP/mild-shock marginals stay bounded. Out-of-sample 70/30 historical Pearson dispersion $\hat{\phi}_{\text{Pearson}} = \sum (y-\hat{\mu})^2 / \sum \hat{\mu}$ cleanly flags harmful daily overdispersion before horizon testing (`1.037–1.049` GP vs `1.253–1.286` `NB2 phi=2`, `1.558` `VMR=1.5`, `2.094` `VMR=2.0`, `2.128` High-Rate `NB2 phi=2`).

---

## 5. Extended Global-Null Matrix (`q_BY <= 0.05` Primary, `22` Scenarios)

Under the global null ($M_1 = 0$), $\text{FDP} = V / \max(R, 1) \equiv \mathbb{I}(V \ge 1)$, so `empirical_fdr == empirical_fwer` holds identically (`True` across all `22` rows below, `22,000` independent global-null datasets).

| Scenario | $M$ | $B$ | `FP` (`Ds>=1`) | `FDR = FWER @ 0.05` (`95% Wilson CI`) | `PH-FAR @ 0.05` (`95% CI`) | `@0.01` / `@0.15` FWER | Null `p_comb <= 0.05` / `0.0005` | $\hat{\phi}_{\text{Pearson}}$ | `Sims` (`Time`) |
|---|---:|---:|---:|---|---|---|---|---:|---|
| `AUD-GN-M100-GP` | `100` | `1,000` | `10` (`10`) | `0.0100` `[0.0054, 0.0183]` | `0.000100` `[0.000038, 0.000162]` | `0.0000` / `0.0270` | `0.0390` / `0.00046` | `1.043` | `56.2M` (`43.2s`) |
| `AUD-GN-M100-HIGH-GP` | `100` | `1,000` | `10` (`10`) | `0.0100` `[0.0054, 0.0183]` | `0.000100` `[0.000038, 0.000162]` | `0.0010` / `0.0290` | `0.0356` / `0.00044` | `1.048` | `53.4M` (`64.7s`) |
| `AUD-GN-M300-GP` | `300` | `1,000` | `16` (`16`) | `0.0160` `[0.0099, 0.0258]` | `0.000053` `[0.000027, 0.000079]` | `0.0000` / `0.0300` | `0.0395` / `0.00047` | `1.046` | `185.2M` (`108.0s`) |
| `AUD-GN-M750-GP` | `750` | `1,000` | `4` (`4`) | `0.0040` `[0.0016, 0.0102]` | `0.000005` `[0.000000, 0.000011]` | `0.0000` / `0.0140` | `0.0395` / `0.00043` | `1.042` | `482.1M` (`274.0s`) |
| `AUD-GN-M1200-GP` | `1,200` | `1,000` | `7` (`7`) | `0.0070` `[0.0034, 0.0144]` | `0.000006` `[0.000002, 0.000010]` | `0.0020` / `0.0150` | `0.0385` / `0.00037` | `1.041` | `772.9M` (`450.9s`) |
| `AUD-GN-M300-FLAT-WD` | `300` | `1,000` | `8` (`8`) | `0.0080` `[0.0041, 0.0157]` | `0.000027` `[0.000008, 0.000045]` | `0.0000` / `0.0200` | `0.0389` / `0.00040` | `1.037` | `180.4M` (`121.1s`) |
| `AUD-GN-M300-CORR-CELL` | `300` | `1,000` | `8` (`8`) | `0.0080` `[0.0041, 0.0157]` | `0.000027` `[0.000008, 0.000045]` | `0.0000` / `0.0280` | `0.0417` / `0.00049` | `1.046` | `188.3M` (`125.3s`) |
| `AUD-GN-M300-SHARED-DAY-SHOCK` | `300` | `1,000` | `19` (`19`) | `0.0190` `[0.0122, 0.0295]` | `0.000063` `[0.000035, 0.000092]` | `0.0030` / `0.0560` | `0.0474` / `0.00082` | `1.158` | `207.3M` (`132.0s`) |
| `AUD-GN-M300-SMALLSTORE-COLD` | `300` | `1,000` | `6` (`6`) | `0.0060` `[0.0028, 0.0130]` | `0.000020` `[0.000004, 0.000036]` | `0.0010` / `0.0210` | `0.0419` / `0.00044` | `1.045` | `184.2M` (`131.2s`) |
| `AUD-GN-M300-SPARSE` | `300` | `1,000` | `2` (`2`) | `0.0020` `[0.0005, 0.0073]` | `0.000007` `[0.000000, 0.000016]` | `0.0000` / `0.0080` | `0.0407` / `0.00016` | `0.821` | `162.2M` (`80.9s`) |
| `AUD-GN-M300-RICH-HIST60` | `300` | `1,000` | `2` (`2`) | `0.0020` `[0.0005, 0.0073]` | `0.000007` `[0.000000, 0.000016]` | `0.0010` / `0.0150` | `0.0340` / `0.00030` | `1.019` | `169.0M` (`123.4s`) |
| **`AUD-GN-M300-NB2-PHI5`** *(mild)* | `300` | `1,000` | `23` (`23`) | `0.0230` `[0.0154, 0.0343]` | `0.000077` `[0.000046, 0.000108]` | `0.0040` / `0.0450` | `0.0451` / `0.00067` | `1.141` | `199.4M` (`114.7s`) |
| `AUD-REPRO-PHI2-500` | `300` | `500` | `29` (`28`) | **`0.0560`** `[0.0390, 0.0797]` | `0.000193` `[0.000123, 0.000264]` | `0.0120` / `0.1140` | `0.0540` / `0.00145` | `1.261` | `119.3M` (`63.2s`) |
| `AUD-GN-M300-NB2-PHI2-2K` | `300` | `2,000` | `123` (`116`) | **`0.0580`** `[0.0486, 0.0691]` | `0.000205` `[0.000168, 0.000242]` | `0.0155` / `0.1180` | `0.0535` / `0.00137` | `1.280` | `468.1M` (`244.3s`) |
| `AUD-GN-M100-NB2-PHI2` | `100` | `1,000` | `71` (`66`) | **`0.0660`** `[0.0522, 0.0831]` | `0.000710` `[0.000539, 0.000881]` | `0.0160` / `0.1100` | `0.0543` / `0.00163` | `1.253` | `66.2M` (`44.5s`) |
| `AUD-GN-M750-NB2-PHI2`† | `750` | `500` | `42` (`39`) | **`0.0780`** `[0.0576, 0.1049]` | `0.000112` `[0.000077, 0.000147]` | `0.0320` / `0.1440` | `0.0543` / `0.00145` | `1.269` | `342.5M` (`146.3s`) |
| **`AUD-GN-M100-HIGH-NB2-PHI2`** | `100` | `1,000` | `1,779` (`755`) | **`0.7550`** `[0.7274, 0.7806]` | `0.017790` `[0.016767, 0.018813]` | `0.4260` / `0.8760` | `0.1526` / `0.02194` | `2.128` | `224.1M` (`91.8s`) |
| `AUD-GN-M300-NB2-PHI1.5` | `300` | `1,000` | `123` (`109`) | **`0.1090`** `[0.0912, 0.1298]` | `0.000410` `[0.000331, 0.000489]` | `0.0360` / `0.1860` | `0.0586` / `0.00193` | `1.359` | `261.7M` (`121.4s`) |
| `AUD-GN-M300-NB2-PHI0.75` | `300` | `1,000` | `589` (`401`) | **`0.4010`** `[0.3711, 0.4317]` | `0.001963` `[0.001784, 0.002142]` | `0.2440` / `0.5350` | `0.0761` / `0.00541` | `1.661` | `386.9M` (`141.1s`) |
| `AUD-GN-M300-VMR-1.25` | `300` | `1,000` | `162` (`144`) | **`0.1440`** `[0.1236, 0.1671]` | `0.000540` `[0.000452, 0.000628]` | `0.0560` / `0.2540` | `0.0701` / `0.00271` | `1.305` | `296.9M` (`137.8s`) |
| `AUD-GN-M300-VMR-1.50` | `300` | `1,000` | `770` (`462`) | **`0.4620`** `[0.4313, 0.4930]` | `0.002567` `[0.002351, 0.002782]` | `0.2400` / `0.6510` | `0.0949` / `0.00739` | `1.561` | `457.9M` (`150.7s`) |
| `AUD-GN-M300-VMR-2.00` | `300` | `1,000` | `3,947` (`935`) | **`0.9350`** `[0.9180, 0.9487]` | `0.013157` `[0.012635, 0.013678]` | `0.7960` / `0.9830` | `0.1292` / `0.02036` | `2.094` | `850.2M` (`190.5s`) |

---

## 6. Mixed-Alternative Audit (`q_BY <= 0.05` Primary & `0.15` Secondary, `17` Scenarios)

Gated rejections (`count >= 2`) matched ungated `q_BY <= 0.05` across every planted scenario (`empirical_fdr_gated == empirical_fdr`), so raw and operationally gated statistical FDR coincided here.

| Scenario | $M$ | $M_1$ | $B$ | `TP / FP / FN / TN` | `FDR @ 0.05` (`95% CI`) | `FWER @ 0.05` (`95% CI`) | `PH-FAR` | `Prec` (`dsPPV`) | `Recall @ 0.05` (`95% CI`) | Delay (`Mean/Med/p90`) | `q <= 0.15` (`FDR` `[CI]`, `FWER`, `Rec`) |
|---|---:|---:|---:|---|---|---|---|---|---|---|---|
| `AUD-MX-M100-MOD` | `100` | `10` | `200` | `1,655 / 15 / 345 / 17,985` | `0.0076` `[0.0037, 0.0116]` | `0.0700` `[0.0422, 0.1141]` | `0.000833` | `0.9910` (`0.9924`) | `0.8275` `[0.8109, 0.8441]` | `2.87 / 2.0 / 7.0d` | `0.0253` `[0.0183, 0.0322]`, `0.2250`, `0.8800` |
| `AUD-MX-M300-SMALL` | `300` | `5` | `200` | `753 / 6 / 247 / 58,994` | `0.0060` `[0.0010, 0.0110]` | `0.0300` `[0.0138, 0.0639]` | `0.000102` | `0.9921` (`0.9940`) | `0.7530` `[0.7244, 0.7816]` | `2.62 / 2.0 / 7.0d` | `0.0211` `[0.0123, 0.0299]`, `0.1050`, `0.8120` |
| `AUD-MX-M300-MOD` | `300` | `30` | `200` | `4,888 / 32 / 1,112 / 53,968` | `0.0061` `[0.0039, 0.0083]` | `0.1450` `[0.1029, 0.2005]` | `0.000593` | `0.9935` (`0.9939`) | `0.8147` `[0.8039, 0.8254]` | `2.88 / 2.0 / 7.0d` | `0.0162` `[0.0127, 0.0197]`, `0.3500`, `0.8762` |
| `AUD-MX-M300-DENSE` | `300` | `60` | `200` | `10,313 / 53 / 1,687 / 47,947` | `0.0050` `[0.0036, 0.0063]` | `0.2350` `[0.1816, 0.2984]` | `0.001104` | `0.9949` (`0.9950`) | `0.8594` `[0.8527, 0.8661]` | `2.79 / 2.0 / 7.0d` | `0.0144` `[0.0123, 0.0165]`, `0.5750`, `0.9053` |
| `AUD-MX-M750-MOD` | `750` | `75` | `200` | `12,042 / 54 / 2,958 / 134,946` | `0.0043` `[0.0031, 0.0055]` | `0.2300` `[0.1771, 0.2931]` | `0.000400` | `0.9955` (`0.9957`) | `0.8028` `[0.7959, 0.8097]` | `2.82 / 2.0 / 7.0d` | `0.0126` `[0.0108, 0.0144]`, `0.5900`, `0.8595` |
| `AUD-MX-M1200-MOD`† | `1,200` | `100` | `100` | `7,984 / 35 / 2,016 / 109,965` | `0.0044` `[0.0030, 0.0057]` | `0.3200` `[0.2367, 0.4166]` | `0.000318` | `0.9956` (`0.9956`) | `0.7984` `[0.7895, 0.8073]` | `2.85 / 2.0 / 7.0d` | `0.0125` `[0.0101, 0.0150]`, `0.6400`, `0.8551` |
| `AUD-MX-M300-STRONG-BURST` | `300` | `10` | `200` | `1,624 / 12 / 376 / 57,988` | `0.0063` `[0.0028, 0.0098]` | `0.0600` `[0.0347, 0.1019]` | `0.000207` | `0.9927` (`0.9937`) | `0.8120` `[0.7948, 0.8292]` | `1.00 / 1.0 / 2.0d` | `0.0243` `[0.0178, 0.0309]`, `0.2200`, `0.8560` |
| `AUD-MX-M300-STRONG-GRADUAL` | `300` | `10` | `200` | `1,491 / 14 / 509 / 57,986` | `0.0075` `[0.0031, 0.0120]` | `0.0550` `[0.0310, 0.0958]` | `0.000241` | `0.9907` (`0.9925`) | `0.7455` `[0.7237, 0.7673]` | `5.23 / 6.0 / 7.0d` | `0.0226` `[0.0156, 0.0296]`, `0.1850`, `0.8115` |
| `AUD-MX-M300-WEAK` | `300` | `10` | `200` | `545 / 6 / 1,455 / 57,994` | `0.0081` `[0.0011, 0.0151]` | `0.0300` `[0.0138, 0.0639]` | `0.000103` | `0.9891` (`0.9912`) | `0.2725` `[0.2499, 0.2951]` | `3.87 / 3.0 / 8.0d` | `0.0166` `[0.0072, 0.0259]`, `0.0700`, `0.3410` |
| `AUD-MX-M300-CORR-CLUSTERS` | `300` | `15` | `200` | `2,425 / 54 / 575 / 56,946` | `0.0203` `[0.0145, 0.0261]` | `0.2350` `[0.1816, 0.2984]` | `0.000947` | `0.9782` (`0.9797`) | `0.8083` `[0.7917, 0.8250]` | `2.68 / 2.0 / 7.0d` | `0.0430` `[0.0349, 0.0510]`, `0.4450`, `0.8580` |
| `AUD-MX-M300-SPARSE` | `300` | `10` | `200` | `1,835 / 5 / 165 / 57,995` | `0.0026` `[0.0000, 0.0053]` | `0.0200` `[0.0078, 0.0503]` | `0.000086` | `0.9973` (`0.9974`) | `0.9175` `[0.9058, 0.9292]` | `2.41 / 2.0 / 6.0d` | `0.0112` `[0.0066, 0.0158]`, `0.1100`, `0.9415` |
| `AUD-MX-M300-RICH-HIST60` | `300` | `10` | `200` | `1,649 / 10 / 351 / 57,990` | `0.0054` `[0.0018, 0.0090]` | `0.0450` `[0.0239, 0.0833]` | `0.000172` | `0.9940` (`0.9946`) | `0.8245` `[0.8067, 0.8423]` | `2.69 / 2.0 / 6.0d` | `0.0155` `[0.0100, 0.0210]`, `0.1400`, `0.8635` |
| `AUD-MX-M300-SMALLSTORE-COLD` | `300` | `10` | `200` | `1,049 / 3 / 951 / 57,997` | `0.0025` `[0.0000, 0.0055]` | `0.0150` `[0.0051, 0.0432]` | `0.000052` | `0.9971` (`0.9975`) | `0.5245` `[0.5006, 0.5484]` | `3.35 / 2.0 / 7.0d` | `0.0192` `[0.0114, 0.0270]`, `0.1200`, `0.5960` |
| `AUD-MX-M300-ALL-NB2-PHI2` | `300` | `10` | `300` | `2,137 / 81 / 863 / 86,919` | `0.0328` `[0.0255, 0.0401]` | `0.2300` `[0.1860, 0.2809]` | `0.000931` | `0.9635` (`0.9672`) | `0.7123` `[0.6957, 0.7290]` | `2.96 / 2.0 / 7.0d` | **`0.0661`** `[0.0564, 0.0758]`, `0.4300`, `0.7670` |
| `AUD-MX-M300-OVERDISP-NULL-NB2-1.5` | `300` | `10` | `300` | `2,307 / 69 / 693 / 86,931` | `0.0266` `[0.0203, 0.0329]` | `0.2067` `[0.1647, 0.2561]` | `0.000793` | `0.9710` (`0.9734`) | `0.7690` `[0.7533, 0.7847]` | `3.01 / 2.0 / 7.0d` | **`0.0515`** `[0.0436, 0.0593]`, `0.3967`, `0.8330` |
| **`AUD-MX-M300-ALL-VMR-1.5`** | `300` | `10` | `300` | `2,252 / 445 / 748 / 86,555` | **`0.1527`** `[0.1397, 0.1658]` | `0.7600` `[0.7086, 0.8048]` | `0.005115` | `0.8350` (`0.8473`) | `0.7507` `[0.7334, 0.7679]` | `2.76 / 2.0 / 7.0d` | **`0.2380`** `[0.2243, 0.2518]`, `0.9200`, `0.8047` |
| **`AUD-MX-M300-OVERDISP-NULL-VMR-2.0`** | `300` | `10` | `300` | `2,371 / 764 / 629 / 86,236` | **`0.2258`** `[0.2117, 0.2400]` | `0.8900` `[0.8495, 0.9206]` | `0.008782` | `0.7563` (`0.7742`) | `0.7903` `[0.7752, 0.8055]` | `2.94 / 2.0 / 7.0d` | **`0.3002`** `[0.2861, 0.3142]`, `0.9500`, `0.8517` |

† *`AUD-MX-M1200-MOD` ran `B = 100` (`5.01B` MC draws, `351.2s`); exact `95%` CIs reported.*
*(In `AUD-MX-M300-OVERDISP-NULL-NB2-1.5` and `OVERDISP-NULL-VMR-2.0`, 50% of null categories carried daily overdispersion (`66/69 = 95.7%` and `751/764 = 98.3%` of all FPs originated inside those noisy null categories, `PH-FAR = 0.001467` and `0.016689`), proving how BY's adaptive step-up threshold under real signals amplifies false discoveries on any unmodeled overdispersed null categories.)*

---

## 7. Operational Horizon Scope & Guarantee Boundaries

| Condition / Scope | Guaranteed Error Control | Boundary / Failure Mechanism |
|---|---|---|
| Single `14`-day horizon under Gamma–Poisson noise (`M <= 1,200`) | **Strict `FDR <= 0.05` & Global-Null `FWER <= 0.02`** at `q_BY <= 0.05` | Confirmed across `11` global-null & `13` mixed regimes. |
| Multiple `14`-day horizons evaluated sequentially (`26` biweekly cycles = `1` year, `M=100` GP) | **Per-horizon FWER `0.0093` `[0.0065, 0.0133]`**; **NOT lifetime FWER** | Annual cumulative probability of $\ge 1$ false alert horizon reaches **`0.2250`** `[0.1595, 0.3076]` (`0.258` FPs/year), matching independent $1-(1-p)^{26} = 0.2156$. |
| Mild intra-day NB2 dispersion (`phi = 5.0` at `0.15/day`) | Global-null `FWER = 0.0230` (`[0.0154, 0.0343]`) remains `< 0.05` | Flagship FP rate (`0.000150`) starts diverging above Express (`0.000056`). |
| Moderate `NB2 phi = 2.0` at `0.15/day` | `FWER` degrades slightly past `0.05` (`0.056–0.078`); mixed `FDR = 0.0328` `< 0.05` at `q<=0.05`, **exceeds `0.05` at `q<=0.15` (`0.0661`)** | `58%–69%` of FPs originate in high-exposure Flagship cells (`54x` `PH-FAR` vs Express). |
| High-volume (`1.0/day`) under `NB2 phi = 2.0` or Uniform `VMR >= 1.25` | **Calibration Broken** (`0.7550` high-rate NB2; `0.1440–0.9350` null FWER under VMR `1.25–2.0`; `0.1527–0.2258` mixed FDR) | Both conditional-Poisson detectors underestimate daily variance unless historical residual dispersion is monitored (`hat_phi_Pearson >= 1.25`). |
| Unseen Round 2 Organiser `RT-05` Data (`40,000` records, true footfall weights, classifier confusion matrix) | **Unverified until release arrives** | Classifier cross-category confusion & real daily arrival dispersion remain **`NOT EVALUATED ON REAL RT-05 DATA`**. |

---

## 8. Regression Verification, Reproducibility & Compute Footprint

- **Audit Regression Suite ([`tests/test_statistical_calibration_audit.py`](../../tests/test_statistical_calibration_audit.py)):** Covers exact `configs/stats.yaml` thresholds and `HIGH_OPERATIONAL` (`<= 0.05`) vs `MEDIUM_OPERATIONAL` (`<= 0.15`) routing boundaries in `build_escalations`, adaptive MC rank-1 BY reachability (`M = 40..1,200`), BY permutation equivariance and monotonicity, well-specified GP marginal super-uniformity & Spearman correlation, Oracle fixed-$\lambda$ overdispersion breakdown & Pearson residual elevation, linear `28.3x` store-size exposure scaling, and audit runner reproducibility.
- **Hardware & Environment:** `macOS-26.5.2-arm64-arm-64bit` (`arm64`, `10` CPU cores), Python `3.11.18`, `numpy 2.4.6`, `scipy 1.17.1`, `polars 2.2.0`, `pyyaml 6.0.4`.
- **Campaign Compute Telemetry (`outputs/benchmarks/stat_qg2/statistical_calibration_audit_summary.json`):** `22,459,501,996` MC simulations across `25,700` outer datasets + `3,120` sequential yearly horizons + `136,000` direct marginal draws in **`4,716.09s`** using `8` parallel workers; individual process peak RSS bounded tightly at **`166.1–190.5 MiB`**.
- **Exact Reproduction Commands:**
  ```bash
  .venv/bin/python scripts/run_statistical_calibration_audit.py --workers 8 --out-dir outputs/benchmarks/stat_qg2
  .venv/bin/pytest -v tests/test_statistical_anomaly.py tests/test_statistical_calibration_audit.py tests/scenarios/test_incident_scenarios.py
  ```
  All child dataset seeds (`uint32` streams spawned deterministically via `numpy.random.SeedSequence` from scenario `base_seed` values `31000` and `61001–89000`) are archived with min/max seed bounds in `outputs/benchmarks/stat_qg2/statistical_calibration_audit_summary.json`.
