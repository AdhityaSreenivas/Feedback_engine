"""Synthetic incident injection bench (development tool; never used by the detector at run time).

Incidents are injected into copies of the stream in the unlabelled (hidden-period) weeks, so the
classifier is the same full-label model the submission uses. Each incident's texts are light
paraphrases of *training* texts of its type (a word dropped or swapped, a short suffix added), never an
exact copy of a labelled text, so exact-text propagation cannot give them away.

Scenario kinds: single-store burst, gradual ramp, multi-store spread, cross-channel copies, small
(Express) and large (Hyper) stores, and chain-wide decoy waves (a large one-week rise of a type across
every store, like the public data's app-crash week) that should *not* consume the flag budget.

The naive detection week of each incident follows the organiser's rule: the first week from onset on in
which the chain-wide count of the type exceeds mean + 3 x max(sd, sqrt(mean), 1) of the previous up-to-8
weeks. Organic records count by the full-label model's predicted type (the true type is unknown for
unlabelled rows).
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..attribution import locality_of
from ..io import R5Bundle

SUFFIXES = [
    "pls check",
    "again this week",
    "same issue",
    "kindly fix asap",
    "not the first time",
    "still not resolved",
    "very bad",
]
CHANNELS = ["in_app", "online_review", "call_centre_ticket", "staff_shift_note"]


@dataclass(frozen=True)
class Scenario:
    """One synthetic incident to inject: kind, store(s) with lags, issue type, onset week and weekly counts."""

    name: str
    kind: str
    issue_type: str
    stores: tuple[str, ...]
    onset_week: int
    weekly_counts: tuple[tuple[int, ...], ...]  # per store, counts from that store's first week on
    store_lags: tuple[int, ...]  # weeks after onset at which each store starts
    cross_channel: bool = False
    decoy_type: str | None = None
    decoy_week: int | None = None
    decoy_size: int = 0
    seed: int = 0


@dataclass
class Injected:
    """A bundle with a scenario injected, plus the ground truth needed to score the detector on it."""

    bundle: R5Bundle
    truth_types: dict  # injected feedback_id -> issue type
    incident: pd.DataFrame  # one row in the organiser's incident-key format
    decoy_ids: list = field(default_factory=list)
    copy_pairs: list = field(default_factory=list)  # (original id, cross-channel copy id) pairs


def _paraphrase(text: str, rng: np.random.Generator) -> str:
    words = text.split()
    op = rng.integers(3)
    if op == 0 and len(words) > 5:
        del words[rng.integers(len(words))]
    elif op == 1 and len(words) > 3:
        i = int(rng.integers(len(words) - 1))
        words[i], words[i + 1] = words[i + 1], words[i]
    out = " ".join(words)
    return f"{out}, {SUFFIXES[rng.integers(len(SUFFIXES))]}"


def _new_ids(n: int, taken: set, rng: np.random.Generator) -> list[str]:
    """New ids shaped like the existing ones (prefix and length copied from the data, so disguised ids work too)."""
    alphabet = np.array(list(string.ascii_uppercase + string.digits))
    sample = min(taken)
    prefix = sample[: sample.index("-") + 1] if "-" in sample else ""
    length = len(sample) - len(prefix)
    out = []
    while len(out) < n:
        x = prefix + "".join(rng.choice(alphabet, length))
        if x not in taken:
            taken.add(x)
            out.append(x)
    return out


def _week_start(bundle: R5Bundle, week: int) -> pd.Timestamp:
    cal = bundle.calendar
    return pd.Timestamp(cal.loc[cal["week_index"] == week, "week_start"].iloc[0])


def inject(bundle: R5Bundle, sc: Scenario, organic_weekly: dict, holdout_frac: float = 0.0) -> Injected:
    """Return a new bundle with the scenario's records added (original rows untouched).

    ``organic_weekly``: issue type -> Series(week -> count of organic records predicted as that type).
    ``holdout_frac`` > 0 makes the incident *novel*: that share (at least 5) of the labelled records of each
    injected type is set aside, their labels are removed from the returned bundle, and the injected texts
    are paraphrased only from them, so the classifier has never trained on the source texts.
    """
    rng = np.random.default_rng(sc.seed)
    labels = bundle.labels
    joined = bundle.feedback.merge(labels[["feedback_id", "issue_type_id"]], on="feedback_id")
    joined["issue_type_id"] = joined["issue_type_id"].str.strip().str.upper()
    dropped: set = set()
    if holdout_frac > 0:
        pool_rng = np.random.default_rng(sc.seed + 7_919)
        parts = []
        for t in sorted({sc.issue_type, sc.decoy_type} - {None}):
            ids = sorted(joined.loc[joined["issue_type_id"] == t, "feedback_id"])
            k = min(len(ids) - 2, max(5, round(holdout_frac * len(ids))))
            chosen = set(pool_rng.choice(ids, k, replace=False))
            dropped |= chosen
            parts.append(joined[joined["feedback_id"].isin(chosen)])
        texts_by_type = pd.concat(parts).groupby("issue_type_id")["text"].apply(list)
    else:
        texts_by_type = joined.groupby("issue_type_id")["text"].apply(list)
    labelled_texts = set(bundle.feedback.loc[bundle.feedback["feedback_id"].isin(labels["feedback_id"]), "text"])
    names = bundle.stores.set_index("store_id")["store_name"]
    taken = set(bundle.feedback["feedback_id"])

    rows, truth, copy_pairs = [], {}, []
    calendar_end = pd.Timestamp(bundle.calendar["week_start"].max()) + pd.Timedelta(days=7) - pd.Timedelta(seconds=1)

    def add(store: str, week: int, itype: str, n: int, channel_copy: bool) -> list[str]:
        if week not in set(bundle.calendar["week_index"].astype(int)):
            return []  # past the end of the calendar
        pool = texts_by_type[itype]
        monday = _week_start(bundle, week)
        ids = _new_ids(n, taken, rng)
        for fid in ids:
            base = pool[int(rng.integers(len(pool)))]
            text = _paraphrase(base, rng)
            while text in labelled_texts:
                text = _paraphrase(base, rng)
            ch = CHANNELS[int(rng.integers(len(CHANNELS)))]
            with_store = ch == "staff_shift_note" or rng.random() < 0.5
            if not with_store:
                text = f"{text} at {locality_of(names[store]).title()}"
            ts = monday + pd.Timedelta(seconds=int(rng.integers(7 * 24 * 3600)))
            rows.append(
                {
                    "feedback_id": fid,
                    "channel": ch,
                    "created_at": ts,
                    "store_id": store if with_store else "",
                    "rating": pd.NA,
                    "text": text,
                }
            )
            truth[fid] = itype
            if channel_copy:  # the same complaint reported again on another channel
                fid2 = _new_ids(1, taken, rng)[0]
                ch2 = CHANNELS[(CHANNELS.index(ch) + 1 + int(rng.integers(len(CHANNELS) - 1))) % len(CHANNELS)]
                ts2 = min(ts + pd.Timedelta(hours=int(rng.integers(1, 48))), calendar_end)  # never past the calendar
                rows.append(
                    {
                        "feedback_id": fid2,
                        "channel": ch2,
                        "created_at": ts2,
                        "store_id": store,
                        "rating": pd.NA,
                        "text": _paraphrase(text, rng),
                    }
                )
                truth[fid2] = itype
                copy_pairs.append((fid, fid2))
        return ids

    firsts = []
    for store, counts, lag in zip(sc.stores, sc.weekly_counts, sc.store_lags, strict=False):
        firsts.append(sc.onset_week + lag)
        for i, n in enumerate(counts):
            if n:
                add(store, sc.onset_week + lag + i, sc.issue_type, n, sc.cross_channel)

    decoy_ids: list[str] = []
    if sc.decoy_type and sc.decoy_size:
        all_stores = list(bundle.stores["store_id"])
        for _ in range(sc.decoy_size):
            decoy_ids += add(all_stores[int(rng.integers(len(all_stores)))], sc.decoy_week, sc.decoy_type, 1, False)

    extra = pd.DataFrame(rows)
    extra["rating"] = extra["rating"].astype("Int64")
    fb = pd.concat([bundle.feedback, extra], ignore_index=True)
    kept_labels = bundle.labels[~bundle.labels["feedback_id"].isin(dropped)].reset_index(drop=True)
    new_bundle = R5Bundle(fb, kept_labels, bundle.stores, bundle.taxonomy, bundle.calendar, bundle.data_dir)

    # Naive detection week (organiser rule) on chain-wide counts of the incident type.
    weeks = sorted(bundle.calendar["week_index"].astype(int))
    org = organic_weekly.get(sc.issue_type, pd.Series(dtype=float)).reindex(weeks, fill_value=0).astype(float)
    inj = pd.Series(0.0, index=weeks)
    for wk in extra.loc[
        extra["feedback_id"].isin(truth) & extra["feedback_id"].map(truth).eq(sc.issue_type), "created_at"
    ]:
        inj[_week_of(bundle, wk)] += 1
    chain = org + inj
    naive = naive_week(chain, sc.onset_week)
    starts = {w: _week_start(bundle, w).strftime("%Y-%m-%d") for w in weeks}
    incident = pd.DataFrame(
        [
            {
                "incident_id": sc.name,
                "store_ids": ";".join(sc.stores),
                "store_first_week_starts": ";".join(starts[f] for f in firsts),
                "issue_type_id": sc.issue_type,
                "onset_week_start": starts[sc.onset_week],
                "naive_detect_week_start": starts[naive],
                "last_week_start": starts[
                    min(
                        max(weeks),
                        sc.onset_week
                        + max(lag + len(c) for lag, c in zip(sc.store_lags, sc.weekly_counts, strict=False))
                        - 1,
                    )
                ],
            }
        ]
    )
    return Injected(new_bundle, truth, incident, decoy_ids, copy_pairs)


def _week_of(bundle: R5Bundle, ts) -> int:
    cal = bundle.calendar
    monday = pd.Timestamp(ts).normalize() - pd.Timedelta(days=pd.Timestamp(ts).day_of_week)
    return int(cal.loc[cal["week_start"] == monday, "week_index"].iloc[0])


def naive_week(chain: pd.Series, onset: int, history: int = 8) -> int:
    """Organiser's naive rule; capped at the last calendar week if it never fires."""
    weeks = list(chain.index)
    for w in [x for x in weeks if x >= onset]:
        prev = chain[[x for x in weeks if w - history <= x < w]]
        if len(prev) == 0:
            continue
        mean, sd = float(prev.mean()), float(prev.std(ddof=0)) if len(prev) > 1 else 0.0
        if chain[w] > mean + 3 * max(sd, np.sqrt(mean), 1.0):
            return w
    return max(weeks)
