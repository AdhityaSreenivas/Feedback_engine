# Feedback Engine × RT-05: Audit Findings and Winning Build Plan

Prepared 2026-12-17; **amended 2026-12-17** after review of 12 suggested changes, and **re-checked 2026-12-18** against `evaluate.py` and the README (see §11). The audit itself was read-only. All numbers below were computed from the organiser pack. On the `r5/migration` branch, the evidence lives at `scripts/r5/` (audit and baseline scripts), `experiments/r5/phase0/` (audit JSON, baseline score and log, legacy test run) and `reference/r5_pack/` (untouched organiser copies + `SHA256SUMS.txt`).

Source of truth, in order: organiser `README.md` (identical in content to `RT_05_Instructions.pdf`, which is a print of the website page), `evaluate.py`, the six data CSVs. The handoff file was used as context and cross-checked; where it disagrees with what I observed, this document says so.

---

## 1. Headline findings (read this first)

1. **Baseline reproduced exactly: primary 0.4808** (classification 0.5791 = issue macro-F1 0.5590, severity wF1 0.4475, actionable F1 0.7507; lead 0.3333; 27 flags in the scored half, 0 rejected; precision statement 68.2% / 76.8%). Matches handoff §8 and the README's "≈0.48".
2. **Git state differs from the handoff.** `main` is *not* at `7ee11c1`. The reflog shows `main` was fast-forwarded to `cface84` on 2026-12-07 09:51 IST, and the local `origin/main` ref is also `cface84`. `validation-sprint-post-build` (= `cface84`) exists **only locally, not on origin**. Working tree clean. Nothing is lost, but the "main untouched" claim is stale.
3. **A simple, honest classifier already scores ~0.88–0.91 classification** on chronological folds (TF-IDF word+char → logistic regression, taxonomy severity floors, deterministic routability rule). That alone lifts primary from 0.48 to roughly 0.67–0.68 before any detector work. Exploratory probe, one config, not yet a committed experiment.
4. **The actionable label is two-thirds deterministic.** In all 3,000 labels: NI → never actionable; an IT record that is neither store-attributable (store_id or a named locality) nor IT23–IT29 is **never** actionable (205/205). So actionable = *is operational* ∧ *routable* (rule) ∧ *specific* (the only part to learn).
5. **Locality attribution is the single biggest detector lever.** 3,652 of 10,999 blank-store rows name exactly one store locality (0 ambiguous, no locality is a substring of another). On the public IT17 incident, week 6 has **1** record with a store_id but **3** once locality-named records are included. The baseline ignores blank-store rows, so it can't fire before the naive week.
6. **Week 20 (2026-08-10) is a chain-wide decoy:** about +300 app-crash (IT26) records and +77 payment failures (IT27) versus the prior 8-week mean, spread across stores. A per-store detector without chain-wide context would burn the whole flag budget there. This is precisely the "not every spike is a store problem" warning.
7. **Naive per-store Poisson ranking is not good enough.** It ranks the public incident 29th in week 6. An exposure-normalised Gamma–Poisson score with a channel-diversity bonus moves it to 10th (week 6), 5th (week 7), 1st (week 8). To get a top-3 flag 1–2 weeks before naive, Phase 3 needs better scoring (§6.3).
8. **80% of judging is not the score.** Rubric: Problem framing 20%, Technical soundness 25%, Hidden-split score 20%, Real-world usability 15%, Responsibility 15%, Demo 5%. The product (brief, routing, evidence, responsible AI) matters as much as the model.

---

## 2. Requirements and scoring summary

### 2.1 Mandatory deliverables (organiser README)
| # | Requirement | Where it's judged |
|---|---|---|
| R1 | Weekly one-page brief per region (5): top 5 issues, verbatim evidence quotes, affected stores, trend arrow vs last week | Demo, usability, framing |
| R2 | Routing: every issue → owner function + severity; escalation rule stated | Usability, framing |
| R3 | Emerging-issue detection: small-volume, sharply rising at one store, before it goes national | 40% of primary score |
| R4 | A score from `evaluate.py` | Hidden split 20% |
| R5 | Precision statement: of escalated, fraction truly actionable (plus actionable ∧ high/critical) | Responsibility, framing |
| S1 | Stretch: de-duplicate one incident reported across channels so it appears once | Technical depth |

### 2.2 Submission contract (exact)
- `teamID_R5.zip` = a fresh `git clone`. Root holds **only** `README.md`, `submission/`, `FULL_CODE/`, `.gitignore` (+ optional `LICENSE`).
- `submission/R5_predictions.csv`: `feedback_id,issue_type_id,severity,actionable`, all 39,769 rows, unique, valid values.
- `submission/R5_emerging_flags.csv`: `as_of_week_start,store_id,issue_type_id,confidence,evidence_feedback_ids`, header always, unique (week, store, type), Monday dates, confidence ∈ [0,1].
- `submission/detector_cmd.txt`: `python FULL_CODE/<script>.py --feedback {feedback} --as-of {asof} --out {out}`.
- Detector: reads **all** data from the folder containing `--feedback`; uses only rows with `created_at` ≤ as-of Sunday 23:59:59; own classifier trained only on public labels; offline; ≤10 min/week on laptop CPU; no hard-coded dates/weeks/store IDs/feedback IDs; must reproduce the submitted file week-by-week; must work on a disguised copy (new IDs, dates shifted whole weeks, localities unchanged) and possibly with a fresh unseen incident.
- `.gitignore` must list `data/`, `models/`, `.env`, `.venv/`, `node_modules/` and must **not** exclude the `submission/*.csv` files.

### 2.3 Scoring mechanics (from `evaluate.py`, verified line by line)
- `primary = 0.6·classification + 0.4·lead` → effective weights: **issue macro-F1 30%, severity wF1 15%, actionable F1 15%, lead 40%.**
- Macro-F1 averages only classes present in truth, so every rare class counts like a common one. The hidden set (~4,000 rows, weeks 14–26) oversamples rare types to ≥40 each, so its distribution resembles the public sample. `class_weight="balanced"` is appropriate.
- Missing predictions are scored as wrong, and for actionable they're forced to the *opposite* of truth.
- Lead per incident: `(clip(naive − yours, −2, 4) + 2) / 6`. Never flagged = 0, same week = 1/3, each week earlier +1/6.
- Only the **earliest valid** matching flag per incident counts. A flag must be on or after onset, at an incident store on or after `store_first_week_starts`, and of the exact issue type.
- Flood factor `min(1, 3 / (flags in scored half / 13))`. Rejected flags still count. Flags outside the scored half are ignored, so train-half flags don't consume hidden-test budget.
- Evidence rule: ≥2 *distinct* cited IDs passing (a) exists, (b) store_id matches **or** blank store_id and the lower-cased locality is a substring of the lower-cased text, (c) same Mon–Sun week, (d) issue type = your prediction (locally) / **true label** (organiser mode via `all_records_latent.csv`).
- Extra cited IDs that fail are only counted in `rejection_reasons`; the flag is still valid if ≥2 pass.
- `evaluate.py` hard-codes `PERIOD_START = 2026-03-30`. Disguised-copy runs are scored by the organisers separately; our detector must never assume that date.
- `flag_precision` = flags hitting an incident ÷ all flags. With 3 incidents and up to 39 flags it is naturally tiny. Never present it as alert precision.

### 2.4 What "maximum score" realistically looks like
- Classification: the probe gets 0.88–0.91; a tuned ensemble could plausibly reach about 0.92–0.94 on similar data (unverified).
- Lead on the public example: onset is week 5, but only **one** IT17 record at that store exists in week 5, so a valid (≥2 evidence) flag is impossible there. Week 6 (+2 → 0.667) is the true ceiling, and week 7 (+1 → 0.5) is a solid target.
- Public-split target: 0.6 × 0.92 + 0.4 × 0.67 ≈ **0.82** (vs 0.48). Hidden-split performance is unknown and must never be claimed.

---

## 3. Dataset audit (reproduced, machine-checked)

| Check | Result |
|---|---|
| `feedback.csv` | 39,769 × 6; IDs unique; 0 bad timestamps; all `YYYY-MM-DDTHH:MM:SS` without tz; range 2026-03-30 08:24:21 → 2026-09-27 23:53:08 |
| Store IDs | 10,999 blank (27.66%); 0 unknown non-blank IDs |
| Ratings | 17,212 blank; present only for in_app (100%) and online_review (96%) |
| Channels | in_app 13,340 (45% blank store, 67 chars avg) · online_review 9,602 (33%, 145) · call_centre_ticket 8,480 (22%, 348) · staff_shift_note 8,347 (0%, 65) |
| Weekly volume | 1,400–1,989; week 20 (2026-08-10) = 1,989, driven by a chain-wide IT26/IT27 wave |
| Exact-text repeats | 1,912 rows in repeated groups; 38,504 distinct texts |
| Locality attribution | 3,652 blank-store rows name exactly 1 locality, 0 name >1, 7,347 name none; no duplicate or nested localities |
| Labels | 3,000, all join, all weeks 1–13, all 33 classes; per-week 209–281 |
| Severity | low 1,696 · medium 743 · high 520 · critical 41. **0 labels below the taxonomy floor.** Critical: IT18 9, IT16 9, IT10 7, IT06 6, IT04 4, IT17 4, IT08 2 |
| Actionable | 1,776 / 1,224; NI never actionable; non-routable IT never actionable (205/205); routable IT actionable 77% (522 generic rants = 0) |
| Store master | 60 stores; regions S14/N13/W13/C11/E9; Market 26/Express 20/Hyper 14; footfall 2,900–62,500 |
| Public incident | EX-1 IT17 @ ST-D69EG (Saffron Market Kankarbagh, Patna, East), onset wk5, naive wk8, last wk11. Keyword count at the store by week: wk3 1, wk6 3, wk7 2, wk8 18, wk9 6 |

SHA-256 of every organiser file is in `reference/r5_pack/SHA256SUMS.txt`.

---

## 4. Existing Feedback Engine: what to keep, adapt, retire

Repo: `/Users/sas/Developer/zenith/Feedback_engine` (≈18.8k lines Python, 128 tests across 25 files, Streamlit + ReportLab). The legacy test suite is re-run unchanged on `r5/migration` in Phase 0, and its result is recorded in `experiments/r5/phase0/legacy_test_run.txt` (it was not runnable in the original Linux sandbox).

### 4.1 Reuse with light changes (sound and valuable)
- **Raw-text immutability, provenance, record-ID preservation** (ingestion design).
- **Identity-aware dedup states** (`dedup/exact.py`, 5 states). These become the S1 stretch goal and the investigation view.
- **Policy guardrail** (`policy/guardrail.py`, 705 lines, negation handling, multilingual lexicons). Reuse it as a product-side "safety review queue" and as a *feature* for the severity/critical head. It must not override model labels in the submission.
- **Routing/dispatcher + escalation dispositions** (`routing/`). Re-point them to `issue_taxonomy.csv` as the single owner/floor source.
- **Shared view-models and trend logic** (`dashboard/view_models.py`, `reporting/regional_brief.py: classify_wow_trend`, which already has NEW_THIS_WEEK semantics) and the dashboard↔PDF reconciliation tests.
- **Engineering hygiene**: security/PII masking module, CI, docs structure, judge Q&A habit.

### 4.2 Must change (obsolete assumptions found in code)
| Assumption | Where | R5 reality |
|---|---|---|
| Channels `online_review / app_rating / staff_whatsapp / call_transcript` | `contracts/schemas.py: SourceChannel`, loader | `online_review, in_app, staff_shift_note, call_centre_ticket` |
| Severity `LOW/MEDIUM/HIGH` (no critical, uppercase) | `SeverityLevel`, `configs/taxonomy.yaml` | `low/medium/high/critical` lowercase |
| `RawRecord.store_id` required (min_length=1) | `schemas.py` | 27.7% blank. Ingestion would reject them |
| tz-aware → UTC conversion | `ingestion/loader.py:86` | IST wall clock, no tz. Must never shift |
| 10 placeholder issue families | `configs/taxonomy.yaml` (`PLACEHOLDER_DEV_SCHEMA…`) | 33 IDs from `issue_taxonomy.csv` |
| Exposure = `store_size` proxy | `configs/exposure.yaml` | `avg_weekly_footfall` available (direct exposure) |
| Daily cadence, weekday factors, 2–3-day burst windows, 14-day fixed horizon, BY-FDR across family | `configs/stats.yaml`, `anomaly/*` | Weekly as-of ranking under a 3/week budget; FDR control is the wrong objective |
| `record_id` / `timestamp` / `raw_text` naming | contracts | `feedback_id` / `created_at` / `text` (keep internal names only via an explicit adapter) |
| Root-level repo layout | whole repo | Everything must live under `FULL_CODE/` |
| Heavy deps (polars, duckdb, lightgbm, pydantic; optional torch) | `pyproject.toml` | Fine for the app; the **detector path** should need only pandas/numpy/scipy/scikit-learn for a fast offline CLI |
| `.gitignore` ignores `outputs/*`, `*.joblib` | `.gitignore` | Fine, but must not catch `submission/*.csv`; must add `data/`, `models/`, `.env`, `node_modules/` |

### 4.3 Retire or quarantine (keep in history, out of the submission path)
Synthetic demo/scale generators, 25×30 benchmarks, the 28-class rehearsal, Round-2 intake scaffolding, the MuRIL path (all texts are Latin script; heavy and slow), and the committed `data/processed/*.duckdb` and `level1_baseline.joblib` (ignored, but present locally). Old statistical claims (BY-FDR tiers, the 40K benchmark) must not appear in R5 materials.

---

## 5. Requirement-to-code traceability matrix

| Req | Existing implementation | Reusable module | Gap | Change | Test | Priority |
|---|---|---|---|---|---|---|
| Ingest exact R5 schema | `ingestion/loader.py`, `contracts/schemas.py` | loader pattern, immutability | wrong channels, store_id required, UTC shift | R5 adapter: dtype=str, keep_default_na=False, blank store allowed, no tz conversion | schema tests on the real pack; disguised-copy test | P0 |
| Data read only from `--feedback` folder | none | — | missing | `r5io.load_bundle(feedback_path)` resolves all 5 files beside it, fails closed if absent | test that fails when a file is missing; test that no other path is opened | P0 |
| Taxonomy single source | `configs/taxonomy.yaml` (placeholder) | routing config plumbing | wrong content | load `issue_taxonomy.csv` at runtime; YAML only for display overrides | owner/floor parity test vs CSV | P0 |
| Store attribution | none for locality | security text utils | missing | two functions: `official_belongs` (exact evaluator substring rule, used for flags/evidence) and `product_attribution` (conservative, display/routing, persists method/confidence) | parity test vs real `Evidence.belongs` on full + disguised data | P0 |
| Issue head (33-way) | `models/classifier.py` (LR/LGBM, calibration) | bundle/fit/predict API | 10-class config, old features | word 1–2 + char_wb 2–5 TF-IDF, channel token, customer-turn extraction, balanced LR; ensemble challengers | chrono folds, per-class F1, beats baseline every fold | P0 |
| Severity head | same | calibration | no critical, no floor | 4-class model + harm-evidence features + exact floor post-processing | floor never violated; critical recall reported | P0 |
| Actionable head | same | — | semantics differ | `is_IT ∧ routable(rule) ∧ specific(model)` | routability rule audit = 100% on labels; F1 per fold | P0 |
| `R5_predictions.csv` writer | `evaluation/official_harness.py` | harness | format | exact writer + validator mirroring `evaluate.py` loaders | 39,769 rows, unique, valid values | P0 |
| Weekly causal detector CLI | `anomaly/*` (daily, FDR) | Gamma–Poisson math, dispersion diagnostics | cadence, budget, evidence, chain context | new `FULL_CODE/detect.py` (§6.3) | as-of truncation test; full = week-by-week byte equality | P0 |
| Evidence validator | none | — | missing | shared module re-implementing checks (a)–(d), run before any flag is written | unit tests incl. locality and week edges | P0 |
| Flag budget | none | — | missing | configurable cap 3/week + repeat suppression unless materially stronger evidence | budget test | P0 |
| Disguised-data rehearsal | `rehearse_round2_cutover.py` (concept) | ideas only | missing | utility: remap IDs consistently, shift dates by k weeks, run 13 weeks, compare flags modulo mapping | automated test | P0 |
| Score + precision statement | `evaluation/metrics.py`, runner | metrics | not wired to official scorer | wrapper that calls untouched `evaluate.py` and archives JSON | score regression test | P0 |
| Regional brief (×5, one page) | `reporting/regional_brief.py` | trend logic, PDF builder | old taxonomy, ranking | documented top-5 ranking, quotes with feedback_id, affected stores, arrows, owner, severity, action | one page per PDF; counts reconcile with dashboard | P1 |
| Routing + escalation rule | `routing/dispatcher.py`, `escalation.py` | yes | old owners/floors | owner from taxonomy; escalation rule table (§7) | every IT has an owner; NI → none | P1 |
| Safety/policy queue | `policy/guardrail.py` | yes | old categories | map lexicon domains → IT04/06/08/10/16/17/18; single-record review items | guardrail regression suite | P1 |
| Dedup / incident view (stretch) | `dedup/exact.py` | 5 states | cross-channel near-dup | add same-store/same-type/≤7-day linking with text similarity; never drop rows | lineage tests | P2 |
| Dashboard | 7 Streamlit pages | views, view-models | data model | R5 pages (§7) | KPI reconciliation tests | P1 |
| Packaging | none | — | layout | `FULL_CODE/` move, root README, `.gitignore`, `make_zip.sh` from fresh clone | fresh-clone e2e test | P0 |
| Onsite adaptability | config layer | yes | — | all thresholds/taxonomy/owners in config; new category = CSV row | "add a class" drill | P1 |

---

## 6. Winning technical design

### 6.1 Classification (54% of primary via 0.6 × 0.9)
1. **Text view:** lower-case, NFKC, keep emojis as tokens. For call-centre transcripts, build `customer_turns` (concatenate `Customer:` spans) as an extra field and keep the full text too. Add a channel token.
2. **Features:** word 1–2 TF-IDF + char_wb 2–5 TF-IDF (handles Hinglish/Tamil/Marathi transliteration and typos), plus a few transparent indicator features: harm lexicon (hospital, injury, allergic reaction, vomiting…), digital cues, locality-found flag, rating (weak), text length bucket.
3. **Models:** balanced logistic regression as default; challengers are calibrated LinearSVC, Complement NB / NB-SVM, and a soft-vote ensemble. Keep LightGBM only if it wins on chrono folds. No transformer unless it wins by a clear margin within CPU/offline limits (unlikely to be worth it).
4. **Severity:** predict impact with a 4-class model, then `final = max(floor, impact)`. Critical needs harm evidence. Measure critical and high recall explicitly.
5. **Actionable:** apply the rules first (NI → 0; non-routable → 0). A model learns *specificity* only on routable IT rows. Threshold tuned on chrono folds for F1.
6. **Semi-supervised boost (candidate):** self-training on the ~36.7k unlabelled rows with high-confidence pseudo-labels, then re-validate on the chrono folds. Exact-text label propagation (README guarantees identical text ⇒ identical issue type), leakage-safe across folds.
7. **Validation (amended):** two *development* folds (weeks 1–7→8–9, 1–9→10–11) for all tuning and model selection, plus one **locked confirmation** fold (1–11→12–13). The locked fold is run **once**, on the single configuration already chosen on the development folds. It is never used to choose between candidates. If its result is disappointing, that is reported, and any later re-tuning is recorded as having seen the locked fold. A leave-region-out diagnostic is reported but not used for selection. Select on the **official composite**, not accuracy. Fixed seeds; every run writes config + metrics JSON.
8. **Honest public scores (amended):** the public-train performance we quote is the **out-of-fold temporal** score (development folds + locked fold). Running `evaluate.py` on `R5_predictions.csv` from the model trained on all 3,000 labels is an **in-sample** number. It is always labelled that way, and never presented as expected hidden performance.
9. **Final model for submission:** trained on all 3,000 labels, then predict all 39,769 rows.

### 6.2 Store attribution: two separate functions (amended)
- **`official_belongs(record, store)`**: an exact reproduction of `evaluate.py`'s `Evidence.belongs()` (lines 192–215), the evaluator's semantics taking precedence over any rule we would prefer:
  - A **non-blank** `store_id` matches only by equality after upper-casing. It never falls back to locality, even if the text names the flagged store's locality.
  - A **blank** `store_id` matches when the locality, `store_name.split(" ", 2)[2].lower()`, is a plain **substring** of `text.lower()`, with no word boundaries and no normalisation. Unknown store or empty locality → no match.
  - The rest of the evidence check mirrors the evaluator too: cited IDs are stripped, upper-cased and de-duplicated in order (`;` or `,` separators), and the week is `created_at` normalised to the date, counted in whole weeks from the period start, so it is derived from the calendar rather than a literal in our code.
  - Used for evidence selection, flag validation and detector counting, so our evidence semantics can never disagree with the scorer.
- **`product_attribution(record)`**: conservative attribution for display and routing. It may add word-boundary checks and record `attribution_method` / `attribution_confidence`. It never feeds the official flag files.
- **Parity tests:** run `official_belongs` and the real `evaluate.Evidence.belongs` (imported read-only from `reference/r5_pack/evaluate.py`) over every (record, store) pair needed by every candidate flag on the full data and on a disguised copy, and assert identical results. Add synthetic edge cases where a word-boundary rule would disagree: a locality embedded inside a longer word, mixed case, a non-blank store_id whose text names another store's locality, and nested localities. On today's data the two rules agree (no locality is nested in another), but the split protects against a disguised or onsite store list where they wouldn't.
- Unresolved rows stay unassigned and are never guessed.

### 6.3 Emerging detector (40% of primary)
**Scoring insights that drive the design:**
- Only the *earliest* valid flag per incident counts, so a repeat flag on the same store×issue adds lead **only if the earlier one fails** (for example, if its evidence is misclassified under the hidden true-label check). **Amended policy:** suppress repeats of an open store×issue by default. Allow a repeat only when the new week's evidence is materially stronger, defined in config: more high-confidence evidence records, higher surprise, or the earlier flag had weak evidence confidence. Every emitted flag still consumes budget. The product shows open issues as "ongoing" either way.
- Budget: start with a hard cap of **3 flags/week** (configurable), which guarantees flood = 1 with no hindsight. An adaptive allocation (for example, carrying unused slots forward causally) may be tested **only** on held-out injection scenarios, and adopted only if it wins there.
- Cite **all** same-store, same-week records predicted as that type, ordered by classifier confidence. Validity needs ≥2 *truly* correct among them, and extra genuine IDs cost nothing. Require ≥2 records with high type-confidence before flagging, because hidden check (d) uses true labels.
- Locality-attributed records count toward both detection and evidence.

**Signal (per week W, per store s, per operational type i, data ≤ Sunday of W):**
1. **Exposure (amended):** primary exposure is `avg_weekly_footfall` from the store master, because the organiser supplies it and it is the direct measure of customer traffic. Expected count `E = footfall_s × chain rate of i per footfall (prior ≤8 weeks)`, shrunk toward the store's own history with a Gamma–Poisson posterior. Store size, format and the store's own feedback volume are *secondary* inputs: prior pooling by format, and a sensitivity analysis reported in the model card. The exposure choice is fixed by this principle, not picked by scoring against the single public incident.
2. Surprise = Poisson/NegBin upper-tail p of the observed count, plus a 2-week CUSUM term for gradual ramps.
3. **Chain-wide context (amended: soft, not a veto):** chain-wide movement of type i (how many stores rose, and the chain total versus its own baseline) enters the ranking as a context feature that lowers, but never zeroes, a store's score. The chain lift is computed **leave-one-store-out**, so a store's own spike never discounts itself. A store that shows material excess against **its own** footfall-adjusted baseline keeps its local candidacy (the "material excess" threshold is in config), even when other stores rose too. This matters because a multi-store incident may need separate store flags. Chain-wide movements are also shown separately in the product as a "national movements" panel.
4. **Corroboration (amended):** the dataset has **no reporter identity field**, so the plan never counts or claims "distinct reporters". Corroboration uses distinct feedback IDs, channel diversity, time spread within the week, and probable incident associations (§6.5), always labelled *probable*, never *confirmed*.
5. Rank, apply minimum evidence (≥2 high-confidence records), apply the repeat-suppression policy above, take the top 3.

**Causality (amended after review; one code path, no mode switch):**
- Each weekly run drops every feedback row after the as-of Sunday 23:59:59 before doing anything else. Week boundaries come from `--as-of` and the supplied `week_calendar.csv`, never from literals. Hidden labels, incident keys and future annotations are never read.
- The classifier is trained at runtime on the public labelled rows **whose feedback record is available in that run** (present in the supplied file and ≤ as-of Sunday).
  - **Hidden-period submission behaviour:** for every scored week 14–26, all 3,000 public labels are earlier than the as-of week. The rule therefore trains on the full public sample, exactly what the amendment asks for.
  - **Public historical replay behaviour:** for weeks 1–13, the same rule automatically becomes walk-forward training, which excludes labels from later weeks.
- I am deliberately not adding a separate "research mode" flag. The organiser's detector checklist (item 4) says the command uses **only rows with `created_at` ≤ that week's Sunday**. A replay of week 5 that trained on labels of week-9 records would therefore break the contract, so walk-forward is required for weeks 1–13, not optional. With one code path, the two behaviours can never drift apart, and a jury inspecting the code sees no switch that could look like hindsight. The README documents both behaviours and labels the public replay as the research view.
- Documented consequence: local evidence check (d) uses `R5_predictions.csv` (the full-sample model), while train-half flags come from the walk-forward model. A small number of train-half flags may therefore validate differently from how they were selected. This is reported, not hidden.
- The full-period flags file is produced by calling the same weekly function for each week, and a test asserts byte equality with the week-by-week CLI runs.

**Development without overfitting the one public example:** build a held-out synthetic-injection bench. Inject labelled-style incident records into copies of the stream (single-store burst, gradual ramp, multi-store spread, cross-channel copies, chain-wide decoys like week 20, Express vs Hyper stores) using templates paraphrased from *training* texts of the type. Tune on one seed set, report on a separate one. Report the public example only as a sanity check. Never hard-code anything about EX-1.

**Runtime:** TF-IDF+LR on 3k labels trains in seconds, and scoring 40k rows takes seconds. Target <60 s/week on a laptop.

### 6.4 Compliance hardening (avoid any disqualification) (amended)
- **Disguised-data fixtures (primary test, not a grep):** a utility that (1) remaps every feedback_id and store_id consistently across `feedback.csv`, `feedback_labels_train.csv` and `store_master.csv`, (2) shifts every date (created_at, week_calendar, and `--as-of`) by whole weeks k ∈ {−3, 5, 52}, and (3) preserves store names, localities and all cross-file joins. Then it runs the weekly CLI for all 13 scored weeks with networking disabled, reverses the ID and date mappings on the output, and asserts equality with the original run. A second fixture injects a fresh unseen incident into the disguised copy and checks that it is detected, with valid evidence.
- **Truncation fixture:** the same week's output from a file cut at the as-of Sunday must equal the output from the full file.
- **Static literal check (secondary):** scoped to runtime detector and classifier code under `FULL_CODE/` only. Docs, tests and example fixtures are excluded so the check stays meaningful. It fails on literal `ST-`/`FB-` IDs, ISO dates and hard-coded week numbers.
- All data paths derived from `Path(args.feedback).parent`. Week boundaries computed from `--as-of` (Monday normalisation) and `week_calendar.csv`.
- CPU timing log per week, fresh-clone end-to-end test.
- Never edit `evaluate.py` or `baseline.py`. Keep them as reference copies with matching SHA-256 values.

### 6.5 Deduplication and incident association (amended)
Every original feedback row and ID is preserved: in `R5_predictions.csv` (always 39,769 rows), in official evidence lists, and in the product. Association is a separate *link* table, never a filter. The existing five states (which include `CONFIRMED_DUPLICATE`, an over-claim with no reporter IDs) are replaced by:
- `EXACT_TEXT_REPEAT`: identical normalised text.
- `PROBABLE_CROSS_CHANNEL_COPY`: same store, same issue, different channel, within a few days, high text similarity.
- `POSSIBLE_SAME_INCIDENT`: same store, same issue, same window, lower similarity.
- `INDEPENDENT_LOOKING`: same store and issue, but no textual or timing link.
- `UNRESOLVED`: insufficient attribution (for example, no store).

The UI says "probable" or "possible", never "confirmed duplicate" or "unique reporter". The investigation view collapses a probable group into one incident card that lists every underlying feedback ID.

---

## 7. Product layer (the other 80% of judging)

**Policy source (amended):** owners and severity floors are read only from `issue_taxonomy.csv` at runtime. No duplicated mapping exists in code or YAML; a parity test enforces this. The policy guardrail may raise human-review alerts, but it never overwrites the submitted issue-type prediction. Its output is a separate column and queue.

**Escalation rule (stated in README, dashboard and PDF):**
- P1 Safety review: any record predicted in a type whose taxonomy floor is `high`, with severity ≥ high, or critical anywhere. A single record is enough. Status stays *Unverified* until a human confirms. The review target (default "same day") is **our configurable product recommendation, not an organiser SLA**, and is labelled as such.
- P2 Emerging store issue: detector flag (≥2 same-week evidence records), routed to the owner function.
- P3 Weekly operational: the regional top 5 (ranking below).
- National movements (chain-wide spikes) go to the owning function's head-office lead.

**Regional top-5 ranking (amended: one deterministic method):** for region R and week W, for each operational type i, take the actionable records attributed to R's stores.
- `rate_i = 1000 × count / Σ avg_weekly_footfall of R's stores`.
- `priority_i = rate_i × severity_weight`, where the severity weight is the mean over records with low 1, medium 2, high 4, critical 8 (weights in config).
- Rank by `priority_i` descending. Ties are broken by number of P1 records, then number of affected stores, then issue_type_id ascending.
- **Trend arrow:** compares `rate_i` in W against W−1. ↑ if it rose more than 20%, ↓ if it fell more than 20%, → otherwise; **NEW** if W−1 had zero (no percentage is shown). Thresholds are in config.
- Digital records (IT23–IT29) with no attributable store are reported in a chain-level digital section, not forced into a region.

**Regional brief (one page × 5):** top 5 issues with owner, severity mix (counts per level), affected stores, trend arrow and normalised rates for both weeks, and 2 verbatim quotes each with feedback_id, channel, date and attribution method (PII masked). Also emerging flags for the region, P1 safety items, and a footnote with the precision statement. The five PDFs and the dashboard are rendered from **one view-model**, with a reconciliation test asserting identical numbers.

**Dashboard pages:** Regional Brief · Emerging Issues (why flagged: expected vs observed, chain context, evidence list) · Safety Review Queue · Team Action Queues (5 owners, status workflow) · Evidence & Incident Explorer (dedup lineage, stretch S1) · Store Network (per-1,000-footfall rates) · Model & Evaluation Lab (official score JSON, per-class F1, confusion, critical recall, precision statement, limitations) · **As-of Replay** (pick a week; the app recomputes using only data up to that Sunday, proving causality live to the jury).

**Responsibility (15%):** model card, data card, explicit "synthetic data" notice, unverified vs confirmed states, no LLM-invented labels, PII masking in quotes, human-in-the-loop for safety, honest separation of public score / exploratory validation / unknown hidden score.

---

## 8. Phased build plan and commit sequence

Work on a new branch `r5/migration` from verified `cface84`. One reviewable commit per item; independent workstreams are never combined in one commit. Each commit has tests; nothing merges to `main` without your approval. `level2/overnight-build` is compared commit by commit for useful unique changes (cherry-pick candidates are listed for your approval) and is never merged wholesale. The `FULL_CODE/` move (1.1) is a pure structural commit with no behaviour change. Imports, CI, app startup, the full test suite and a fresh-clone run are verified immediately after it, before any model or detector work lands.

**Phase 0: Ground truth (½ day)**
0.1 Push `validation-sprint-post-build` to origin as a backup (it's local-only today). *Approved.*
0.2 Create `r5/migration` from `cface84`. Copy the pack into ignored `data/r5/` and the untouched organiser references into `reference/r5_pack/` with `SHA256SUMS.txt`. (With 1.1 the references moved to `FULL_CODE/reference/r5_pack/` and the pack CSVs to the ignored root `data/`.)
0.3 Commit the audit script and JSON report (this document's §3) and the baseline score JSON and log.
0.4 Re-run the old test suite on your Mac to record the starting point.

**Phase 1: Layout and contracts (1 day)**
1.1 `git mv` the project into `FULL_CODE/`. Root README stub, `.gitignore` per contract, CI paths updated.
1.2 `r5io` loader (bundle from `--feedback` folder), taxonomy-as-CSV, store attribution ladder, week utilities. Tests include a disguised-copy fixture.
1.3 Submission validators that mirror `evaluate.py`'s loaders.

**Phase 2: Classification (2–3 days)**
2.1 Experiment harness: two development folds + one locked confirmation fold, out-of-fold composite report, in-sample scores labelled as such.
2.2 LR baseline for the three heads, plus floor and routability rules. Expected ≈0.88–0.91.
2.3 Challengers (SVM, NB-SVM, ensemble, customer-turn view, harm features, self-training). Keep only measured wins.
2.4 Model card, then generate `R5_predictions.csv` and score with the untouched evaluator.

**Phase 3: Detector (3–4 days)**
3.1 Shared evidence validator + flag writer + budget/suppression.
3.2 Synthetic-injection bench (tuning and held-out seeds) + week-20-style decoy.
3.3 Detector v1 (footfall-exposure Gamma–Poisson + soft chain-wide context + channel/ID corroboration). Backtest, then the public sanity check.
3.4 `FULL_CODE/detect.py` CLI, `detector_cmd.txt`, full-vs-weekly equality test, disguised rehearsal, offline and timing tests.

**Phase 4: Product (3 days)**
4.1 View-models on R5 data, brief ranking rule, five one-page PDFs, reconciliation tests.
4.2 Dashboard pages (§7), including As-of Replay and the Model Lab.
4.3 Safety queue from the guardrail, mapped to the 7 high-floor types.
4.4 Stretch: probable/possible incident association (§6.5) with full lineage; no rows ever dropped.

**Phase 5: Package and rehearse (1 day)**
5.1 Final README (setup, data placement, outputs, detector, causal statement, escalation rule, precision statement, limitations).
5.2 `make_zip.sh` from a fresh clone, then validate the zip.
5.3 Judge rehearsal: live 13-week detector run on a disguised copy, demo script, Q&A.

**Phase 6: Onsite readiness**
Config-only drills: add a category, change an owner or floor, change the budget or window, add a channel. Each drill should take minutes, not code changes.

---

### Final acceptance rule (amended)
Nothing counts as complete because a synthetic test or the one public incident passed. Each major model, detector or interface decision must be backed by all of the following, where they apply: chronological validation (development folds + locked fold), held-out injection scenarios, exact evaluator parity, and reproducible execution on the disguised dataset. The public incident is a sanity check only.

## 9. Risks and how the plan handles them
- **Overfitting EX-1:** a held-out injection bench and a no-literal-ID test. The public example is reported only as a sanity check.
- **Hidden evidence check uses true labels:** minimum-confidence evidence gating; cite all genuine records.
- **Chain-wide decoys:** soft chain-wide context feature (never a veto) and a separate national-movements panel.
- **Temporal drift in weeks 14–26:** chrono validation, plus monitoring prediction-mix shifts week over week in the Model Lab.
- **Critical sparsity (41):** harm features, explicit recall reporting, no keyword inflation.
- **Packaging/causality disqualification:** automated fresh-clone, disguised, offline and timing tests before submission.

## 10. Open questions for you
1. ~~Should I push `validation-sprint-post-build` to origin as a backup, and branch `r5/migration` from `cface84`?~~ Approved 2026-12-17.
2. Is anything on `level2/overnight-build` (32 commits not on main, diverged) still wanted, or is it superseded?
3. ~~What is your team ID and zip name?~~ ZE26R13, zip `ZE26R13_RT05.zip` (final guidelines, 2026-12-19; earlier ZE2K26264).

## 11. Amendment log (review of 12 suggested changes, 2026-12-17)
| # | Suggestion | Verdict | Change |
|---|---|---|---|
| 1 | Separate official vs product locality matching, with parity tests | Accepted | §6.2 rewritten; matrix row updated |
| 2 | No "distinct reporter" claims | Accepted (my error) | §6.3 corroboration; §6.5 |
| 3 | Chain-wide context as a soft feature, not suppression | Accepted | §6.3 item 3; §9 |
| 4 | Footfall as primary exposure, not chosen on the public incident | Accepted | §6.3 item 1 |
| 5 | Full-sample training for the hidden period plus a separate walk-forward research mode | Goal accepted, mechanism adjusted | One code path: training on labels whose records are available as of the run gives exactly full-sample training for weeks 14–26 and walk-forward for weeks 1–13, with no mode switch (§6.3 Causality) |
| 6 | Locked confirmation fold; out-of-fold reporting; label in-sample scores | Accepted | §6.1 items 7–8; Phase 2.1 |
| 7 | Configurable budget; adaptive only on held-out injections; do not ban repeat flags outright | Accepted | §6.3 scoring insights; matrix |
| 8 | Association states without uniqueness claims; preserve every row | Accepted | §6.5 (replaces `CONFIRMED_DUPLICATE`) |
| 9 | Floors from taxonomy CSV only; guardrail never overwrites; P1 target labelled configurable | Accepted | §7 policy source and escalation rule |
| 10 | Deterministic top-5 ranking, normalised trends, single view-model | Accepted | §7 ranking rule |
| 11 | Real disguised-data fixtures; scope literal checks to runtime code | Accepted | §6.4 |
| 12 | Branch from cface84; review level2 selectively; isolate FULL_CODE move | Accepted | §8 preamble |
| — | Final acceptance rule | Accepted | §8 end |

### Second check, 2026-12-18 (same 12 points, verified against `evaluate.py` and the README)
All 12 points and the final acceptance rule were already reflected. Four places were tightened:
| # | Gap found | Fix |
|---|---|---|
| 1 | `official_belongs` didn't say that a non-blank store_id never falls back to locality, or how IDs and weeks are normalised | §6.2 now spells out the exact `Evidence.belongs()` semantics; parity tests add word-boundary edge cases |
| 3 | "Excess beyond the chain-wide lift" was stricter than "material excess vs its own baseline", and could hide stores in a multi-store incident | §6.3 item 3: local candidacy depends on the store's own baseline; chain lift is leave-one-store-out |
| 5 | The one-code-path choice needed a contractual reason | §6.3 Causality cites detector checklist item 4: training on later records in a week-1–13 replay would break the rule, so walk-forward is required there |
| 6 | "Locked fold run once per candidate shortlist" still let the locked fold pick between candidates | §6.1 item 7: run once on the single configuration chosen on the development folds |

Evidence paths were also updated to the committed locations (§3, header), the test-suite note was revised (§4), and Phase 0 / open question 1 were marked approved.

### Phase 3 build notes, 2026-12-18
These are decisions made while building the detector. None of them changes the rules above.

**Evidence threshold.** A record counts toward a flag's minimum of 2 when its issue type is predicted with probability 0.7 or more.
- This is the only bench grid point that beat the defaults on the tuning seeds.
- The cited list still contains every same-store, same-week record of that type.

**Repeat suppression.** It is recomputed inside each run.
- The run replays its own selection over the previous 8 weeks, with the same model and the same data.
- The CLI therefore needs no state file, and per-week runs equal the full-period file.

**Injection bench.** Injected magnitudes are scaled until the organiser's naive rule fires 1 to 6 weeks after onset.
- That rule is computed on organic counts, using the full-label model's predicted types for unlabelled rows, plus the injected records.
- This keeps every scenario one that the naive detector would eventually catch, as the scored incidents are.

**Disguise invariance.** Training rows are put in a canonical order.
- The order is by creation time, text, channel and labels.
- Ties are broken on store name, creation time and text, never on ids.
- The calibrated SVM's internal folds depend on row order, so without this a shuffled disguised copy could change the flags.

### Phase 3.1 and Phase 4 notes, 2026-12-18
**Evidence threshold changed from 0.7 to 0.5.**
- The EX-1 diagnostic (`experiments/r5/phase3/EX1_DIAGNOSTIC.md`) showed that the 0.7 gate blocked a top-ranked candidate.
- It also showed that the Phase 3 bench was overconfident, because it injected paraphrases of trained texts.
- The corrected bench withholds the source texts' labels.
- The change was decided on fresh held-out seeds (2001–2036): 0.417 → 0.491, with decoy scenarios better and the budget unchanged.
- The Phase 3 held-out seeds are spent.
- The safety-priority boost for high-floor types was tested and not adopted.
- No rule refers to EX-1's type, store or weeks.

**Phase 4 product.**
- `r5/product/view_model.py` is the single view-model for the five PDFs and the dashboard.
- The ranking, trend and escalation rules are as in §7.
- Trend labels are plain text (UP, DOWN, FLAT, NEW) so that the PDF base fonts render exactly what the dashboard shows.
- The existing deterministic safety lexicon is a second opinion that never changes a prediction.
- Dashboard statuses are session-only.

### Phase 4.4 and Phase 5 notes, 2026-12-18

**Phase 4.4 incident association (§6.5).**
- `r5/product/association.py` builds a link table over the as-of week and the 7 days before it, reading nothing after the as-of Sunday.
- Similarity is character 3–5-gram TF-IDF cosine on the customer text. Probable means another channel, within 3 days, similarity ≥ 0.60; possible means within 7 days, similarity ≥ 0.30. These thresholds were set before validation and not tuned afterwards.
- Linked records form cards that list every feedback id. Predictions, flags and evidence lists are untouched (tested).
- Validation, blinded pair sample from four hidden-period weeks, judged by the AI assistant blinded to the state (not a person):
  - probable: 23 of 28 judged the same incident (3 unclear, 2 not);
  - possible: 6 of 30 (10 unclear);
  - unlinked same-store, same-issue pairs: 0 of 20.
- Validation, bench with known cross-channel copies: 88.4% of 829 copy pairs linked as probable or exact; 76.3% of probable or exact links touching an injected record were true copy pairs.

**Phase 5 packaging.**
- `make_zip.sh ZIPNAME [REF]` builds the zip from a fresh clone with `git archive`. Only `README.md`, `.gitignore`, `submission/` and `FULL_CODE/` are included. The team id is ZE26R13, so the zip is `ZE26R13_RT05.zip`.
- `rehearse_zip.py` runs the organisers' check on the zip, offline. On the zip of the Phase 5 branch it rebuilt all 75 flags identically, at 15.4 s a week at most, and the untouched evaluator ran cleanly.
- Every README command was re-run from a fresh clone after the documented setup; all exited 0. The two submission CSVs were rebuilt byte for byte and both benches reproduced their committed results.
- That re-run found one reproducibility gap: the novel-text bench's "current" candidate followed the detector default, which had changed to the adopted 0.5. It is now pinned to the Phase 3 setting (0.7), and a re-run of the first seeds matches the committed rows exactly.
- The disguised 13-week rehearsal (5.3) is the test `test_disguised_rehearsal_gives_the_same_flags`.
- The demo script and judge Q&A are in `docs/r5/`.

### Phase 6 notes, 2026-12-18

- The detector and brief settings moved into `configs/r5/detector.json` and `configs/r5/product.json`. They are read by `detect.py`, the dashboard and `make_briefs.py`, and a test keeps them equal to the code defaults, so the submitted files are unchanged. Unknown keys and wrong types are errors.
- The escalation-rule text now follows the brief's top-N.
- Six drills (new category, owner or floor change, budget or evidence threshold, new channel, new store and region, brief top-N) each pass with data or settings edits only: `tests/r5/test_onsite_drills.py` and `docs/r5/ONSITE_PLAYBOOK.md`.
- The RT-05 code was formatted and linted with ruff (settings in `pyproject.toml`), and public functions gained docstrings and type hints. There were no behaviour changes: the full suite, including byte-for-byte reproduction of both submission files, passed after the pass.
