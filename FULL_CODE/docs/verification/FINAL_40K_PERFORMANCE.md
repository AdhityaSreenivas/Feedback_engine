# QUALITY GATE 3 — Final Uninstrumented 40,000-Record Performance Benchmark

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Performance Acceptance Verdict:** **`PASS`** *(Local Batch Operation, Laptop Live Demonstration, and `40,000`-Record Competition Workload on `16.0 GiB` Apple M4)*
>
> **Provenance Notice (`SYNTHETIC_DEV_ONLY`):** Every benchmark figure, stage duration, throughput measurement, memory snapshot, and record count below was generated from deterministic `SYNTHETIC_DEV_ONLY` workloads via [`scripts/generate_scale_test_data.py`](../../scripts/generate_scale_test_data.py) and [`scripts/run_final_40k_benchmark.py`](../../scripts/run_final_40k_benchmark.py) using placeholder categories (`Scale_Placeholder_Cat_01..30`, marked `SYNTHETIC_SCALE_PLACEHOLDER_TAXONOMY`) and frozen **`monte_carlo_null_simulations = 400`**. Synthetic capacity & speed **never establish unseen Round 2 `RT-05` classifier accuracy (`NOT EVALUATED — NO VALID RT-05 LABELS`)** or distributed multi-tenant production server SLAs.

---

## 1. Executive Summary & Resolution of Earlier Timing Discrepancy

Earlier documentation ([`docs/PRE_ROUND2_RELEASE.md`](../PRE_ROUND2_RELEASE.md)) reported **`223.21s` scoring time (`179.2 rec/s`)** and **`158.74s` `policy_checks`** for `40,000 × 25 × 30` alongside a conflicting standalone profile of `~0.90s / 1,000` records (`~36s` @ 40k). Gate 3 resolved that discrepancy rigorously via isolated fresh subprocesses with zero instrumentation contamination:

1. **`tracemalloc` Artificial Distortion Confirmed (`5.13x` Overall / `5.67x` Policy):** [`scripts/benchmark_scale.py`](../../scripts/benchmark_scale.py#L134) unconditionally executed `tracemalloc.start()` inside its timed loop, hooking every Python allocation. Measured directly on identical `40,000 × 25 × 30` (`seed = 42`) inputs on pre-optimization code:
   - **Pre-Optimization Uninstrumented Baseline (`3` fresh subprocesses):** **`44.6937s`** median scoring (`894.98 rec/s`, range `44.1464s–44.7363s`, median RSS `1,291.41 MiB`; un-traced `policy_checks = 28.9481s`, `classification = 3.4228s`).
   - **Pre-Optimization `tracemalloc` Pass (`seed = 42`):** **`233.2480s`** scoring (`policy_checks = 164.1104s` [`5.67x` slower], `classification = 37.4721s` [`10.95x` slower]).
2. **Safe Lossless Optimization Applied to [`guardrail.py`](../../src/feedback_engine/policy/guardrail.py):** Even without `tracemalloc`, unoptimized Policy Guardrail v2 spent **`28.95s` (`63.7%`)** per `40,000`-record run due to `~1.2M` repeated RapidFuzz lookups, `1.23M` premature `_overlaps_benign_exclusion` checks before fuzzy hits, `39.8M` pattern `finditer` calls, and `40,000` repeated `json.dumps` calls. Applying five zero-semantics-change optimizations (verified **SHA-256 bit-for-bit identical** across `80,000` scale records and `100%` passing on all frozen/dev/candidate/QG1 policy suites) reduced `policy_checks` from **`28.95s` -> `5.37s` (`5.4x` speedup)**.
3. **Final Uninstrumented `40,000 × 25 × 30` Headline Performance (`3` Isolated Subprocesses):**
   - **Median Scoring Runtime:** **`21.8347s`** (`min = 21.3180s`, `max = 21.9550s`), **`1,831.95 rec/s`** (`10.2x` faster than `223.21s` traced report).
   - **Median Total Runtime Including Chronological Classifier Training:** **`30.8849s`** (`min = 30.8725s`, `max = 30.9248s`).
   - **Median Process Peak RSS (Uninstrumented):** **`1,450.34 MiB`** (`min = 1,346.30 MiB`, `max = 1,466.62 MiB`).
   - **With `200` Injected Policy Alerts + Planted Incidents (`seed = 42`, `stage_timed`):** `21.9957s` scoring (`1,818.54 rec/s`), `policy_checks = 5.3510s`, `949` total escalations (`40` operational escalations, `200` `vol=1` safety alerts), `1,286.12 MiB` RSS.

---

## 2. Benchmark Hardware, Software, Dataset & Frozen Settings (`SYNTHETIC_DEV_ONLY`)

- **Host Hardware & OS:** `Apple M4`, `10` physical / `10` logical cores, **`16.0 GiB` unified RAM**, `macOS-26.5.2-arm64-arm-64bit` (`arm64`), uncontended (idle Streamlit port-`8505` daemon terminated before runs; zero concurrent background benchmarks).
- **Python & Key Dependency Versions:** Python `3.11.18`, `numpy 2.4.6`, `scipy 1.17.1`, `pandas 3.1.2`, `polars 2.2.0`, `scikit-learn 1.9.1`, `lightgbm 4.7.0`, `pydantic 2.14.4`, `rapidfuzz 3.14.7`, `reportlab 5.1.3`, `streamlit 1.68.0`.
- **`40,000 × 25 × 30` Dataset Composition (`seed = 42`, `SYNTHETIC_DEV_ONLY`):**
  - `40,000` valid records across `4` channels: `online_review` (`15,178`), `app_rating` (`12,677`), `staff_whatsapp` (`6,987`), `call_transcript` (`5,158`).
  - Realistic text & dedup stresses: multilingual EN/HI/MR/TA + Hinglish snippets, emoji messages (`7,320`), typo messages (`3,977`), truncated `>512`-char reviews (`800`), empty/whitespace strings (`200`), confirmed duplicates (`800`), cross-channel copies (`800`), duplicate candidates (`800`), independent identical (`800`).
  - Store & category setup: `25` synthetic stores (`express`, `standard`, `supermarket`, `flagship` across `4` regions) × `30` placeholder categories (`Scale_Placeholder_Cat_01..30`) = **`750` pre-defined `|S| × |I|` hypotheses**.
- **Unmodified Statistical & Policy Settings:** `fdr_alpha = 0.05`, `watchlist_alpha = 0.15`, `guard_band_days = 3`, `fixed_horizon_days = 14`, **`monte_carlo_null_simulations = 400`** (unreduced initial budget, adaptive Besag–Clifford `h = 25`, `max_mc_budget = 431,878` at `M = 750`), `bonferroni_min_2`, `BY`, and full Policy Guardrail v2 (`configs/safety_lexicons.yaml`, `fuzzy_matching` threshold `88`).

---

## 3. Primary Uninstrumented `40,000 × 25 × 30` Results (Isolated Fresh Subprocesses)

Each repetition ran in its own fresh `subprocess.run` OS process with no `tracemalloc`, no `cProfile`, and cold caches.

### 3.1 Final Post-Optimisation Headline Runs (`SYNTHETIC_DEV_ONLY`)

| Run (`Seed`) | Hypotheses | Accepted / Rejected | Preds / Esc (`Op`) | Policy Alerts | MC Draws | Scoring Wall (`s`) | w/ Train Wall (`s`) | Throughput (`rec/s`) | Peak RSS (`MiB`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Run 1 (`42`)** | `750` | `40,000 / 0` | `40,000 / 749` (`38`) | `0` | `15,514,029` | `21.9550` | `30.8849` | `1,821.91` | `1,346.30` |
| **Run 2 (`43`)** | `750` | `40,000 / 0` | `40,000 / 748` (`37`) | `0` | `14,955,097` | `21.3180` | `30.8725` | `1,876.35` | `1,466.62` |
| **Run 3 (`44`)** | `750` | `40,000 / 0` | `40,000 / 750` (`36`) | `0` | `15,624,155` | `21.8347` | `30.9248` | `1,831.95` | `1,450.34` |
| **Median `[Min, Max]`** | **`750`** | **`40,000 / 0`** | — | **`0`** | **`15,514,029`** | **`21.8347`** `[21.32, 21.96]` | **`30.8849`** `[30.87, 30.92]` | **`1,831.95`** `[1,821.9, 1,876.4]` | **`1,450.34`** `[1,346.3, 1,466.6]` |
| *Incident Confirmation (`seed=42`, `inject_incidents=True`, `stage_timed`)* | `750` | `40,000 / 0` | `40,000 / 949` (`40`) | `200` | `15,950,317` | `21.9957` | `30.6683` | `1,818.54` | `1,286.12` |

### 3.2 Historical Baseline Comparison (Isolating `tracemalloc` vs Safe Optimisation)

| Measurement Campaign (`40,000 × 25 × 30`, `M = 750`) | Instrumentation | Guardrail Code | MC Sims (`seed=42`) | Policy Stage (`s`) | Scoring Median (`s`) | Throughput (`rec/s`) | Peak RSS (`MiB`) |
|---|---|---|---|---:|---:|---:|---:|
| [`PRE_ROUND2_READINESS_REPORT.md`](../PRE_ROUND2_READINESS_REPORT.md) | `tracemalloc` ON | v1 (pre-EB fix) | `30,434,960` | `54.16` | `122.63` | `326.2` | `1,501.4` |
| [`PRE_ROUND2_RELEASE.md`](../PRE_ROUND2_RELEASE.md) (`9b8b1a3`) | `tracemalloc` ON | v2 (unopt) | `15,314,851` | `158.74` | `223.21` | `179.2` | `1,285.1` |
| **Gate 3 Pre-Optimisation Baseline (`qg3_baseline`)** | **None (`3` subprocesses)** | **v2 (unopt)** | `15,514,029` | `28.95` *(stage pass)* | **`44.69`** (`[44.15, 44.74]`) | **`894.98`** | `1,291.4` (`[1,218.9, 1,430.7]`) |
| **Gate 3 Final Optimized Baseline (`qg3_final`)** | **None (`3` subprocesses)** | **v2 (lossless opt)** | `15,514,029` | **`5.37`** *(stage pass)* | **`21.83`** (`[21.32, 21.96]`) | **`1,831.95`** | `1,450.3` (`[1,346.3, 1,466.6]`) |

*(Pre-optimisation and post-optimisation `seed=42` passes run identical `15,514,029` MC draws; the `44.69s -> 21.83s` improvement comes solely from optimizing `guardrail.py` cleanly, while `223.21s -> 44.69s` came strictly from removing `tracemalloc` distortion.)*

---

## 4. Separate `tracemalloc` Memory Profiling (`seed = 42`)

Executed in a dedicated isolated subprocess with `tracemalloc.start()`. **Do not compare timings inside this `75.90s` traced run with the `21.83s` uninstrumented headline timings:** `tracemalloc` added a `3.48x` end-to-end slowdown here (`policy_checks`: `5.37s -> 10.16s`; `classification`: `3.26s -> 35.18s`; `schema_validation`: `3.02s -> 8.80s`).

- **Peak Python Traced Heap:** **`852.52 MiB`** (`428.88 MiB` still live after workspace preparation; traced process peak RSS **`1,458.00 MiB`**).
- **Major Traced Allocation Categories (Top `tracemalloc` Sites at Snapshot):**
  1. **Pydantic Object Models & Validation (`286.86 MiB`, `33.6%` of traced peak):** `pydantic/main.py:280` (`183.35 MiB`, `955,440` objects) + `pydantic/main.py:792` (`103.51 MiB`, `520,249` objects) holding `40,000` `RawRecord`, `NormalizedRecord`, `DeduplicationResult`, `PolicyAlert`, and `PredictionOutput` instances in memory simultaneously.
  2. **Polars Ingestion Buffer (`76.79 MiB`):** `polars/dataframe/frame.py:12102` (`829,388` allocations during `to_dicts()` materialisation).
  3. **Text Normalisation & Classifier Arrays (`~26.3 MiB` traced top sites):** `normalisation/cleaner.py:151,214` (`11.44 MiB`), `numpy` shape arrays (`6.35 MiB`), `models/classifier.py:248,250,257` (`9.38 MiB`), `sklearn/feature_extraction/text.py:1291` (`2.75 MiB`).
  4. **Dedup & Guardrail Structures (`~12.2 MiB` traced top sites):** `dedup/exact.py:166,175` (`5.53 MiB`), `policy/guardrail.py:528` (`3.67 MiB` for the `4` bounded per-category `fuzzy_cache` maps) + `guardrail.py:676` (`3.05 MiB` for `40,000` `PolicyAlert` objects).

---

## 5. Stage-Level Timing & Bottleneck Investigation (Un-Traced `40,000 × 25 × 30`)

Measured in isolated un-traced `stage_timed` subprocesses (`seed = 42`, zero `tracemalloc`/`cProfile`):

| Pipeline Stage (`seed = 42`) | Un-Traced Before Opt (`s`) | Share Before | Un-Traced Final Optimized (`s`) | Share Final | Under Separate `tracemalloc` (`s`) | Bottleneck Assessment |
|---|---:|---:|---:|---:|---:|---|
| 1. `ingestion` | `0.0405` | `0.1%` | `0.0430` | `0.2%` | `0.1574` | Polars Parquet/CSV I/O negligible. |
| 2. `schema_validation` | `2.9500` | `6.5%` | `3.0176` | `13.9%` | `8.7957` | `40,000` Pydantic `RawRecord` validations (`#4` final stage). |
| 3. `normalisation` | `1.7953` | `4.0%` | `1.8235` | `8.4%` | `4.3981` | NFKC, slang, typo repair & script tagging (`#5`). |
| 4. `deduplication` | `0.5369` | `1.2%` | `0.5609` | `2.6%` | `1.5871` | Linear 72h grouping & identity checks (`#6`). |
| **5. `policy_checks`** | **`28.9481`** | **`63.7%`** | **`5.3696`** | **`24.7%`** | `10.1596` | Reduced **`5.4x`**; no longer dominant (`4.35s` in compiled `re.search` under `cProfile`). |
| 6. `classification` *(inference)* | `3.4228` | `7.5%` | `3.2560` | `15.0%` | `35.1816` | Fast sparse TF-IDF + Platt LogisticRegression (`#3`). |
| **7. `statistical_detection`** | `6.9611` | `15.3%` | **`6.9271`** | **`31.8%`** | `11.2574` | Now `#1` stage (`15,514,029` vectorized MC sims + `750` posteriors). |
| 8. `routing` | `0.0725` | `0.2%` | `0.0775` | `0.4%` | `0.2130` | Deterministic routing & 4-way aggregation. |
| 9. `pdf_generation` | `0.1102` | `0.2%` | `0.1030` | `0.5%` | `0.4116` | `4` ReportLab landscape regional briefs (`<0.11s`). |
| 10. `dashboard_preparation` | `0.6026` | `1.3%` | `0.6010` | `2.8%` | `3.7348` | Workspace + 6 UI view-model tables (`0.60s`). |
| **Total Scoring Wall (`1..10`)** | **`45.4401s`** | **`100%`** | **`21.7791s`** | **`100%`** | `75.8963s` | Matches pure uninstrumented `21.83s` within `0.3%`. |
| *6A. `classification_train` (separate)* | `8.6742` | — | `8.5837` | — | `16.8765` | Chronological train + 3-head Platt calibration (`~23.4k` rows). |

**`cProfile` Policy Sub-Step Confirmation (`40,000` records, `6.38s` profiled):** Before optimization, `_match_clause_hazards_v2` took `19.55s` self + `11.63s` children (`39.81M` `finditer` calls + `1.23M` `_overlaps_benign_exclusion` calls [`7.03s`] + `40k` `json.dumps` [`1.49s`] + `~1.2M` per-token RapidFuzz calls). After optimization, `re.Pattern.search` (`1.26M` calls = `4.35s`) and `_match_clause_hazards_v2` (`0.51s` self) account cleanly for practically the entire remaining `policy_checks` cost.

---

## 6. Safe Lossless Optimisation Details & Parity Proof

Applied cleanly inside [`src/feedback_engine/policy/guardrail.py`](../../src/feedback_engine/policy/guardrail.py) without touching lexicons, domains, negation/quote semantics, `vol=1` routing, or statistical code:

1. **Compile Once Per Batch (`evaluate_policy_batch`):** Compile `_compile_policy_rules(safety_config)` once per batch and pass `_CompiledPolicyRules` directly into `_evaluate_policy_guardrail_compiled`, eliminating `39,999` redundant `json.dumps(sort_keys=True)` serializations.
2. **Union Alternation Prefilters (`_compile_union_prefilter`):** Merge same-flag exact/stem pattern tuples (partitioned into ASCII `re.IGNORECASE` vs Indic non-ASCII, plus `quote`/`clearance`/`hypo`/`inquiry`/`question_defect` cue groups) into single `.search()` prefilters; whenever a prefilter misses, skip the per-pattern loop cleanly, and whenever it matches, execute the exact original per-pattern `finditer` loop so span order and exclusions stay identical.
3. **Skip Redundant Normalized Pattern Scans:** Check `clause_norm != clause_raw` (`clause_norm_lower != clause_raw.lower()` for ASCII `IGNORECASE`) before re-running patterns on `clause_norm`.
4. **Fuzzy Token Cache + Deferred Benign Exclusion:** Extract ASCII candidate tokens `>= min_tok_len` once per clause; memoize `(cat.name, tok) -> matched_stem | None` in a bounded `50,000`-entry per-category dict cache for `process.extractOne(..., fuzz.ratio, score_cutoff=88)` (only `3.67 MiB` total traced footprint across 40k records); defer `_overlaps_benign_exclusion` strictly until an actual fuzzy match occurs.
5. **Lazy Word-Span Tokenization:** Delay `_WORD_SPAN_RE.finditer` (`raw_tokens` / `norm_tokens`) until at least one hazard candidate span exists in the clause.

**Verification of Zero Semantic Change:**
- **Exact Cryptographic Output Identity:** SHA-256 of serialized `list[PolicyAlert]` on `40,000` records (`seed = 42`) matched **bit-for-bit before and after**:
  - `inject_incidents = False` (`0` flagged): `5513c6f322487e403c28b18d91c231156ee28716c661049d742750dae737f419`
  - `inject_incidents = True` (`200` flagged): `86df2e0b5b0c458daad64c44635cfddaec9ba759a017147fabd839dbe494444f`
- **All Policy Suites Verified (`scripts/run_policy_challenge.py --all-suites` & QG1):** Frozen `56`-case (`32/0/0/24`, `F1 = 1.0000`), v2 dev `22`-case (`10/0/0/12`, `F1 = 1.0000`), v2 candidate `48`-case (`28/4/0/16`, `P = 0.8750, R = 1.0000, F1 = 0.9333`), `0` routing errors, plus full `test_policy_guardrail.py`, `test_policy_guardrail_qg1.py`, and `test_policy_challenge.py` (`13 passed`, including new batch-compile & config-mutation parity test).

---

## 7. Uninstrumented Cross-Scale Comparison (`1,000` to `40,000 × 40 × 30`, `SYNTHETIC_DEV_ONLY`)

All rows below executed in isolated fresh subprocesses **without `tracemalloc`**, with unreduced **`monte_carlo_null_simulations = 400`** and `|S| × |I|` closed hypothesis grids:

| Matrix (`Records × Stores × Cats`) | Reps | Hypotheses (`M`) | MC Draws (`seed=42`) | Scoring Median (`[Min, Max]`) | w/ Train Median (`s`) | Throughput (`rec/s`) | Peak RSS Median (`MiB`) |
|---|---:|---:|---:|---|---|---|---|
| `1,000 × 10 × 10` | `3` | `100` | `63,685` | `0.5478s` `[0.5449, 0.5508]` | `0.6886s` `[0.6823, 0.7131]` | `1,825.5` | `313.53` `[313.41, 314.20]` |
| `10,000 × 10 × 10` | `3` | `100` | `330,010` | `3.8410s` `[3.8079, 3.8457]` | `4.7483s` `[4.6725, 4.7720]` | `2,603.5` | `620.86` `[620.36, 621.42]` |
| `40,000 × 10 × 10` | `3` | `100` | `591,075` | `15.4102s` `[15.4030, 15.4974]` | `19.5533s` `[19.0420, 19.6064]` | `2,595.7` | `1,402.78` `[1,375.45, 1,444.23]` |
| **`40,000 × 25 × 30`** | **`3`** | **`750`** | **`15,514,029`** | **`21.8347s`** `[21.3180, 21.9550]` | **`30.8849s`** `[30.8725, 30.9248]` | **`1,832.0`** | **`1,450.34`** `[1,346.30, 1,466.62]` |
| `40,000 × 40 × 30` *(stress)* | **`1`** | `1,200` | `34,646,511` | `27.1544s` | `35.9860s` | `1,473.1` | `1,428.19` |

*(Comparing scaling regimes: going from `100 -> 1,200` hypotheses (`12x` grid size and `58.6x` MC draws, `0.59M -> 34.65M`) adds only `+11.74s` to `40,000`-record scoring runtime thanks to vectorized NumPy simulations and Besag–Clifford `h=25` adaptive stopping.)*

---

## 8. Suitability Assessment & Known Limits

- **Suitability Verdict (`PASS` on Single `16 GiB` Apple M4 Host):**
  - **Latest Re-Verification on `validation-sprint-post-build` (`fac0c63`, 3 isolated uninstrumented `40,000 × 25 × 30` runs, zero `tracemalloc`, unreduced `400` MC sims):** Scoring Wall Median **`22.4727s`** (`[21.7312s, 22.7043s]`, **`1,779.94 rec/s`**), Total w/ Train Median **`31.5803s`**, Peak RSS Median **`1,222.59 MiB`** (`15,514,029` MC draws at `seed=42`; stage-timed `22.35s` un-traced: `statistical_detection` `7.00s`, `policy_checks` `5.41s`, `classification` `3.55s`, `schema_validation` `3.11s`). See [`POST_BUILD_VALIDATION_SPRINT.md`](POST_BUILD_VALIDATION_SPRINT.md).
  - **Local Batch Operation:** Very comfortable — `~21.8s–22.5s` scoring (`~30.9s–31.6s` including training), `<1.5 GiB` peak RSS (`<10%` of `16 GiB` RAM).
  - **Typical Laptop Live Demonstration:** Responsive (`~0.55s` for `1k`-scale datasets, `<1.6s` for `363`-record demo).
  - **Expected `40,000`-Record Competition Workload:** Headroom is strong even up to `1,200` store × category hypotheses (`27.15s` scoring, `1,428 MiB` RSS).
- **Known Limits & Boundaries:**
  1. **Memory Footprint Scaling With Record Count:** Because Pydantic object models retain all `40,000` `RawRecord`, `NormalizedRecord`, `DeduplicationResult`, `PolicyAlert`, and `PredictionOutput` lists concurrently in memory, RSS rises to `~1.3–1.47 GiB` at `40k` records; scaling substantially beyond `100k` records (currently guarded in `ingestion/loader.py` by explicit file/row caps) would warrant streaming/columnar record batches.
  2. **Opt-In Neural Encoder Remains Excluded:** Benchmarks run the default Level 1 `TF-IDF + LogisticRegression` pipeline; enabling optional `level2_muril` CPU inference (`~70.3 rec/s` benchmarked previously) would add ~`9.5 min` at `40k` records.
  3. **Single-Repetition Stress Case & Unseen Real Data:** `40,000 × 40 × 30` ran `1` repetition (`27.15s`), and real organiser `RT-05` text length distribution, category count, and true classifier accuracy remain **`NOT EVALUATED — NO VALID RT-05 LABELS`**. Does not claim distributed multi-user web production deployment readiness.
