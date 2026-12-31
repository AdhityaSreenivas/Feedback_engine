"""Daily plan: gives every open task a day, most urgent first, within what each team can finish."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo


def build_plan(tasks: list[dict[str, Any]], settings: dict[str, Any], moment: datetime) -> dict[str, Any]:
    """`tasks` must be sorted with the most urgent first.

    Urgent tasks go on today even on a day off or when the team is full. Tasks a person placed on a day keep it (a
    past day becomes today). The rest fill the next working day with room. `late` marks a task planned after it is due.
    """
    zone = ZoneInfo(settings["timezone"])
    today = moment.astimezone(zone).date()
    used: dict[tuple[str, date], int] = {}
    placed: dict[int, date] = {}

    def put(task: dict[str, Any], day: date) -> None:
        placed[task["id"]] = day
        used[task["team"], day] = used.get((task["team"], day), 0) + 1

    for task in tasks:
        if task["planned_for"]:
            put(task, max(today, date.fromisoformat(task["planned_for"])))
        elif task["priority"] == 1:
            put(task, today)

    start: dict[str, date] = {}
    for task in tasks:
        if task["id"] in placed:
            continue
        team = task["team"]
        room = settings["team_capacity"].get(team, settings["daily_capacity"])
        day = start.get(team, today)
        while day.weekday() not in settings["working_days"] or used.get((team, day), 0) >= room:
            day += timedelta(days=1)
        start[team] = day  # earlier days are full, so later tasks need not look at them again
        put(task, day)

    days: dict[date, list[dict[str, Any]]] = {}
    for task in tasks:
        day = placed[task["id"]]
        due = datetime.fromisoformat(task["due_at"].replace("Z", "+00:00")).astimezone(zone).date()
        days.setdefault(day, []).append(
            {**task, "day": day.isoformat(), "late": day > due, "fixed": bool(task["planned_for"])}
        )
    return {
        "today": today.isoformat(),
        "days": [{"date": d.isoformat(), "tasks": days[d]} for d in sorted(days)],
        "late": sum(1 for items in days.values() for t in items if t["late"]),
    }
