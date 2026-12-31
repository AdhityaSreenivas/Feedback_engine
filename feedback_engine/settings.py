"""Settings people can change in the app, with their defaults and checks."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

DEFAULTS: dict[str, Any] = {
    "due_hours": {"1": 4, "2": 24, "3": 72, "4": 168},  # time allowed per priority, from when it reaches the app
    "daily_capacity": 8,  # tasks one team can finish in a day
    "team_capacity": {},  # teams that differ from the number above
    "working_days": [0, 1, 2, 3, 4, 5],  # Monday is 0
    "timezone": "Asia/Kolkata",
    "reopen_days": 14,  # a repeat report within this time reopens a resolved task
}


def clean_settings(values: dict[str, Any]) -> dict[str, Any]:
    def number(value: Any, low: int, high: int, what: str) -> int:
        try:
            result = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{what} must be a whole number.") from exc
        if not low <= result <= high:
            raise ValueError(f"{what} must be between {low} and {high}.")
        return result

    due = {k: number(values["due_hours"].get(k), 1, 8760, "Hours allowed") for k in ("1", "2", "3", "4")}
    if not due["1"] <= due["2"] <= due["3"] <= due["4"]:
        raise ValueError("A higher priority can't have more time than a lower one.")
    days = sorted({number(d, 0, 6, "Working day") for d in values["working_days"]})
    if not days:
        raise ValueError("Choose at least one working day.")
    try:
        ZoneInfo(str(values["timezone"]))
    except Exception as exc:
        raise ValueError("Unknown time zone. Use a name such as Asia/Kolkata.") from exc
    team_capacity = values["team_capacity"].items()
    return {
        "due_hours": due,
        "daily_capacity": number(values["daily_capacity"], 1, 1000, "Tasks per day"),
        "team_capacity": {str(k): number(v, 1, 1000, "Tasks per day") for k, v in team_capacity if v},
        "working_days": days,
        "timezone": str(values["timezone"]),
        "reopen_days": number(values["reopen_days"], 0, 365, "Reopen days"),
    }
