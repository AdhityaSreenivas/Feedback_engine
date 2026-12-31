import os

import pytest
from fastapi.testclient import TestClient

from feedback_engine.api import create_app
from feedback_engine.store import Store, connect


@pytest.fixture
def url(tmp_path):
    return os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path}/test.sqlite"


@pytest.fixture
def store(url):
    store = Store(connect(url))
    store.clear()
    store.save_settings({"reopen_days": 14, "daily_capacity": 8, "team_capacity": {}, "timezone": "Asia/Kolkata"})
    yield store
    store.engine.dispose()


@pytest.fixture
def client(url, store):
    with TestClient(create_app(url, password="")) as client:
        yield client
