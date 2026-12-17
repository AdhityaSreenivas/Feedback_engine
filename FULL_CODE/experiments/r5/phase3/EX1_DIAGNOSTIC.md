# EX-1 diagnostic: why the public example was not flagged before its naive week

EX-1 is a sanity check only. Nothing in the detector refers to its type, its store or its weeks, and none
of the changes below were chosen on it.

Data: `ex1_diagnostic.json`, written by `scripts/r5/phase3_ex1_diagnostic.py`. The script replays the
detector's own steps for each week from onset (week 5) to the naive week (week 8). It reads the incident
file only to know which store and type to look at.

## What happened (settings as submitted in Phase 3: evidence confidence ≥ 0.7)

| Week | IT17 labels available to the walk-forward model | Records at the store predicted IT17 | Of those, confidence ≥ 0.7 | Candidate score (rank among all) | What stopped it |
|---|---|---|---|---|---|
| 5 (onset) | 13 | 1 (0.26) | 0 | 0.96 (293) | Minimum evidence |
| 6 | 20 | 3 (0.48, 0.63, 1.00) | 1 | 3.52 (10) | Minimum evidence (and rank 10) |
| 7 | 28 | 5 (0.28, 0.38, 0.58, 0.65, 1.00) | 1 | 5.97 (**1**) | **Minimum evidence only** |
| 8 (naive) | 34 | 25 | 10 | 28.4 (1) | Flagged (lead 0) |

The chain-wide context was not the cause. It lowered the score by at most 12%, and by nothing in week 7.
Repeat suppression was not involved either. In week 7 the candidate had the highest score in the chain,
and the only thing that stopped it was the evidence gate.

## The general failure mode

The 0.7 threshold was the only setting that beat the defaults on the Phase 3 injection bench. That bench
built incidents from paraphrases of **texts the classifier had trained on**, so it was overconfident on
them:
- 66% of injected records came out correct with confidence ≥ 0.7, which made a high gate look free.
- Records describing a **new** incident are mostly not near-copies of training texts. On EX-1, most real
  records scored 0.3–0.7.
- The same check on the bench with novel texts (below) gives 16% at ≥ 0.7 and 54% at ≥ 0.5.

So the bench, not EX-1, was the problem: it understated how uncertain the classifier is about new
complaints.

Fix to the bench (general, not tied to EX-1):
- For each injected type, 30% of its labelled records (at least 5) are set aside.
- Their labels are withheld from the classifier, and the injected texts are paraphrased only from them.
- This is the "novel text" bench.

The previous held-out seeds (1001–1036) are spent. A fresh held-out set (2001–2036) is used for the
decision below.

## Candidates

Declared before any v2 run:
1. Current settings.
2. Evidence confidence ≥ 0.5. The out-of-fold precision of the predicted type is 0.98 for confidences
   0.5–0.7, so a 0.5 gate still means cited records are very likely of that type.
3. A 25% score boost for issue types whose taxonomy severity floor is high or critical (from
   `issue_taxonomy.csv`).
4. Both 2 and 3.

The rule: pick on the tuning seeds, then adopt only if the pick beats current settings on the fresh
held-out seeds without a lower decoy-scenario score or more decoy flags. The flag budget stays at 3 a
week by construction.

## Results (`tuning_v2.json`, `heldout_v2.json`)

Mean incident score is (lead weeks + 2) / 6 per incident, so matching the naive rule scores 0.333.

| Candidate | Tuning seeds (36) | Fresh held-out seeds (36, run once) | Held-out with a decoy | Decoy flags in decoy week | Held-out flagged by naive + 1 |
|---|---|---|---|---|---|
| Current (≥ 0.7) | 0.366 | 0.417 | 0.417 | 0.56 | 28 |
| **Evidence ≥ 0.5** | **0.444** | **0.491** | **0.542** | **0.50** | **31** |
| Safety boost 0.25 | 0.366 | 0.403 | 0.427 | 0.56 | 27 |
| Both | 0.440 | 0.477 | 0.542 | 0.56 | 31 |

**Adopted: evidence ≥ 0.5.**
- It was selected on the tuning seeds.
- On the fresh held-out seeds it beats the current settings by 0.074, about +0.44 weeks of lead per
  incident.
- It does better on decoy scenarios and spends fewer flags on decoys.
- The budget is unchanged: at most 3 flags a week.
- One kind got worse: large-store incidents fell from 0.611 to 0.500. Other kinds rose or stayed level.

**Not adopted: the safety-priority boost.** It did not help on the tuning seeds and was slightly worse on
the held-out seeds, alone and combined. High-floor safety types are still covered by the P1 safety
review queue in the product, which escalates them from a single record; the detector's job is the lead
time on store incidents.

**Spent seeds.** The Phase 3 held-out seeds (1001–1036, familiar-text bench, 0.472) are spent and are
reported as such. They are not comparable with the novel-text bench, which is harder: the same current
settings score 0.417 on it.

## EX-1 before and after (untouched `evaluate.py`; sanity check, not tuned on)

| | First matching flag | Lead weeks | Incident score | Flags in scored weeks | Valid / rejected | Flood factor |
|---|---|---|---|---|---|---|
| Phase 3 (≥ 0.7) | naive week | 0 | 0.333 | 36 | 36 / 0 | 1.0 |
| Phase 3.1 (≥ 0.5) | one week before naive | **+1** | **0.500** | 36 | 36 / 0 | 1.0 |

The best possible on EX-1 was +2. In the onset week the store had only one attributable record, so no
2-record flag was possible; the earliest flag needed the week after onset. The out-of-fold estimate that
flags pass the hidden evidence check is unchanged: an expected 99.9% (`evidence_oof.json`).

