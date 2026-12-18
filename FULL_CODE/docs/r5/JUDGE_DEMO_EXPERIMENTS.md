# Separate experiments for the judge-demo upgrade (proposals only)

Script: `FULL_CODE/scripts/r5/exp_judge_demo.py` (`safety`, `language`, `detector`). Outputs:
`FULL_CODE/experiments/r5/judge_demo/*.json`. **None of these runs changed the submitted model, the P1 rule,
`submission/R5_predictions.csv`, `submission/R5_emerging_flags.csv` or any earlier result.** Nothing below is
adopted; each item ends with a proposal for the owner to decide.

## 1. Safety recall (development folds A and B only; the locked fold is not used)

Out-of-fold predictions of the submitted configuration. "Queue" is the P1 queue size on the fold.

| Fold | Variant | Queue | Precision vs true high/critical | Recall of true high/critical | Recall of true critical | Exact critical recall |
|---|---|---|---|---|---|---|
| dev A | current rule | 62 | 0.871 | 0.563 | 1.000 | 0.600 |
| dev A | (a) any predicted high/critical goes to P1 | 103 | 0.806 | 0.865 | 1.000 | 0.600 |
| dev A | (b) critical threshold 0.2 | 63 | 0.857 | 0.563 | 1.000 | 0.800 |
| dev B | current rule | 51 | 0.941 | 0.500 | 0.833 | 0.500 |
| dev B | (a) any predicted high/critical goes to P1 | 92 | 0.891 | 0.854 | 0.833 | 0.500 |
| dev B | (b) critical threshold 0.2 | 51 | 0.941 | 0.500 | 0.833 | 0.500 |

- **(a) Escalating high severity in lower-floor types** lifts recall of true high/critical from about 0.5 to about
  0.86 on both folds, at a precision cost of 5 to 7 points and a P1 queue about 65 to 80 % larger. It does not
  change the recall of true critical records. This is a product-rule choice, not a model change, and it does not
  touch the submission files (P1 is not a column in them).
- **(b) A lower critical-probability threshold**, chosen on dev A (lowest threshold with critical precision at
  least 0.5 there), raised exact critical recall on dev A (0.6 to 0.8) and did **nothing** on dev B. With 5 to 6
  critical records per fold it is noise-level; not worth adopting.
- **Weak types inside the P1 floor:** IT08 (physical safety hazard) recall 0.50 (dev A, n = 8) and 0.40 (dev B,
  n = 5), confused with IT14, IT15, IT06 and NI02. IT06 (hygiene) recall 0.56 and 0.63. The other high-floor types
  are 0.75 to 1.0.

**Done (owner approved):** (a) is now an optional dashboard setting, off by default: the sidebar toggle
"Wider P1 rule (optional)" or `p1_escalate_all_high` in `configs/r5/product.json`; its tooltip shows the
trade-off above. Do not change the threshold. Collect more IT08 examples before any
retraining.

## 2. Per-language results (heuristic language tag)

The data has no language field. The tag is guessed from transliterated marker words and script, so it is an
estimate. Mix over all 39,769 records: English 26,158; Hinglish 8,496; Tamil (transliterated) 3,029; Marathi
(transliterated) 2,086.

| Scope | Language | n | Issue accuracy | Severity accuracy | Actionable accuracy |
|---|---|---|---|---|---|
| dev folds A+B | English | 619 | 0.918 | 0.908 | 0.966 |
| dev folds A+B | Hinglish | 256 | 0.871 | 0.918 | 0.969 |
| dev folds A+B | Tamil | 81 | 0.926 | 0.864 | 0.951 |
| dev folds A+B | Marathi | 44 | 0.864 | 0.886 | 0.909 |
| locked fold (report only) | English | 306 | 0.948 | 0.964 | 0.984 |
| locked fold (report only) | Hinglish | 97 | 0.969 | 0.959 | 0.959 |
| locked fold (report only) | Tamil | 42 | 0.810 | 0.905 | 0.952 |
| locked fold (report only) | Marathi | 30 | 0.833 | 0.767 | 0.933 |

Marathi and Tamil are consistently a few points lower, on small samples (30 to 81 records), so the gaps are
indicative only.

**Safety word list noise** (all 3,000 labels; the word list is not trained): 193 hits, precision 0.61 against
"true high/critical or high-floor type", recall 0.21. Precision by language: English 0.63, Hinglish 0.73, Marathi
0.67 (6 hits), **Tamil 0.32** (37 hits). The word list is used only as a reviewer hint, never for routing.

**Proposal:** review the Tamil entries of the word list (most of its false hits); add a per-language row to the
Model lab report. No model change.

## 3. Detector diagnostic on a brand-new seed set (4001 to 4036)

The adopted setting (min_score 4.0) was run once on 36 new injected scenarios. Nothing was tuned on it, and the
script refuses to run it a second time.

| Seed set | Mean incident score (naive = 0.333) | Mean lead (weeks) | Detected |
|---|---|---|---|
| 3001-3036 (confirmation, earlier) | 0.505 | +1.03 | 29/36 |
| 2001-2036 (held-out, earlier) | 0.491 | +0.94 | n/a |
| **4001-4036 (this diagnostic)** | **0.412** | **+0.47** | **25/36** |

By kind (new seeds): express 0.58, ramp 0.44, burst 0.42, hyper 0.42, spread 0.31, cross_channel 0.31. With a
decoy wave 0.389, without 0.444. Other flags per week 2.6.

This is still above the naive detector but clearly lower than the earlier sets: the benchmark varies a lot between
seed sets, so any single figure should be read as an estimate with a wide range. Spread and cross-channel
incidents are the weak kinds. The Model credibility page now shows this diagnostic next to the earlier figures.

**Proposal:** no change to the submitted detector or flags. If there is time on site, look at spread and
cross-channel incidents with a new tuning seed set, and confirm on yet another fresh set before adopting anything.
