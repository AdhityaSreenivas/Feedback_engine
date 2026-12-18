# RT-05 demo script (about 7 minutes)

A walk-through for the live demo. Every number quoted here is in the root README's results table, with how
it was obtained. Say "estimate" only for out-of-fold or held-out numbers; say "in-sample" for anything
measured on the labels we trained on.

## Before the demo (5 minutes)

1. Put the six organiser CSVs in `data/` at the repository root.
2. From the repository root, start the dashboard and leave it running:

   ```bash
   .venv/bin/streamlit run FULL_CODE/r5_app.py --server.headless true --server.port 8599
   ```

3. Open http://localhost:8599 and pick the week **2026-05-11** in the sidebar (EX-1's flag week). Open each
   page once so it is cached.
4. Keep a terminal open at the repository root for the detector command.

## 1. The problem (45 seconds)

- 40,000 feedback records, 60 stores, 5 regions, 26 weeks, four channels, mixed English, Hinglish and
  transliterated Indian languages. Most of it is routine; a few records are the start of a real problem.
- Store teams need: the right owner, the right severity, a one-page weekly brief, and an early warning
  when one store starts going wrong, with evidence and without false alarms.

## 2. Regional Brief (1 minute) - page "Regional Brief"

- Pick a region. Top 5 issues ranked by actionable records per 1,000 footfall, weighted by severity
  (low 1, medium 2, high 4, critical 8), with the trend against last week.
- Two quotes per issue, with personal details masked, and the feedback id, channel and date.
- Click the PDF download: the same numbers, on exactly one page. Both come from one weekly view-model, and
  a test checks they agree.
- Point at the footnote: the precision statement (97.45%, 267 of 274 records marked actionable were truly
  actionable on the locked fold, which we scored once).

## 3. Early warning (1.5 minutes) - page "Emerging Issues"

- Week of 2026-05-11: the flag on EX-1's store and issue type, raised one week before the naive spike
  rule would have fired (lead +1 week).
- Expand the flag: the expected count from the store's own history and footfall, the observed count, the
  ramp, the chain-wide context, and the evidence records (at least 2, same store, same week, predicted at
  confidence 0.5 or more).
- At most 3 flags a week, and only flags scoring at least 4.0, so the queue never floods and quiet weeks
  get fewer flags.
- Honest line: on fresh synthetic incidents we never tuned on, the detector scores 0.491 against 0.333 for
  the naive rule. Large stores are still the hardest case.

## 4. Safety Review Queue (1 minute)

- One record is enough: any record predicted in a high-floor safety type, or predicted critical, enters
  the queue as Unverified until a person confirms it.
- The "same day" review target is our recommendation, not an organiser requirement.
- The safety word list runs as a second opinion. It lists possible extra items and never changes a
  prediction.

## 5. Incident Explorer (45 seconds)

- The same complaint posted in the app and as an online review shows up as one card listing both
  feedback ids. Cards say "probable" or "possible", never "confirmed": the data has no reporter identity.
- Nothing is removed: predictions, flags and evidence keep every record.

## 6. Team Action Queues and Store Network (30 seconds)

- Each owner function sees its own queue, ordered P1, P2, P3. Statuses are kept for the session only (a
  known limit).
- Store Network: the store-by-week view behind the flags.

## 7. As-of Replay (1 minute) - the trust moment

- Pick a week and rerun the detector live. It reads only data up to that week's Sunday and retrains its
  classifier from the labels it is allowed to see.
- The page reports "Identical to the submitted flags".
- Optional, in the terminal, the organisers' own command shape:

  ```bash
  .venv/bin/python FULL_CODE/detect.py --feedback data/feedback.csv --as-of 2026-07-13 --out week.csv
  ```

  About 11 seconds; no network; no downloaded model.

## 8. Close (30 seconds)

- What we would not claim: the public-data primary score of 0.800 includes in-sample classification, so
  it is not an estimate. Our estimates are the locked classifier fold (0.942 composite) and the fresh
  held-out detector bench (0.491).
- What is next: shared review statuses, better large-store detection, and a reviewed safety word list for
  Tamil and Hindi.
