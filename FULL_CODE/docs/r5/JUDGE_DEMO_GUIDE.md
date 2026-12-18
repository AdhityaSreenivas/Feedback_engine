# Judge demo guide (8 to 10 minutes, click by click)

This script follows the dashboard's built-in **Guided judge demo**. Each step opens the right page and sets the
right week. On screen the demo shows only a slim bar with the step number, the step title and Previous / Next /
Reset / Exit; what to say and what to click are in this guide only, not on the page. Numbers
quoted below come from the committed experiment JSONs under `FULL_CODE/experiments/r5/`. The dashboard reads them
from the same files, so if a file changes, the page shows the new value and this script is the one that is out of
date.

## Before the judge arrives (2 minutes)

1. From the repository root, start the dashboard:

   ```bash
   .venv/bin/streamlit run FULL_CODE/r5_app.py --server.headless true --server.port 8599
   ```

2. Open http://localhost:8599 in a browser window of at least 1280 px width. Close other tabs.
3. Optional: open **Emerging issues** once, so its detector run (about 7 s) is cached before the demo.
4. Optional: open **Custom dataset lab**, click **Demo: synthetic bundle**, then delete that workspace again,
   so the first lab run during the demo is not the very first.
5. Go back to **Home**. Everything runs offline; no network is needed.

## The flow

Click **Start the judge demo** on Home (or in the sidebar). Use **Next** / **Previous** in the demo bar; **Reset**
returns to step 1; **Exit** leaves demo mode and keeps the current page.

| # | Time | Page | Say | Click / show |
|---|---|---|---|---|
| 1 | 0:00 | Home | The problem: about 40,000 records from four channels in four languages. Head office needs an owner for each record, same-day safety escalation, an early warning per store and one page per region. | Point at the hero line, then the **Proof** row. Each card says *Measured*, *Estimated* or *Unknown*. |
| 2 | 0:45 | Operational overview | All records with predicted issue, severity and route. Every number changes together when a filter changes. | Click the **East** region chip, then one **Channel** chip: chip counts update live. Show *Weekly volume* and *Team workload*. Click **Clear all**. |
| 3 | 1:45 | Classify a record | The submitted model, trained only on public labels, classifies a record whose label we do not have. | Click **Classify** on the picked record. Switch to **Type a text**, paste a safety complaint (e.g. "found glass piece in the bread"), and classify it: issue, severity floor, P1 route. |
| 4 | 2:30 | Team action queues | Each actionable record goes to the owner function from the taxonomy, with priority P1/P2/P3 and a suggested next action. | Pick a team, select a row, show the next action. Save a decision: it persists across restarts (SQLite). |
| 5 | 3:15 | Safety review queue | One record is enough for P1. Items stay AI predictions until a person decides; the prediction is never overwritten. | Select a critical row, choose **Confirmed**, **Save**. The *human status* column changes and the history appears. |
| 6 | 4:00 | Emerging issues (week of 2026-05-11) | The public incident EX-1 (store ST-D69EG, East, issue IT17) is flagged in the week of 2026-05-11, one week before the naive detector. | Open the EX-1 flag: observed vs expected, score, evidence records with channels and days, and the plain-language explanation. |
| 7 | 5:00 | Regional brief (East) | The regional head's single page: top five issues ranked by actionable rate per 1,000 footfall times severity, with trend, quotes, flags, P1 items, the escalation rule and a precision statement. | Expand issue #1. Click **Download one-page PDF** and open it: the same numbers as the page. |
| 8 | 5:45 | Incident explorer (stretch goal) | Records that look like the same incident become one card. Nothing is deleted; links are labelled probable or possible. | Open a probable card; record a verdict (same incident / different / unclear) on one link. |
| 9 | 6:30 | Model & evaluation lab | Locked chronological fold, run once: ours 0.942 vs organiser baseline 0.581 on the same rows. The hidden-split score is unknown. | **Evaluation** tab, then **Safety** tab: P1 queue precision 0.964, recall of true high/critical 0.582, recall of true critical 1.0, exact critical recall 0.375. Say the weak spot out loud. |
| 10 | 7:30 | Model credibility | Six aspects of trust, each with its basis (measured, estimated or unknown), rather than one trust score. | Scroll the six cards. *Human verification* updates from the decisions saved in steps 4 and 5. |
| 11 | 8:15 | Custom dataset lab | Any dataset in the RT-05 format can be validated and scored in an isolated workspace. | **Demo: synthetic bundle** → tab **2 · Validate** → **Run validation** (Passed/Warning/Failed, downloadable) → tab **3 · Run** → **Run train & evaluate**. Show the time split (train weeks strictly before test weeks) and the domain-shift caveat. |
| 12 | 9:15 | Requirement coverage | Every RT-05 requirement with its feature, page, code and tests, plus what is limited and what is not claimed. | Show the status counts and the *Not claimed* note. Download the traceability document. |

## If a judge asks

- **"Is 0.80 your accuracy?"** No. 0.800 is what `evaluate.py` gives on the public data. Its classification part
  is in-sample (the model saw those labels), so the dashboard never presents it as accuracy. The out-of-sample
  estimate is the locked fold (0.942 classification score).
- **"How do I know the detector is not peeking?"** Open **As-of replay**, pick a week and run the cut-at-Sunday
  proof: the detector is rerun on data truncated at that Sunday and the flags match the submitted file.
- **"What about my own data?"** Step 11. Predict-only mode refuses to score rows the official model was
  trained on and marks the accuracy as unverifiable unless the upload has labels.
- **"What does the model get wrong?"** Safety tab and `FULL_CODE/experiments/r5/judge_demo/safety.json`: IT08
  recall is about 0.4 to 0.5 on the development folds, and exact critical recall is low. The P1 rule covers
  every true critical on the locked fold through the type floor.
- More answers: [JUDGE_QA.md](JUDGE_QA.md).

## Proving each deliverable

| Deliverable | Where to show it | Evidence a judge can check |
|---|---|---|
| Classification and routing | Classify, Team queues | `submission/R5_predictions.csv`; locked-fold report in Model lab |
| Safety escalation | Safety review queue | P1 rule on Home; Safety tab metrics |
| Emerging-issue flags | Emerging issues, As-of replay | `submission/R5_emerging_flags.csv` (66 flags); `detect.py` reruns them offline |
| Regional one-page brief | Regional brief | PDF download; `FULL_CODE/scripts/r5/make_briefs.py` fails if a brief exceeds one page |
| Incident association (stretch) | Incident explorer | link table; nothing removed from predictions or flags |
| Honest evaluation | Model lab, Model credibility | committed JSONs, each number labelled |
| Requirement coverage | Requirement coverage | `FULL_CODE/docs/r5/REQUIREMENT_TRACEABILITY.md` |
