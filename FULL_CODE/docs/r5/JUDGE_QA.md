# RT-05 judge questions and answers

Short, factual answers. The evidence for every number is listed in the root README's results table.

**How good is the classifier, really?**
On a locked chronological fold that we scored once, the classification composite was 0.942 (issue macro-F1
0.925, severity weighted F1 0.943, actionable F1 0.976). The development folds gave 0.907 and 0.918. Scored
on its own training labels it gets 1.0, which is memorisation, not an estimate.

**What is your precision statement?**
On the locked fold, 97.45% (267 of the 274) records we marked actionable were truly actionable, and 98.57% (69 of the 70)
also marked high or critical.

**Your public-data primary score is 0.800. Is that what you expect on the hidden weeks?**
No. Its classification part is in-sample (1.0). The lead part (0.5) comes from the one public incident, EX-1,
caught one week before the naive rule. Our honest detector estimate is 0.491 on 36 fresh synthetic incidents
we never tuned on; the naive rule scores 0.333 there.

**Is the detector causal?**
Yes. For an as-of week it drops every row created after that Sunday 23:59:59, trains its classifier only
on labels of rows that remain, and scores the week. Tests check that adding future rows changes nothing,
and the dashboard's As-of Replay reproduces the submitted flags exactly.

**Why at most 3 flags a week?**
The evaluator divides lead credit by flags beyond 3 a week (flood factor). Three is also a queue a regional
team can act on. Three is a ceiling, not a quota: a flag also needs a score of at least 4.0, so quiet weeks
get fewer flags. That threshold was tested on tuning seeds and then once on a fresh seed set. It lost no
lead and removed 9 of the 75 public-data flags.

**How do you avoid flagging chain-wide waves as store problems?**
Each store's count is compared with its own footfall-adjusted history, and the score is softly reduced when
the same issue rises across the chain (computed without the store itself). On the bench, waves still take
about half a flag in their week.

**Why did you lower the evidence confidence threshold from 0.7 to 0.5?**
The diagnostic showed EX-1 ranked first in the week before the naive rule but was blocked because only one
of its records reached 0.7. Our first bench reused texts the model had trained on, which made 0.7 look free.
On a new bench built from records whose labels were withheld, 0.5 scored 0.491 on fresh held-out seeds
against 0.417 for 0.7, with fewer flags spent on decoy waves. At 0.5, the predicted type is right 98% of the
time (out-of-fold). We report the earlier held-out set as spent.

**Will your flags pass the hidden evidence check?**
The check uses true labels, which we cannot see. We estimate about 99.9% of the flags pass, in two ways that
agree. The first used shuffled 5-fold folds, so it is not a test over time. The second is out-of-time: it
trains on earlier weeks and measures the next two weeks, on all three chronological folds. Even so, the
hidden weeks lie up to 13 weeks after the last label, further ahead than those folds test, so the estimate
may be optimistic. Locally all 36 scored-week flags are valid, but that is optimistic too, because our
predictions equal the true labels on labelled rows.

**Did you write any rule for EX-1, its store or its weeks?**
No. Runtime code holds no ids, dates or week numbers; a test scans for them, and the detector gives the
same flags on a copy of the data with every id and store name disguised.

**How do you handle safety?**
Any record predicted in a type whose taxonomy floor is high (with severity at least high), or predicted
critical, goes to the P1 safety queue on its own, as Unverified until a person confirms it. A deterministic
safety word list adds possible items but never changes a prediction. We tested a detector boost for safety
types; it scored lower (0.403), so we did not adopt it.

**Critical recall looks weak.**
It is: on the locked fold 3 of 8 true criticals (37.5%) are labelled critical. That is why safety review is driven by the
taxonomy's high-floor types, not by the critical label alone.

**Do you remove duplicates?**
No row is ever removed. Records that look like the same incident are linked into cards marked probable or
possible. In a blinded check of sampled pairs, 23 of 28 probable links looked like the same incident, and 6
of 30 possible links. The judge was the AI assistant that built the system, blinded to the link state, not a
person; a human review is still to do.

**What models do you download?**
None. Everything is trained at run time from the organiser files with scikit-learn. The detector needs
pandas, numpy, scipy and scikit-learn and no network.

**How long does the detector take?**
About 11 seconds a week, 15 at most, against a 10-minute limit.

**How do the PDF and the dashboard stay consistent?**
Both are rendered from one weekly view-model, and a test checks every number in each PDF's table against it.

**What is not done?**
Review statuses are kept only for the browser session. Large stores are the detector's weakest case. The
safety word list is noisy on Tamil and Hindi text. The briefs use the submitted predictions, which are
in-sample on the public weeks.
