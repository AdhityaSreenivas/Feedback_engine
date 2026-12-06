# Judge Technical Q&A Reference (`RT-05` Feedback Engine)

> **Grounded Disclosure:** All architectural claims, limits, timings, and synthetic challenge results below come directly from verified codebase behavior and benchmark runs. **No unseen organiser Round 2 `RT-05` accuracy numbers are claimed (`NOT EVALUATED — NO VALID RT-05 LABELS`).**

---

### Q1. Why use TF-IDF + Logistic Regression by default instead of MuRIL / an LLM?
Two evidence-backed reasons:
1. **Deployment Efficiency & Zero-Bloat Core:** On `40,000` synthetic records (`25 stores × 30 categories`), TF-IDF + calibrated Logistic Regression scored end-to-end (including full pipeline stages and 30.4M Monte Carlo draws) in **`122.6s` median (`326.2 rec/s`, `1.50 GiB` peak RSS)** with zero GPU/PyTorch requirement. By contrast, frozen `google/muril-base-cased` CPU inference benchmarked locally at **`70.27 rec/s` (`batch_size=8`)** — ~`9.5 minutes` for embedding extraction alone at 40k scale — while requiring `torch` + `transformers` (`1.17 GiB` peak RSS even on `128` records).
2. **Unproven Accuracy Gain Pending Real Labels:** Without human-annotated Round 2 RT-05 ground truth, promoting a heavier neural backbone would add operational cost without measured gain. Frozen MuRIL (`enabled: false`) is wired cleanly behind identical split/calibration harnesses in `scripts/evaluate_model_candidates.py` to promote *only* if Round 2 held-out evaluation proves superiority.

### Q2. Why not use a pre-trained sentiment model to prioritize store alerts?
Sentiment polarity (`NEGATIVE` vs `POSITIVE`) conflates actionable operational failures (*"UPI counter 2 timeout"*) with non-actionable venting (*"worst trip ever!"*) and misses calm factual reports (*"Freezer 2 reading +9C"*). Our annotation workflow (`validate_not_sentiment_label()`) and evaluation pipeline explicitly block sentiment datasets/labels from masquerading as operational RT-05 categories, severity, or actionability.

### Q3. How do you detect emerging anomalies if no incident lasts a single fixed duration?
Every non-safety `(store, issue)` hypothesis runs **two complementary temporal detectors** calibrated over the horizon:
1. **Exact Negative Binomial Posterior Predictive Rolling Burst (`[2, 3]` days)** — catches sharp acute spikes (e.g., Scenario A: 6 reports in 36h -> `q_BY = 0.00049`).
2. **One-Sided Poisson Likelihood-Ratio CUSUM ($\kappa = 3.5$)** — accumulates sustained positive rate shifts over many days even without a dramatic single-day spike (Scenario B: `[1, 1, 1, 2, 2, 2, 3]` -> `CUSUM M = 11.88`, `q_BY = 9.6e-07`, and Scenario B in `outputs/demo` `DEMO-ST-06` -> `M = 16.90`).
Their horizon p-values combine via `bonferroni_min_2` ($p_{\text{comb}} = \min(1, 2 \min(p_{\text{cusum}}, p_{\text{burst}}))$).

### Q4. How do you prevent large flagship stores from drowning small express stores?
Historical and expected daily rates multiply an empirical Bayes store-stratum rate $\hat{\lambda}_{s,k}$ by the normalized exposure weight $w_s$ (default `store_size / mean(store_size)` proxy, or direct external `exposure_weight` from footfall/transactions when supplied) and normalized day-of-week factors $\gamma_d$ ($\text{mean} = 1.0$). All 14-day Gamma–Poisson baseline estimation precedes the horizon with a **3-day guard band** (`guard_band_days = 3`) so incipient anomalies cannot contaminate their own baseline. In Scenario F, a large flagship (`12,000 sq ft`) with proportional steady traffic stays at `WATCHLIST` (zero false alarm), while express `DEMO-ST-04` (`450 sq ft`) triggers at `8` reports (`rate = 71.33 / w_s`).

### Q5. How do you control false positives across `stores × categories` (`750–1,200` simultaneous tests)?
1. **Closed Hypothesis Family:** Always tests the full configured `S × K` grid (verified in `40000x25x30` -> `750` hypotheses, `40000x40x30` -> `1,200` hypotheses) independent of observed counts — zero cherry-picking by active cells.
2. **Unreduced Monte Carlo Calibration + Besag–Clifford Early Stopping:** Default `monte_carlo_null_simulations = 400` adaptive budget (`compute_adaptive_mc_budget(M, alpha)`) stops extreme non-significant tails early while maintaining tight p-value resolution near FDR significance (`30.4M` sims at `750` hypotheses in `15.86s` via vectorized NumPy).
3. **Benjamini–Yekutieli (BY) FDR Control (`method="by"`):** Handles arbitrary positive or negative correlation across categories within a store without assuming independence. On 20 stochastic Monte Carlo trials (`40` hypotheses/seed), empirical FDR was `0.075` and per-hypothesis false-alert rate was `0.00658` at the `q <= 0.15` gate.

### Q6. Why do safety/allergen/hygiene/misconduct alerts bypass statistical volume gates (`vol=1`)?
Serious hazards (exposed live wire, peanut contamination, cockroach in dairy cooler, extortion/abuse by staff) cannot wait for multiple customers to suffer injury before clearing an FDR threshold. Stage 2 evaluates deterministic rule/fuzzy/context checks independently in parallel with ML classification and escalates every match immediately at `vol=1` to `HIGH_SAFETY_REVIEW`.

### Q7. Do you treat automated safety matches as confirmed incidents, and can a single bug misroute them?
**No on both counts:**
- Every automated match starts strictly as **`VerificationStatus.UNVERIFIED`** (`requires_human_review = True`) with explicit UI/PDF warnings that it awaits human specialist triage.
- **Policy-Domain Routing Override:** Ownership is resolved deterministically via editable `policy_domain_routing` in `configs/department_routing.yaml` (`physical_safety -> Store Ops`, `hygiene -> Store Ops`, `allergens -> Merchandising`, `staff_misconduct -> HR`) while **preserving** the classifier's `pred_issue` separately. Even when the ML head predicts `Cold_Chain_Failure` on `"exposed live wire near chiller"`, Store Ops still receives the physical-safety alert (`UNASSIGNED` / `RoutingConfigurationError` surfaces immediately if any domain is unmapped).

### Q8. How do you stop bot/staff re-ingestion or cross-channel forwarding from inflating burst statistics?
`deduplicate_exact()` operates over a 72-hour window with five explicit states while preserving every record verbatim:
- **Excluded from statistical counting (`eligible_for_counting = False`):** `CONFIRMED_DUPLICATE` (same `(reporter_id, normalized_text)` or `(source_record_id, ingestion_provenance)`) and `CROSS_CHANNEL_COPY` (explicit `copy_provenance_id` linkage).
- **Retained (`eligible_for_counting = True`):** `UNIQUE`, `INDEPENDENT_IDENTICAL` (identical text with verified *distinct* `reporter_id`/`message_id` — preserved as genuine multi-person corroboration), and **`DUPLICATE_CANDIDATE`** (same text/store/channel within 72h *missing* sender/message IDs — retained conservatively for count tracking but flagged **`confirmed_independent_corroboration = False`** in evidence views with explicit warnings so missing IDs are never presented as proven independent witnesses).

### Q9. How do you handle negations, reported denials, and hypotheticals in safety text?
`guardrail.py` splits each normalised message on contrastive discourse markers (`but`, `however`, `yet`, `par`, `lekin`, `though`, etc.) and evaluates negation per clause so `"Floors were clean (no spills), however live wire sparked"` still triggers. If a clause contains `quoted_or_denial_cues` (e.g., `"claimed no"`), denial wording overrides suppression and flags `is_quoted_or_denial = True`. However, our honest Challenge Pack (`docs/verification/POLICY_CHALLENGE_RESULTS.md`) shows real remaining limits (`F1 = 0.6897`, `P = 0.769`, `R = 0.625`): unpunctuated clause-wide `"no"` can over-suppress hazards in the same `"and"` clause (`"broken glass ... and no caution sign"`), and idiomatic unigrams (`"sticker shock"`, `"expired coupon"`, `"sparklers"`) cause false positives.

### Q10. How do you handle EN, Hinglish, Hindi, Tamil, Marathi, typos, emojis, and truncated texts?
`normalize_record()` preserves `raw_text` byte-for-byte, applies Unicode NFKC, maps hazard/sentiment emojis to semantic tokens (`[EMOJI_ANGRY]`, `[EMOJI_PEST]`, `[EMOJI_SHOCK]`), expands staff WhatsApp shorthand (`frzr -> freezer`, `chlr -> chiller`, `wshrm -> washroom`), strips call-centre greetings, runs RapidFuzz repair (`ratio >= 88`, length `>= 5`) on a curated EN/HI/TA/MR retail vocabulary, sets `is_truncated` on trailing ellipses, and tags script/cue languages. Native Devanagari/Tamil script safety terms currently lack native-script entries in `safety_lexicons.yaml` (documented as a Round 2 config extension in `POLICY_CHALLENGE_RESULTS.md`).

### Q11. What happens when a new store opens (`cold start`) or has mixed/zero historical feedback?
`estimate_empirical_bayes_priors()` pools Gamma priors $(\alpha_0, \beta_0)$ hierarchically from `(region_format, issue_type)` -> `(store_format, issue_type)` -> global prior (`default_prior_alpha = 0.5, beta = 5.0`), flagging `cold_start_status = True` and `baseline_source` transparently when store history is sparse (`< min_history_days`). Held-out test stores in cross-validation can warm up statistical priors solely from *unlabelled* historical predicted counts (filtered by actionability gate $\tau = 0.65$) without leaking held-out labels.

### Q12. How do you guarantee zero temporal, duplicate, or calibration leakage during evaluation?
`build_leakage_free_splits()` enforces:
1. Group-level anchor placement by `dedup_group_id` so duplicates and cross-channel copies never straddle train/val/test.
2. Stratified leave-store-out holdout by region (`train_stores` disjoint from `heldout_stores`); any cross-store duplicate copy bridging train and held-out stores is cleanly excluded (`excluded_cross_store_bridge_ids`).
3. Calibrated probability heads fit Platt scaling (`sigmoid`) strictly on a chronological tail (`calibration_fraction = 0.20`) of `chrono_train` after `base_train`, never touching `val` or `test`. Verified automatically by `audit_split_integrity()`.

### Q13. How fast and memory-safe is the system at the full `40,000`-record scale?
Benchmarked over 3 repeats (`SYNTHETIC_DEV_ONLY`, Apple M4 10-core CPU, 16 GiB RAM) with unreduced `400` MC simulations:
- **`40k × 10 × 10` (`100` hypotheses):** median **`113.0s`** scoring (`353.9 rec/s`), **`1.22 GiB`** peak RSS.
- **`40k × 25 × 30` (`750` hypotheses, 30.4M MC sims):** median **`122.6s`** scoring (`326.2 rec/s`), **`1.50 GiB`** peak RSS (`policy_checks` `54.2s` is the primary runtime hotspot due to per-clause regex calls; statistical testing takes only `15.9s`).
- **`40k × 40 × 30` (`1,200` hypotheses, 47.3M MC sims):** **`129.5s`** scoring (`308.8 rec/s`), **`1.56 GiB`** peak RSS.

### Q14. How smoothly can this adapt when the Round 2 organiser dataset, 30-class taxonomy, and `evaluate.py` arrive?
Zero core Python rewrites required:
- Swap `configs/taxonomy.yaml` + `configs/department_routing.yaml` + `configs/safety_lexicons.yaml`.
- Use `eval.yaml: schema_mapping` / `channel_aliases` if organiser CSV/Parquet headers or channel names differ, and `store_master.exposure_weight` (or aliased footfall column) when real traffic replaces `store_size`.
- Run `scripts/validate_round2_data.py --audit-splits` (handles `<=100k` rows, sparse CSV columns past row 1,000, mixed `Z`/offset/`YYYY/MM/DD` timestamps) -> dual annotate (`data/annotations/`) -> compare models cleanly with `scripts/evaluate_model_candidates.py --mode evaluate`.

### Q15. How do SLAs and Week-over-Week trends avoid misleading operators?
- **No Invented SLAs:** `department_routing.yaml` renders `"Immediate human safety triage required"` without fabricated hour bounds; operational targets are explicitly labeled configurable suggested targets.
- **Canonical WoW Logic (`NEW_THIS_WEEK`):** Dashboard Overview and ReportLab PDF share `classify_wow_trend()`. When prior 7-day normalized rate is `0` and current rate is positive, both render **`NEW_THIS_WEEK`** rather than dividing by zero or displaying `0%`.

### Q16. What are the biggest honest limitations of the current prototype?
1. **No Measured Organiser RT-05 Accuracy Yet:** 0 real organiser labels exist in repo; synthetic accuracy must never proxy real performance.
2. **Policy Guardrail Lexical/Scope Limits:** Rule-based safety checks had `F1 = 0.6897` on our 56-case adversarial challenge pack — unpunctuated `"no"` suppresses hazards in the same `"and"` clause, idiomatic terms (`"sticker shock"`) cause FPs, and native Devanagari/Tamil script hazards need config terms added.
3. **`store_size` Proxy Until Footfall Arrives:** Normalizing by square footage approximates customer exposure; true footfall or transaction counts should populate `exposure_weight` in Round 2.
4. **`policy_checks` CPU Throughput Hotspot (`54.2s` at 40k):** Functional at ~`326 rec/s`, though pre-compiling lexicon regexes per run (future optimization) could cut 40k wall time roughly in half.
