"""Cross-channel incident association (plan section 6.5): a separate link table, never a filter.

No row is ever dropped. Predictions, detector flags and evidence lists are untouched; this module only adds
links between records and groups them into incident cards for the dashboard. The data has no reporter identity,
so nothing is ever called a confirmed duplicate or a unique reporter: links are *probable* or *possible*.

Causal: for an as-of week, only records created up to that Sunday are read. Records in the as-of week are linked
to each other and to records from the previous ``lookback_days`` days.

States (per pair, and per record as its strongest link):

* ``EXACT_TEXT_REPEAT``: identical normalised text, same attributed store (or both unattributed), within the window.
* ``PROBABLE_CROSS_CHANNEL_COPY``: same store, same predicted issue, different channel, within ``copy_days``,
  text similarity >= ``probable_similarity``.
* ``POSSIBLE_SAME_INCIDENT``: same store, same predicted issue, within ``possible_days``, similarity >=
  ``possible_similarity`` (and not probable).
* ``INDEPENDENT_LOOKING``: a record with a store and an issue but no link.
* ``UNRESOLVED``: no attributable store (and no exact repeat), so it cannot be linked.

Similarity: cosine of character 3-5-gram TF-IDF on the normalised customer text (customer turns of a call
transcript), fitted on the window's records only.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from ..features import customer_turns, normalise_text
from ..weeks import DateLike

EXACT = "EXACT_TEXT_REPEAT"
PROBABLE = "PROBABLE_CROSS_CHANNEL_COPY"
POSSIBLE = "POSSIBLE_SAME_INCIDENT"
INDEPENDENT = "INDEPENDENT_LOOKING"
UNRESOLVED = "UNRESOLVED"
STATE_ORDER = [EXACT, PROBABLE, POSSIBLE, INDEPENDENT, UNRESOLVED]  # strongest first


@dataclass(frozen=True)
class AssociationConfig:
    """Time windows and similarity thresholds of the incident association (set before validation)."""

    lookback_days: int = 7
    copy_days: float = 3.0
    possible_days: float = 7.0
    probable_similarity: float = 0.60
    possible_similarity: float = 0.30

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Association:
    """Result of :func:`associate`: the link table, one state per as-of-week record, and incident cards."""

    links: pd.DataFrame  # feedback_id_a, feedback_id_b, state, similarity, hours_apart
    record_state: pd.DataFrame  # feedback_id, state, card_id (one row per as-of-week record)
    cards: pd.DataFrame  # card_id, label, store, issue_type_id, n_records, channels, feedback_ids, first, last


def associate(records: pd.DataFrame, week_start: DateLike, cfg: AssociationConfig | None = None) -> Association:
    """``records``: rows created up to the as-of Sunday with columns feedback_id, created_at, channel, text,
    attributed_store_id ('' when unresolved) and issue_type_id (predicted). Rows before
    ``week_start - lookback_days`` are ignored."""
    cfg = cfg or AssociationConfig()
    week_start = pd.Timestamp(week_start)
    r = records[records["created_at"] >= week_start - pd.Timedelta(days=cfg.lookback_days)].copy()
    r = r.sort_values(["created_at", "feedback_id"]).reset_index(drop=True)
    r["norm"] = r["text"].map(lambda t: normalise_text(customer_turns(t)))
    in_week = (r["created_at"] >= week_start).to_numpy()

    links = []
    if len(r) > 1:
        sim_text = r["norm"].where(r["norm"].str.len() > 0, " ")
        X = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True).fit_transform(sim_text)
        t = r["created_at"].to_numpy()
        itype = r["issue_type_id"].to_numpy()
        chan = r["channel"].to_numpy()
        norm = r["norm"].to_numpy()
        # Candidate pairs: same store (or both unattributed, exact text only), at least one in the as-of week.
        for key, g in r.groupby("attributed_store_id").groups.items():
            idx = np.array(sorted(g))
            if len(idx) < 2:
                continue
            S = (X[idx] @ X[idx].T).toarray()
            for ii in range(len(idx)):
                for jj in range(ii + 1, len(idx)):
                    a, b = idx[ii], idx[jj]
                    if not (in_week[a] or in_week[b]):
                        continue
                    hours = abs((t[b] - t[a]) / np.timedelta64(1, "h"))
                    if norm[a] == norm[b] and norm[a] and hours <= cfg.lookback_days * 24:
                        state = EXACT
                    elif key == "":
                        continue  # no store: only exact repeats can be linked
                    elif itype[a] != itype[b]:
                        continue
                    elif chan[a] != chan[b] and hours <= cfg.copy_days * 24 and S[ii, jj] >= cfg.probable_similarity:
                        state = PROBABLE
                    elif hours <= cfg.possible_days * 24 and S[ii, jj] >= cfg.possible_similarity:
                        state = POSSIBLE
                    else:
                        continue
                    links.append(
                        (
                            r.at[a, "feedback_id"],
                            r.at[b, "feedback_id"],
                            state,
                            round(float(S[ii, jj]), 4),
                            round(float(hours), 1),
                        )
                    )
    link_df = pd.DataFrame(links, columns=["feedback_id_a", "feedback_id_b", "state", "similarity", "hours_apart"])

    # Per-record state: strongest link, else independent-looking / unresolved.
    rank = {s: i for i, s in enumerate(STATE_ORDER)}
    best: dict[str, str] = {}
    for x in link_df.itertuples():
        for f in (x.feedback_id_a, x.feedback_id_b):
            if f not in best or rank[x.state] < rank[best[f]]:
                best[f] = x.state
    week_rows = r[in_week]
    state = [
        best.get(f, UNRESOLVED if s == "" else INDEPENDENT)
        for f, s in zip(week_rows["feedback_id"], week_rows["attributed_store_id"], strict=False)
    ]

    # Cards: connected components over all links (union-find); a card is "probable" when every link in it is
    # exact or probable, otherwise "possible".
    parent: dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for x in link_df.itertuples():
        ra, rb = find(x.feedback_id_a), find(x.feedback_id_b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    members: dict[str, list] = {}
    for f in parent:
        members.setdefault(find(f), []).append(f)
    by_id = r.set_index("feedback_id")
    cards, card_of = [], {}
    for _root, ids in members.items():
        ids = sorted(ids, key=lambda f: (by_id.at[f, "created_at"], f))
        states = link_df[link_df["feedback_id_a"].isin(ids)]["state"]
        label = "probable" if states.isin([EXACT, PROBABLE]).all() else "possible"
        sub = by_id.loc[ids]
        card_id = f"CARD-{ids[0]}"
        for f in ids:
            card_of[f] = card_id
        cards.append(
            {
                "card_id": card_id,
                "label": label,
                "store": sub["attributed_store_id"].iloc[0],
                "issue_type_id": ";".join(sorted(sub["issue_type_id"].unique())),
                "n_records": len(ids),
                "channels": ";".join(sorted(sub["channel"].unique())),
                "feedback_ids": ";".join(ids),
                "first": sub["created_at"].min(),
                "last": sub["created_at"].max(),
            }
        )
    cards_df = pd.DataFrame(
        cards,
        columns=[
            "card_id",
            "label",
            "store",
            "issue_type_id",
            "n_records",
            "channels",
            "feedback_ids",
            "first",
            "last",
        ],
    )
    if len(cards_df):
        cards_df = cards_df.sort_values(["label", "n_records", "card_id"], ascending=[False, False, True]).reset_index(
            drop=True
        )
    record_state = pd.DataFrame(
        {
            "feedback_id": week_rows["feedback_id"].to_numpy(),
            "association_state": state,
            "card_id": [card_of.get(f, "") for f in week_rows["feedback_id"]],
        }
    )
    return Association(link_df, record_state, cards_df)
