# Feedback Engine — Live Judge Demonstration Walkthrough (`5–7 Minutes`)

> **Provenance & Accuracy Disclosure (`SYNTHETIC_DEMO_ONLY`):** Every record, store metric, alert, and PDF shown in this demonstration comes from deterministic **`SYNTHETIC_DEMO_ONLY`** / **`SYNTHETIC_DEV_ONLY`** fixtures (`seed=42`). None of these outputs constitute unseen Round 2 organiser accuracy metrics (`RT-05` real labels remain unmeasured pending organiser release).

---

## 0. Pre-Demo Preparation (`30 Seconds`, Before Stepping Live)

Run once from the repository root (`Feedback_engine/`):

```bash
# 1. Regenerate deterministic 363-record multilingual demo bundle, local Level 1 bundle, & Regional PDFs (~2s)
.venv/bin/python scripts/generate_demo_data.py --output-dir outputs/demo --seed 42 --run-pipeline

# 2. Launch the Voice-of-Store Operations Control Room
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.port 8505
```

Open `http://127.0.0.1:8505` in the browser. Keep the folder `outputs/demo/` ready:
- `outputs/demo/demo_feedback.parquet`
- `outputs/demo/demo_store_master.csv`
- `outputs/demo/demo_level1_model.joblib`
- Fallback PDFs (if UI upload/browser pauses): `outputs/demo/pipeline_outputs/regional_brief_South.pdf` and `regional_brief_West.pdf`

---

## 1. Live Demo Script & Exact Sequence (`5–7 Minutes`)

### Minute 0:00–1:00 — Problem Framing & Provenance Control
1. Point out the startup `SYNTHETIC DEMONSTRATION DATA` amber warning banner (`SYNTHETIC_DEV_ONLY`): the system refuses to blur synthetic/demo runs with unseen Round 2 data (`EVAL_STATUS = "NOT EVALUATED — NO VALID RT-05 LABELS"`).
2. In the left sidebar, switch **Operational Data Mode** to **Uploaded / Local Data Mode** and load the generated `outputs/demo/` files (`demo_feedback.parquet`, `demo_store_master.csv`, `demo_level1_model.joblib`).
   *(Note: Startup `Demo Mode` loads a minimal 239-record/6-store in-memory fallback fixture; loading `outputs/demo/` showcases the full 363-record/8-store seeded burst & CUSUM walkthrough below.)*

### Minute 1:00–2:15 — Page 1 (`Regional Overview`): Reconciled Counts & Emerging Trends
Point to the 6 top KPI cards and note the distinct units (never conflated):
- **Records Processed (`363`)** across **Stores Covered (`8`)** (`8 stores × 10 categories = 80` hypotheses).
- **Policy Reviews (Vol=1): `108`** (individual unverified automated pattern matches across `172` raw lexicon span hits — NOT confirmed incidents).
- **Op Escalations (Groups): `2`** (`DEMO-ST-04 × Cold_Chain_Failure` and `DEMO-ST-06 × Billing_POS_Failure`).
- **Watchlist Groups: `42`** (sub-threshold `(store, issue)` hypotheses retained passively).
- **Suppressed Records: `35`** (caption below notes **`Suppressed (store, issue) groups: 8`** across `General_Praise_Noise`, plus **`Confirmed/Copy duplicates excluded: 2`** and **`Unverified repeat candidates: 1`**).
- Point to the **Week-over-Week Trend Comparison** table at the bottom: emerging zero-baseline issues like `Physical_Safety_Hazard` display **`NEW_THIS_WEEK`** rather than dividing by zero or printing `0%` (shared identically with ReportLab PDFs).

### Minute 2:15–3:30 — Page 2 & Page 4 (`Weekly Action Brief` -> `Safety & Policy Review Centre`)
1. Open **Weekly Action Brief**:
   - Inspect **Statistical Operational Escalations (`2`)**:
     - **`DEMO-ST-04` (West, express `450 sq ft`) — `Cold_Chain_Failure` -> `Supply Chain`**: sudden 4-channel burst (`8` supporting records, `6` in horizon, exposure rate `71.333 / w_s`, `q_BY = 0.00001`, `CUSUM M = 5.96`), combining Hinglish (`"frzr #2 cooling band hai"`), Tamil (`"குளிர்சாதன பெட்டி சூடாக உள்ளது"`), call transcript, and online reviews.
     - **`DEMO-ST-06` (South, standard `3,000 sq ft`) — `Billing_POS_Failure` -> `Digital`**: gradual 7-day multi-day ramp (`[2, 2, 3, 3, 4, 4, 5]`, `CUSUM M = 16.90`, `q_BY = 0.00022`) caught early without a single-day spike.
   - Switch to **Immediate Policy Review (`108`)** -> open **Safety & Policy Review Centre** (Page 4):
     - Point to `DEMO-REC-0352` (`DEMO-ST-02`): *"Exposed live wire near chiller motor causing electric shock spark hazard"*. Show **`Classifier Pred (preserved): Cold_Chain_Failure`**, while configurable `policy_domain_routing` overrides ownership from `Supply Chain` to **`Physical_Safety_Hazard -> Store Ops` (`UNVERIFIED`, `"Immediate human safety triage required"`)** at **`vol = 1`**.
     - Point out **`DEMO-REC-0353`** (`DEMO-ST-03`, `allergens -> Merchandising`, `is_quoted_or_denial` quoted-denial handling) and **`DEMO-REC-0354`** (`DEMO-ST-07`, `staff_misconduct -> HR`).

### Minute 3:30–4:45 — Page 5 (`Issue Investigation & Evidence Drill-Down`): Dedup Provenance & Statistical Attribution
1. Filter by Store `DEMO-ST-05` -> inspect **`DEMO-REC-0357`**, **`DEMO-REC-0358` (`CONFIRMED_DUPLICATE`, `Volume Eligible = False`)**, and **`DEMO-REC-0359` (`CROSS_CHANNEL_COPY` linking `canonical_record_id = DEMO-REC-0357`, `Volume Eligible = False`)**. Raw text is preserved verbatim; only double counting is blocked.
2. Contrast with **`DEMO-REC-0360 / DEMO-REC-0361`** (`DEMO-ST-01`, **`INDEPENDENT_IDENTICAL`**, distinct `reporter_id`, `Volume Eligible = True`, `Confirmed Indep. = True`) vs **`DEMO-REC-0362 / DEMO-REC-0363`** (`DEMO-ST-02`, **`DUPLICATE_CANDIDATE`** missing reporter/message IDs: `Volume Eligible = True` conservatively, **`Confirmed Indep. = False`** with warning banner).
3. Point to the **`Store–Issue q_BY`** column & Linked Hypothesis Expander: prove `q_BY` belongs to the `(Store × Issue)` group hypothesis across the horizon, never to an individual message.

### Minute 4:45–5:45 — Page 6 & Page 7 (`Store & Issue Trends` + `Regional PDF Export`)
1. Open **Store & Issue Trends**: show top chart where **`DEMO-ST-04` (`450 sq ft` express)** leads on exposure-normalized actionable rate instead of flagship **`DEMO-ST-01` (`10,000 sq ft`)**.
2. Open **Regional PDF Export**: select **`West`**, download PDF, and confirm numbers reconcile 1:1 with the dashboard (`53 HIGH_SAFETY_REVIEW`, `1 OPERATIONAL_ESCALATION`, `20 WATCHLIST`, `4 SUPPRESSED`, `NEW_THIS_WEEK` on `Physical_Safety_Hazard`, `↑ >999%` on `Cold_Chain_Failure`).

---

## 2. Reconciled KPI Summary Sheet (`outputs/demo/`, `seed=42`)

| Metric / Unit | Exact Count | Conservation Check |
|---|---:|---|
| Raw Records Ingested | `363` | `= 359 UNIQUE + 1 INDEP_IDENTICAL + 1 DUP_CANDIDATE + 1 CONFIRMED_DUP + 1 CROSS_COPY` |
| Counting-Eligible Records | `361` | `= 363 - 2` excluded duplicates/copies |
| Raw Policy Lexicon Span Hits | `172` | Sum of `matched_spans` across `108` policy-flagged records |
| Safety-Flagged Records (`vol=1` Alerts) | `108` | `= 1 physical_safety + 14 allergens + 60 hygiene + 33 staff_misconduct` (`55 South + 53 West`) |
| Clean Negations Suppressed by Guardrail | `1` | `DEMO-REC-0355` (`policy_flag=False`, `negation_suppressed=True`) |
| Statistical Hypothesis Family (`S × K`) | `80` | `8 stores × 10 categories` (`40 South + 40 West`), independent of horizon observations |
| Escalation Table Total | `160` | `= 108 HIGH_SAFETY_REVIEW + 2 OPERATIONAL_ESCALATION + 42 WATCHLIST + 8 SUPPRESSED` |
| Weekly Action Brief Rows | `152` | `= 160 - 8 SUPPRESSED` groups |
| Team Work Queue Rows | `160` | `= 110 action_required + 42 monitoring + 8 suppressed_archive` |
| Suppressed Groups vs Records | `8` vs `35` | `8` `SUPPRESSED` `(store, issue)` groups vs `35` individual records mapped to `SUPPRESSED` |

---

## 3. Live Failure Fallback Plan

1. **Streamlit Port / Browser Delay:** Present pre-generated PDFs (`outputs/demo/pipeline_outputs/regional_brief_South.pdf`, `regional_brief_West.pdf`) and `outputs/demo/pipeline_outputs/level1_summary.json` directly.
2. **File Upload Dialog Stall:** Run `make demo` in terminal and point **Uploaded / Local Data Mode** using its directory file paths or CLI scripts directly (`scripts/run_incident_challenge.py`, `scripts/run_policy_challenge.py`).
