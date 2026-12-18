# Feedback Engine — Final Judge Demonstration Walkthrough (`5–7 Minutes` + `2-Minute` Fallback)

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

> **Provenance & Scope Disclosure (`SYNTHETIC_DEMO_ONLY`):** Every record, store metric, safety flag, statistical escalation, and PDF shown in this demonstration is produced deterministically (`seed=42`) from **`SYNTHETIC_DEMO_ONLY`** / **`SYNTHETIC_DEV_ONLY`** fixtures. None of these metrics represent hidden Round 2 organiser accuracy (`RT-05` real labels remain `NOT EVALUATED — NO VALID RT-05 LABELS`).

---

## 0. Pre-Demo Preparation & Approved Single Judging Route (`30 Seconds`)

Run once from the repository root (`Feedback_engine/`) before presenting:

```bash
# 1. Regenerate deterministic 363-record multilingual bundle, demo Level 1 model, & Regional PDFs (~2s)
.venv/bin/python scripts/generate_demo_data.py --output-dir outputs/demo --seed 42 --run-pipeline

# 2. Launch the Voice-of-Store Operations Control Room
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.address 127.0.0.1 --server.port 8505
```

### Approved Judging Route (Avoid Mode Confusion)
- **Important Difference Between the Two UI Modes:**
  - **Startup `Demo Mode (SYNTHETIC_DEV_ONLY)`** loads a compact in-memory fixture (`239` records, `6` stores, `60` hypotheses, `2026-11-01 10:05` to `2026-11-21 20:09`, `6` policy alerts, `4` statistical escalations) so zero-config launches never fail.
  - **Judging Demonstration Route — `Uploaded / Local Data Mode`** loads the regenerated **`outputs/demo/` (`363`-record, `8`-store)** bundle containing the complete EN / Hinglish / Hindi / Marathi / Tamil dataset, both `DEMO-ST-04` burst and `DEMO-ST-06` gradual CUSUM incidents, the `DEMO-REC-0352` ML-override live-wire alert, all 5 deduplication states (`DEMO-REC-0357..0363`), and identical numbers in `Regional Overview` and the downloaded PDF briefs.

**Before starting your timer (pre-load `outputs/demo/` in the sidebar):**
1. Left sidebar -> `Operational Data Mode` -> select **`Uploaded / Local Data Mode`**.
2. `Input Source` -> select **`Local Filesystem Paths`**.
3. `Trusted Level 1 Model (.joblib)` -> keep auto-discovered **`demo_level1_model.joblib`** (`outputs/demo/demo_level1_model.joblib`).
4. `Feedback File Path` -> enter `outputs/demo/demo_feedback.parquet`.
5. `Store Master File Path` -> enter `outputs/demo/demo_store_master.csv`.
6. Click **`Process & Load Workspace`** (`0.34s` pipeline runtime; keep Page 1 `Regional Overview` open).
7. Keep fallback files open in another tab/window if needed: [`outputs/demo/pipeline_outputs/regional_brief_South.pdf`](../outputs/demo/pipeline_outputs/regional_brief_South.pdf) (`4,658 B`) and [`regional_brief_West.pdf`](../outputs/demo/pipeline_outputs/regional_brief_West.pdf) (`4,548 B`).

---

## 1. Pre-Flight Verified KPI & Record Integrity Sheet (`seed=42`, `outputs/demo/`)

Every count below was recalculated and verified directly from regenerated `outputs/demo/` artifacts and headless `AppTest` rendering across all 7 UI pages:

| Verification Item | Verified Value | Exact Unit / Breakdown |
|---|---|---|
| Seed & Provenance | `seed = 42` | `SYNTHETIC_DEMO_ONLY` (`DEMO_MANIFEST.json`) |
| Record Count | `363` (`361` eligible) | `359 UNIQUE + 1 INDEP_IDENTICAL + 1 DUP_CANDIDATE + 1 CONFIRMED_DUP + 1 CROSS_CHANNEL_COPY` |
| Store Count & Regions | `8` (`4 West`, `4 South`) | Express (`450–550`), Standard (`2,600–3,200`), Flagship (`9,500–10,000` sq ft; `22.2x` max/min ratio) |
| Category Taxonomy | `10` categories | Closed family from `configs/taxonomy.yaml` |
| Reporting Period | `2026-11-01 08:00` to `2026-11-28 19:00` | `14`-day statistical horizon `2026-11-15..28`; WoW windows `2026-11-21..28` vs `2026-11-14..21` |
| Channel Distribution | `363` across all `4` channels | `online_review = 155`, `app_rating = 94`, `staff_whatsapp = 62`, `call_transcript = 52` |
| Language Distribution | `6` clusters + truncation | `en = 217`, `hi_en = 116`, `mr_en = 11`, `hi = 8`, `mr = 6`, `ta = 5` (`is_truncated = 1`) |
| Policy Alerts (`vol=1`) | `108` unique flagged records | `174` raw matched spans (`60` `hygiene`, `33` `staff_misconduct`, `14` `allergens`, `1` `physical_safety`); `55 South + 53 West`; plus `1` clean negation suppressed (`DEMO-REC-0355`) |
| Statistical Hypothesis Family | `80` (`8 × 10`) | `40 South + 40 West`, fixed before inspecting counts |
| Operational Escalation Groups | `2` corroborated groups | `DEMO-ST-04 × Cold_Chain_Failure` (`q_BY = 0.00002` / `1.64e-05`) & `DEMO-ST-06 × Billing_POS_Failure` (`q_BY = 0.00018` / `1.79e-04`) |
| Watchlist Groups | `42` | `20 West + 22 South` monitor-only `(store, issue)` groups |
| Suppressed Groups vs Records | `8` groups / `35` records | `8` `SUPPRESSED` `(store, issue)` groups (`4 West + 4 South`, `General_Praise_Noise`) vs `35` suppressed individual records |
| Team Queues (`160` total) | `Store Ops 73`, `Supply Chain 23`, `Merchandising 20`, `Digital 11`, `HR 33` | `110 action_required` (`108` safety + `2` op esc) + `42 monitoring` + `8 suppressed_archive` |
| South PDF Brief (`4,658 B`) | `40` hypotheses | `55` Policy Reviews, `1` Op Escalation, `22` Watchlist, `4` Suppressed |
| West PDF Brief (`4,548 B`) | `40` hypotheses | `53` Policy Reviews, `1` Op Escalation, `20` Watchlist, `4` Suppressed; **`NEW_THIS_WEEK`** (`Physical_Safety_Hazard`) & **`↑ >999%`** (`Cold_Chain_Failure`) |

---

## 2. Seven-Scene Master Walkthrough (Story, Controls, Record IDs & Guardrails)

### Scene 1 — The Operational Problem (0:00–0:45)
- **Page / Controls:** Top banner of Page 1 (**`Regional Overview`**), sidebar **`Operational Data Mode`** showing **`Uploaded / Local Data Mode`** (`363 / 363` records).
- **Record IDs:** Cohort overview across `online_review` (`155`), `app_rating` (`94`), `staff_whatsapp` (`62`), `call_transcript` (`52`).
- **What the Judge Should Observe:** Retail complaints arrive unstructured across four noisy channels and six language/code-mix forms with typos and WhatsApp shorthand. Notice also the explicit disclosure: synthetic verification fixtures are cleanly tagged, while unseen RT-05 ground truth has not been evaluated.
- **What to Say:** *"Retail operations teams don't lose visibility because customers stay silent — they lose visibility because urgent problems hide inside thousands of multilingual reviews, app notes, WhatsApp messages, and call logs. Generic sentiment labels tell you someone was unhappy, not whether a freezer failed or a live wire sparked. Here we're running the deterministic 363-record multilingual bundle in Local Data Mode."*
- **What NOT to Claim:** Do *not* claim the `363`-record bundle reflects real-world classifier accuracy or unseen Round 2 F1.

### Scene 2 — Regional Overview & Unit Separation (0:45–1:45)
- **Page / Controls:** Page 1 (**`Regional Overview`**): top 6 metric cards, **`Distribution Across Owning Teams`**, **`Top Emerging Issues`**, and **`Week-over-Week Trend Comparison`**.
- **Record / Group IDs:** `363` Records, `8` Stores, `108` Policy Reviews (`vol=1`), `2` Op Escalations (Groups), `42` Watchlist Groups, `35` Suppressed Records (`8` suppressed groups in caption; `2` duplicates excluded; `1` duplicate candidate).
- **What the Judge Should Observe:**
  - Every unit is kept separate and never conflated: individual **records** (`363`, `35` suppressed), individual **vol=1 policy alerts** (`108`), and `(store, issue)` **hypothesis groups** (`2` escalations, `42` watchlist, `8` suppressed across `80` total pairs).
  - In **Week-over-Week Trend Comparison**, zero-prior emerging safety issue **`Physical_Safety_Hazard`** shows **`NEW_THIS_WEEK`** (`1.254 / w_s` vs `0.000`) instead of `0%` or a divide-by-zero error.
- **What to Say:** *"At the regional level we deliberately separate units so leaders never confuse volume with confirmed incidents: 363 raw records across 8 stores boil down to 108 individual unverified safety triage flags, just 2 statistically corroborated operational incident groups, and 42 passive watchlist groups — while excluding 2 proven duplicates before counting. Even on Week-over-Week trends, brand-new hazards like Physical Safety render `NEW_THIS_WEEK` rather than misleading percentages."*
- **What NOT to Claim:** Do *not* call `108` Policy Reviews "108 confirmed real accidents" or compare `108` individual flags against `2` store–issue escalation groups as identical units.

### Scene 3 — Sudden Operational Incident (`Cold_Chain_Failure` at Express Store) (1:45–2:50)
- **Page / Controls:** Click sidebar **`Navigation`** -> **`Weekly Action Brief`** -> click tab **`Statistical Operational Escalations (2)`** -> expand **`Verbatim Quotes (3) & Record IDs`** on `DEMO-ST-04`. (Optional quick preview: show **`DEMO-ST-04`** rank #1 on Page 6 **`Store & Issue Trends`**).
- **Record IDs:** **`DEMO-REC-0321`** through **`DEMO-REC-0328`** at **`DEMO-ST-04`** (`West`, `express`, `450 sq ft`, exposure weight `w_s = 0.1121`).
  - `DEMO-REC-0321` (`staff_whatsapp`): *"Freezer #2 subah se warm +9C hai doodh spoil ho raha"* (Hinglish)
  - `DEMO-REC-0322` (`online_review`): *"Dairy chiller broken milk warm when picked up"* (EN)
  - `DEMO-REC-0323` (`app_rating`): *"குளிர்சாதன பெட்டி சூடாக உள்ளது பால் கெட்டுவிட்டது"* (Tamil)
  - `DEMO-REC-0324` (`call_transcript`): *"Thank you for calling Retail Care. Caller: ice cream melted in freezer 2 at express store"* (EN call log)
  - `DEMO-REC-0325` (`staff_whatsapp`): *"Frzr #2 cooling band hai curds puffed up +10C"* (WhatsApp shorthand `frzr -> freezer`)
- **What the Judge Should Observe:** `8` total supporting reports (`6` in horizon across `3` distinct horizon channels, exposure rate `71.333 / w_s`), expected baseline only `0.013/day`; **Negative Binomial Burst `p = 0.00000` (`burst_horizon_p = 2.07e-08`, `CUSUM M = 5.95`)**; cohort-wide **`Store–Issue q_BY = 0.00002` (`1.64e-05`)** across all 80 hypotheses; routed `CORROBORATED` `HIGH` -> **`Supply Chain`**. Because exposure weight $w_s = 0.1121$ normalizes for store footprint, an express store triggers reliably instead of being drowned out by 10,000 sq ft flagships.
- **What to Say:** *"Look at our first escalation at DEMO-ST-04, a small 450 sq ft express outlet. Eight reports arrived across Hinglish WhatsApp shorthand, Tamil app reviews, web reviews, and call logs. On raw counts a tiny express store gets buried under our 10,000 sq ft flagships, so we normalize against each store's Gamma–Poisson exposure weight. Even six horizon reports against an expected 0.013/day trips our exact Negative Binomial burst detector (`q_BY = 0.00002`), sending a corroborated Cold Chain alert straight to Supply Chain."*
- **What NOT to Claim:** Do *not* cite `w_s` as live customer footfall — clarify `store_size` is the baseline proxy until transaction/footfall data populates `exposure_weight`.

### Scene 4 — Gradual Accumulation Caught by CUSUM (`Billing_POS_Failure`) (2:50–3:45)
- **Page / Controls:** Still inside **`Weekly Action Brief`** -> **`Statistical Operational Escalations (2)`**, scroll to the second card (**`DEMO-ST-06`** -> **`Billing_POS_Failure`**) and expand **`Verbatim Quotes (3) & Record IDs`**.
- **Record IDs:** **`DEMO-REC-0329`** through **`DEMO-REC-0351`** (plus `DEMO-REC-0025`, `DEMO-REC-0045` = `25` supporting records; `19` in horizon) at **`DEMO-ST-06`** (`South`, `standard`, `3,000 sq ft`, `w_s = 0.7477`). Spotlight **`DEMO-REC-0329`** (`[drift-1]`) -> **`DEMO-REC-0340`** (*"POS counter 2 pe UPI QR fail aur card swipe timeout hua [drift-12]"*) -> **`DEMO-REC-0351`** (`[drift-23]`).
- **What the Judge Should Observe:** Instead of a single huge jump, complaints ramp steadily (`[2, 2, 3, 3, 4, 4, 5]` over 7 days vs `exp/d = 0.154`), accumulating **`CUSUM M = 16.85`** (`cusum_p = 0.00003`, **`q_BY = 0.00018`**), routed `CORROBORATED` `HIGH` -> **`Digital`**.
- **What to Say:** *"Now compare that acute burst to DEMO-ST-06. There was no dramatic single-day spike here — POS and UPI timeouts ramped quietly over a full week. A simple daily threshold misses slow drifts like this, whereas our Poisson LR-CUSUM detector accumulates sustained excess evidence day after day (`M = 16.85`, `q_BY = 0.00018`), routing a Digital escalation before checkout queues worsen."*
- **What NOT to Claim:** Do *not* say a single fixed 1-day threshold or rolling burst alone is enough; emphasize dual Burst + CUSUM complementarity (`bonferroni_min_2`).

### Scene 5 — Single-Record Safety Override & Config-Driven Routing (3:45–4:50)
- **Page / Controls:** Switch tab to **`Immediate Policy Review (108)`**, OR open Page 4 (**`Safety & Policy Review Centre`**); use **`Filter by Policy Trigger Domain`** to highlight `physical_safety` (or scroll card table).
- **Record IDs:**
  - **`DEMO-REC-0352`** (`DEMO-ST-02`, `staff_whatsapp`): *"Exposed live wire near chiller motor causing electric shock spark hazard ⚠️"*
  - **`DEMO-REC-0353`** (`DEMO-ST-03`, `online_review`): *"Shop staff claimed no allergen risk, par biscuit pack had crushed peanuts inside causing reaction"* (`Quoted/Denial = True`, -> **`Merchandising`**)
  - **`DEMO-REC-0354`** (`DEMO-ST-07`, `call_transcript`): *"Cashier shouted abuse and asked bribe..."* (-> **`HR`**)
  - Contrast with **`DEMO-REC-0355`** (`DEMO-ST-01`): *"Store was spotless with no expired items and no allergen contamination anywhere 👍"* (`policy_flag = False`, `negation_suppressed = True`).
- **What the Judge Should Observe:**
  - `DEMO-REC-0352` triggers immediately at **`volume = 1`** regardless of statistical sample size.
  - Prominent **`UNVERIFIED`** badge and **"Immediate human safety triage required"** (no invented SLA hours).
  - **`Classifier Pred (preserved): Cold_Chain_Failure`** (saw the word `"chiller"`) sits separately from **`Policy Owner: Store Ops`** (`physical_safety -> Store Ops` from `configs/department_routing.yaml`), proving an ML category error never misroutes an urgent shock hazard away from Store Ops.
- **What to Say:** *"On life-safety, allergens, hygiene, and misconduct, you cannot wait for multiple customers to get hurt to clear a statistical FDR test. Even a single WhatsApp report about an exposed live wire (`DEMO-REC-0352`) bypasses statistics into mandatory safety review. Critically: the ML classifier saw 'chiller' and predicted Cold_Chain_Failure, which normally goes to Supply Chain — yet we preserve the original ML label and let our editable policy-domain routing override send Physical Safety straight to Store Ops, explicitly badged `UNVERIFIED` for human verification. Notice too `DEMO-REC-0353` catches a quoted staff denial while `DEMO-REC-0355`'s clean praise negation stays suppressed."*
- **What NOT to Claim:** Do *not* call `UNVERIFIED` policy hits confirmed incidents or imply the 2-hour response time from legacy briefs still exists (SLAs are configurable, never invented).

### Scene 6 — Evidence Drill-Down & Duplicate Proof Separation (4:50–5:55)
- **Page / Controls:** Click sidebar **`Navigation`** -> **`Issue Investigation & Evidence Drill-Down`**.
  1. Set **`Inspect Store`** -> **`DEMO-ST-05`** (or **`Provenance Scope`** -> **`Candidates & Excluded Copies`**) to inspect `DEMO-REC-0357`, `0358`, `0359`.
  2. Switch **`Inspect Store`** -> **`DEMO-ST-01`** (`0360/0361`) and **`DEMO-ST-02`** (`0362/0363`), then expand **`Linked Store–Issue Hypothesis Group Summary`**.
- **Record IDs:**
  - **`DEMO-REC-0357` (`UNIQUE`), `DEMO-REC-0358` (`CONFIRMED_DUPLICATE`), `DEMO-REC-0359` (`CROSS_CHANNEL_COPY` linking `Canonical ID = DEMO-REC-0357`)** -> `Volume Eligible = False`, `Confirmed Indep. = False`. Raw text stays intact for auditors; only double counting is blocked.
  - **`DEMO-REC-0360` / `DEMO-REC-0361` (`INDEPENDENT_IDENTICAL`)** -> distinct `reporter_id`: `Volume Eligible = True`, `Confirmed Indep. = True`.
  - **`DEMO-REC-0362` / `DEMO-REC-0363` (`DUPLICATE_CANDIDATE`)** -> anonymous repeated online review lacking IDs: `Volume Eligible = True` conservatively, **`Confirmed Indep. = False`** with explicit orange repeat-candidate warning.
- **What the Judge Should Observe:** Provenance distinguishes copied evidence (`0358/0359`) from independent witnesses (`0360/0361`) and unverified anonymous repeats (`0362/0363`), while the hypothesis expander proves **`Store–Issue q_BY`** attaches to `(Store × Issue)` rather than individual messages.
- **What to Say:** *"Before acting on an anomaly, investigators need to know whether five reports mean five customers or one pasted complaint. At DEMO-ST-05, `DEMO-REC-0358` and forwarded WhatsApp `0359` stay visible for audit with `Volume Eligible = False` so copies never inflate counts. Conversely, `DEMO-REC-0360/0361` preserve distinct customer IDs as verified witnesses, whereas anonymous repeats `0362/0363` carry an explicit unverified-candidate warning. And expanding the linked group table proves `q_BY` is a family-wide hypothesis statistic, never a single-message p-value."*
- **What NOT to Claim:** Do *not* claim `DUPLICATE_CANDIDATE` proves multiple independent victims (explicitly flagged `Confirmed Indep. = False`).

### Scene 7 — Exposure Trends & Regional PDF Reconciliation (5:55–6:50)
- **Page / Controls:** Click **`Store & Issue Trends`** (top bar chart -> `DEMO-ST-04` ranks #1 at `116.071 / w_s` actionable rate ahead of `DEMO-ST-01` `10,000 sq ft` flagship at `37.721 / w_s`) -> switch to **`Regional PDF Export`** -> choose **`West`** -> click **`Download West Regional Brief PDF`** and inspect **`PDF Content Preview — Top 5 Regional Issues`**.
- **Exact Reconciled Numbers:**
  - `West` PDF (`4,548 B`): **`53` Policy Reviews, `1` Op Escalation (`DEMO-ST-04 × Cold_Chain_Failure`), `20` Watchlist, `4` Suppressed** (`40` tested hypotheses). Top 5 table displays **`Physical_Safety_Hazard`** as **`NEW_THIS_WEEK`** (`Store Ops`, `UNVERIFIED`, `DEMO-ST-02`) and **`Cold_Chain_Failure`** as **`↑ >999%`** (`Supply Chain`).
  - `South` PDF (`4,658 B`): **`55` Policy Reviews, `1` Op Escalation (`DEMO-ST-06 × Billing_POS_Failure`), `22` Watchlist, `4` Suppressed** (`40` tested hypotheses).
- **What the Judge Should Observe:** Dashboard metrics and ReportLab PDF exports share `build_regional_summary()` and `classify_wow_trend()`, guaranteeing 1:1 count and trend reconciliation.
- **What to Say:** *"Notice on Store Trends how normalization surfaces tiny DEMO-ST-04 at #1 by actionable rate per square foot instead of raw-volume flagships. Finally, clicking Regional PDF Export generates a 1-page printable brief for West or South whose alert counts, team attributions, `NEW_THIS_WEEK` labels, and caveats reconcile one-to-one with the live control room."*
- **What NOT to Claim:** Do *not* present synthetic demo PDFs as live regional audits.

---

## 3. Timing Playbooks (`7-Minute`, `5-Minute`, and `2-Minute Fallback`)

Use the exact table below depending on slot length:

| Time Block | `7-Minute` Full Technical Demo | `5-Minute` Core Judging Walkthrough | `2-Minute` Executive / Fallback Pitch |
|---|---|---|---|
| **0:00–0:30** | **Scene 1 + Load (`outputs/demo`)**: Briefly show provenance warning + load check. | *(Pre-loaded on Page 1)* **Scene 1**: Frame multi-channel multilingual ops problem & disclosure. | *(Pre-loaded on Page 1)* **Scene 1+2**: Problem + **`Regional Overview`** (`363` -> `108` vol=1 safety / `2` stat groups / `42` watch). |
| **0:30–1:30** | **Scene 2 (`Page 1`)**: Walk all 6 KPI cards + `Owning Teams` + `NEW_THIS_WEEK`. | **Scene 2 (`Page 1`)**: Walk unit separation + `NEW_THIS_WEEK` (`0:30–1:15`). | **Scene 3+4 (`Page 2`)**: Show **`DEMO-ST-04`** sudden multilingual burst (`q_BY = 0.00002`) & **`DEMO-ST-06`** CUSUM drift (`M = 16.85`). |
| **1:30–3:30** | **Scene 3 & 4 (`Page 2`)**: Walk `DEMO-ST-04` (`0321..0328`) NegBin burst AND `DEMO-ST-06` (`0329..0351`) CUSUM ramp + Trend rank contrast. | **Scene 3 & 4 (`Page 2`)**: Highlight `DEMO-ST-04` (`0321..0325` Hinglish/Tamil) NegBin burst & `DEMO-ST-06` (`0340`) CUSUM (`1:15–2:30`). | **Scene 5 (`Page 4`)**: Show **`DEMO-REC-0352`** exposed wire `vol=1`, `UNVERIFIED`, ML `Cold_Chain` -> `Store Ops` policy override (`1:15–1:40`). |
| **3:30–5:00** | **Scene 5 (`Page 4`)**: Walk `DEMO-REC-0352` ML override (`Cold_Chain -> Store Ops`), `0353` quoted denial, `0354` HR, `0355` clean negation. | **Scene 5 (`Page 4`)**: Spot `DEMO-REC-0352` ML override + `0353` quoted denial (`2:30–3:30`). | **Scene 6+7 (`Page 7` / PDF)**: Show `0358/0359` dup exclusion point & open **`West` PDF** (`53/1/20/4`, `NEW_THIS_WEEK`) (`1:40–2:00`). |
| **5:00–6:15** | **Scene 6 (`Page 5`)**: Inspect `0357/0358/0359`, `0360/0361`, `0362/0363`, + Hypothesis Group table. | **Scene 6 (`Page 5`)**: Show `0357/0358/0359` copy exclusion & `Store–Issue q_BY` expander (`3:30–4:25`). | *(Buffer for Q&A: point to `JUDGE_QA.md` & `EVALUATION.md` — `40k` uninstrumented in `21.83s` / `1,832 rec/s`, Gate 1 `128`-case kit, Gate 2 `22.46B` draws GP FDR `0.0025–0.0203 @ 0.05`.)* |
| **6:15–7:00** | **Scene 7 (`Page 6` & `Page 7`)**: Store Trends express #1 rate + `West` PDF reconcile (`4,548 B`). | **Scene 7 (`Page 7`)**: Switch to **`Regional PDF Export`**, select `West`, highlight `NEW_THIS_WEEK` + reconcile (`4:25–5:00`). | — |

---

## 4. Live Demo Failure Fallbacks
1. **Browser / Port Delay:** Present pre-generated [`regional_brief_South.pdf`](../outputs/demo/pipeline_outputs/regional_brief_South.pdf) (`4,658 B`), [`regional_brief_West.pdf`](../outputs/demo/pipeline_outputs/regional_brief_West.pdf) (`4,548 B`), and [`level1_summary.json`](../outputs/demo/pipeline_outputs/level1_summary.json) directly, citing the `AppTest` 7-page verification (`131/131` passing pytest suite, `90%` branch coverage).
2. **UI File Upload Timeout:** Always prefer **`Input Source -> Local Filesystem Paths`** pointing to `outputs/demo/demo_feedback.parquet` and `outputs/demo/demo_store_master.csv` so Streamlit reads directly without browser file-picker latency.
