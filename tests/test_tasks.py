from datetime import UTC, datetime, timedelta

import pytest

from feedback_engine.schedule import build_plan
from feedback_engine.settings import DEFAULTS
from feedback_engine.store import Invalid, tasks


def entry(text, **extra):
    return {"text": text, "location": "Hebbal", "author": extra.pop("author", "A"), **extra}


def add(store, *items):
    return store.run_import(store.start_import("test", len(items)), list(items))


def test_same_problem_becomes_one_task(store):
    done = add(store, entry("Freezer 2 not working since last night", author="A"), entry("freezer 2 still not working", author="B"),
               entry("Freezer 4 not working", author="C"), entry("Freezer 2 not working", author="D", location="Jayanagar"))  # fmt: skip
    assert (done["status"], done["added"], done["tasks"]) == ("done", 4, 3)
    assert sorted(t["reports"] for t in store.list_tasks()["tasks"]) == [1, 1, 2]


def test_importing_twice_adds_nothing_but_real_repeats_count(store):
    rows = [entry("Bad service", author=""), entry("Bad service", author=""), entry("Too noisy", external_id="7")]
    assert add(store, *rows)["added"] == 3
    again = add(store, *rows)
    assert (again["added"], again["duplicates"]) == (0, 3)


def test_urgent_comes_first_and_has_the_shortest_time(store):
    add(store, entry("Please add more seats"), entry("Rude cashier"), entry("Exposed wire at the door"))
    found = store.list_tasks()["tasks"]
    assert [t["priority"] for t in found] == [1, 3, 4]
    due = datetime.fromisoformat(found[0]["due_at"].replace("Z", "+00:00"))
    assert timedelta(hours=3.9) < due - datetime.now(UTC) <= timedelta(hours=4)


def test_many_reports_raise_priority_but_never_to_urgent(store):
    add(store, *(entry("Very long queue at checkout", author=str(i)) for i in range(30)))
    [task] = store.list_tasks()["tasks"]
    assert (task["reports"], task["priority"]) == (30, 2)
    assert "30 reports of the same thing" in task["reasons"]
    assert sum("reports of" in r for r in task["reasons"]) == 1


def test_priority_set_by_a_person_is_kept(store):
    add(store, entry("Very long queue at checkout"))
    task = store.list_tasks()["tasks"][0]
    store.update_task(task["id"], {"priority": 4}, "Asha")
    add(store, *(entry("Very long queue at checkout", author=f"x{i}") for i in range(30)))
    assert store.get_task(task["id"])["priority"] == 4


def test_resolving_needs_a_note_and_repeats_reopen(store):
    add(store, entry("Toilets are dirty"))
    task_id = store.list_tasks()["tasks"][0]["id"]
    with pytest.raises(Invalid):
        store.update_task(task_id, {"status": "resolved"})
    done = store.update_task(task_id, {"status": "resolved", "note": "Cleaned"}, "Asha")
    assert done["resolution"] == "Cleaned" and done["resolved_at"]
    assert done["history"][0]["who"] == "Asha"
    assert store.list_tasks()["total"] == 0
    add(store, entry("Toilets are dirty again", author="B"))
    task = store.get_task(task_id)
    assert (task["status"], task["resolved_at"], task["reports"]) == ("new", None, 2)
    assert task["history"][0]["kind"] == "reopened"


def test_old_resolved_tasks_stay_closed(store):
    add(store, entry("Toilets are dirty"))
    task_id = store.list_tasks()["tasks"][0]["id"]
    store.update_task(task_id, {"status": "resolved", "note": "Cleaned"})
    with store.engine.begin() as db:
        db.execute(tasks.update().values(resolved_at="2020-01-01T00:00:00Z"))
    assert add(store, entry("Toilets are dirty", author="B"))["tasks"] == 1


def test_closed_rows_in_a_file_do_not_open_tasks(store):
    add(store, entry("Wrong item delivered", closed=True))
    assert store.list_tasks()["total"] == 0
    assert store.list_tasks("resolved")["total"] == 1


def test_overdue_and_search(store):
    add(store, entry("Rude cashier"), entry("100% wrong price on oil"))
    with store.engine.begin() as db:
        db.execute(tasks.update().where(tasks.c.category == "staff_service").values(due_at="2026-01-01T00:00:00Z"))
    assert [t["title"] for t in store.list_tasks("overdue")["tasks"]] == ["Rude cashier"]
    assert store.list_tasks(search="100%")["total"] == 1
    assert store.list_tasks(search="%")["total"] == 1
    assert store.summary()["overdue"] == 1


def test_unclear_entries_can_become_tasks_and_reports_can_be_split(store):
    add(store, entry("Team lunch moved to 3 pm"))
    [unclear] = store.list_feedback("unclear")["feedback"]
    made = store.task_from_feedback(unclear["id"], "facilities", 2)
    assert (made["priority"], made["team"]) == (2, "Operations")
    with pytest.raises(Invalid):
        store.task_from_feedback(unclear["id"], None, 2)
    add(store, entry("Very long queue today", author="A"), entry("Very long queue here", author="B"))
    pair = next(t for t in store.list_tasks()["tasks"] if t["reports"] == 2)
    first = store.get_task(pair["id"])["feedback"][0]
    new = store.task_from_feedback(first["id"], first["category"], 3)
    assert new["reports"] == store.get_task(pair["id"])["reports"] == 1


def test_rising_problems(store):
    recent = datetime.now(UTC) - timedelta(days=1)
    add(store, *(entry("Payment failed at the till", author=str(i), reported_at=recent) for i in range(6)))
    [row] = store.summary()["rising"]
    assert (row["category"], row["this_week"], row["usual"]) == ("Payment or billing", 6, 0)


# The plan. 2027-01-01 is a Friday; Sunday the 3rd is a day off.
FRIDAY = datetime(2027, 1, 1, 6, tzinfo=UTC)


def job(number, priority=3, team="Finance", due=5, planned=None):
    due_at = (FRIDAY + timedelta(days=due)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": number, "priority": priority, "team": team, "due_at": due_at, "planned_for": planned}


def plan(jobs, moment=FRIDAY, **changes):
    result = build_plan(jobs, {**DEFAULTS, "daily_capacity": 2, **changes}, moment)
    return {d["date"][-2:]: [t["id"] for t in d["tasks"]] for d in result["days"]}, result["late"]


def test_plan_fills_days_in_order_and_skips_days_off():
    assert plan([job(i) for i in range(1, 6)]) == ({"01": [1, 2], "02": [3, 4], "04": [5]}, 0)


def test_plan_limits_are_per_team():
    jobs = [job(1), job(2), job(3), job(4, team="People")]
    assert plan(jobs, team_capacity={"Finance": 1})[0] == {"01": [1, 4], "02": [2], "04": [3]}


def test_urgent_work_goes_on_today_even_on_a_day_off():
    sunday = FRIDAY + timedelta(days=2)
    assert plan([job(1, 1), job(2, 1), job(3, 1), job(4, 2)], sunday)[0] == {"03": [1, 2, 3], "04": [4]}


def test_days_set_by_hand_are_kept_and_late_work_is_counted():
    jobs = [job(1, due=0, planned="2027-01-05"), job(2, planned="2026-12-20"), job(3), job(4)]
    assert plan(jobs) == ({"01": [2, 3], "02": [4], "05": [1]}, 1)
