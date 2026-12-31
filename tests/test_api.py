import csv
import io
import time

import pytest
from fastapi.testclient import TestClient

from feedback_engine.api import create_app


def finish(client, ids):
    for _ in range(100):
        jobs = [client.get(f"/api/imports/{i}").json() for i in ids]
        if all(j["status"] != "running" for j in jobs):
            return jobs
        time.sleep(0.05)
    raise AssertionError("import did not finish")


def test_upload_check_columns_and_import(client):
    files = [("files", ("r.csv", b"Stars,Comment\n1,Freezer not working\n5,Loved it\n,\n")), ("files", ("bad.exe", b"x"))]
    seen = client.post("/api/import/preview", files=files).json()
    assert len(seen["problems"]) == 1
    [table] = seen["tables"]
    assert table["mapping"] == {"rating": "Stars", "text": "Comment"}
    body = {"tables": [{"table": table["table"], "mapping": table["mapping"], "location": "Hebbal", "channel": "Web"}]}
    [job] = finish(client, client.post("/api/import", json=body).json()["imports"])
    assert (job["status"], job["added"], job["tasks"]) == ("done", 2, 1)
    [task] = client.get("/api/tasks").json()["tasks"]
    assert task["location"] == "Hebbal"
    assert client.post("/api/import", json=body).status_code == 400  # already used


def test_pasted_text_and_wrong_columns(client):
    table = client.post("/api/import/text", json={"text": "Rude cashier\nParking full"}).json()["tables"][0]
    assert table["rows"] == 2
    for mapping in ({}, {"text": "nope"}):
        assert (
            client.post("/api/import", json={"tables": [{"table": table["table"], "mapping": mapping}]}).status_code == 400
        )


def test_direct_entries_and_task_changes(client):
    reply = client.post(
        "/api/feedback", json=[{"text": "=1+1 wrong price", "date": "2027-01-01"}, {"text": "Rude cashier", "id": "9"}]
    )
    assert (reply.status_code, reply.json()["tasks"]) == (201, 2)
    assert client.post("/api/feedback", json={"text": "x", "date": "someday"}).status_code == 400
    task = client.get("/api/tasks", params={"search": "rude"}).json()["tasks"][0]
    url = f"/api/tasks/{task['id']}"
    changed = client.patch(
        url,
        json={"assignee": "Asha", "planned_for": "2030-01-02", "due_at": "2030-01-01T10:00:00+05:30"},
        headers={"X-Name": "Ravi%20K"},
    )
    assert (changed.json()["assignee"], changed.json()["due_at"]) == ("Asha", "2030-01-01T04:30:00Z")
    assert changed.json()["history"][0]["who"] == "Ravi K"
    for bad in (
        {"status": "resolved"},
        {"status": "x"},
        {"priority": 9},
        {"team": "x"},
        {"planned_for": "x"},
        {"due_at": "x"},
    ):
        assert client.patch(url, json=bad).status_code == 400, bad
    assert client.get("/api/plan").json()["late"] == 1
    assert client.get("/api/tasks/999999").status_code == 404
    rows = list(csv.reader(io.StringIO(client.get("/api/tasks.csv").text.lstrip("\ufeff"))))
    assert len(rows) == 3
    assert not any(cell.startswith("=") for row in rows for cell in row)


@pytest.mark.parametrize(
    "bad",
    [{"daily_capacity": 0}, {"working_days": []}, {"timezone": "Mars"}, {"due_hours": {"1": 9, "2": 1, "3": 1, "4": 1}}],
)
def test_settings_are_checked(client, bad):
    assert client.put("/api/settings", json=bad).status_code == 400
    assert client.get("/api/settings").json()["daily_capacity"] == 8


def test_password_protects_everything(url, store):
    with TestClient(create_app(url, password="lemon"), base_url="https://testserver") as client:
        assert client.get("/", follow_redirects=False).headers["location"] == "/login"
        assert (
            client.get("/api/tasks").status_code
            == client.get("/docs").status_code
            == client.get("/openapi.json").status_code
            == 401
        )
        assert client.get("/api/tasks", headers={"Authorization": "Bearer lemon"}).status_code == 200
        assert client.post("/api/login", json={"password": "no"}).status_code == 401
        assert "Secure" in client.post("/api/login", json={"password": "lemon"}).headers["set-cookie"]
        assert client.get("/api/tasks").status_code == 200
        assert client.post("/api/logout", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        for _ in range(9):
            client.post("/api/login", json={"password": "no"})
        assert client.post("/api/login", json={"password": "lemon"}).status_code == 429


def test_hosted_app_refuses_to_start_without_a_password(monkeypatch, url):
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        create_app(url, password="")


def test_deleting_everything_needs_the_word(client):
    client.post("/api/feedback", json={"text": "Rude cashier"})
    assert client.delete("/api/data").status_code == 400
    assert client.delete("/api/data", params={"confirm": "DELETE"}).status_code == 200
    assert client.get("/api/summary").json()["feedback"] == 0
