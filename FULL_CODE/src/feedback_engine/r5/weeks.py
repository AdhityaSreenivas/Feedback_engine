"""Week utilities. Weeks run Monday 00:00:00 to Sunday 23:59:59 (naive local time).

Nothing here knows the competition calendar: boundaries come from the ``--as-of`` value or from the
supplied ``week_calendar.csv``, so a copy shifted by whole weeks behaves identically.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

DateLike = str | dt.date | pd.Timestamp
"""Anything ``pd.Timestamp`` accepts as a day: an ISO string, a date or a timestamp."""

ONE_WEEK = pd.Timedelta(days=7)


def week_monday(value: DateLike) -> pd.Timestamp:
    """Monday 00:00 of the week containing ``value`` (a date, datetime or ISO string)."""
    ts = pd.Timestamp(value).normalize()
    return ts - pd.Timedelta(days=ts.day_of_week)


def week_mondays(values: pd.Series) -> pd.Series:
    """Vectorised :func:`week_monday`."""
    ts = pd.to_datetime(values).dt.normalize()
    return ts - pd.to_timedelta(ts.dt.day_of_week, unit="D")


def as_of_window(as_of: DateLike) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return ``(monday, next_monday)`` for the week containing ``as_of``.

    Rows usable for that week satisfy ``created_at < next_monday`` (i.e. up to Sunday 23:59:59).
    """
    monday = week_monday(as_of)
    return monday, monday + ONE_WEEK


def filter_as_of(df: pd.DataFrame, as_of: DateLike, column: str = "created_at") -> pd.DataFrame:
    """Drop every row created after the Sunday of the as-of week."""
    _, cutoff = as_of_window(as_of)
    return df.loc[df[column] < cutoff]


def week_index_from_calendar(dates: pd.Series, calendar: pd.DataFrame) -> pd.Series:
    """Map each date to the calendar's ``week_index`` (nullable Int64; NA outside the calendar)."""
    lookup = pd.Series(calendar["week_index"].to_numpy(), index=pd.to_datetime(calendar["week_start"]).dt.normalize())
    mondays = week_mondays(pd.Series(dates))
    return mondays.map(lookup).astype("Int64")
