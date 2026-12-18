"""Browser smoke tests: start the real dashboard on a free port and drive it with Playwright (Chromium).

They skip cleanly when Playwright, its Chromium build or the organiser data is missing, so a fresh clone
without the e2e extra still passes. Install with ``pip install -e ".[e2e]"`` then ``playwright install chromium``.
Run only these with ``pytest -m e2e``; leave them out with ``-m "not e2e"``.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from ..conftest import FULL_CODE_ROOT, R5_FILES, _data_dir

pytestmark = pytest.mark.e2e


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_healthy(url: str, proc: subprocess.Popen, timeout: float = 120.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"dashboard exited early with code {proc.returncode}")
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(0.5)
    raise TimeoutError("dashboard did not become healthy in time")


def start_app(env_extra: dict[str, str] | None = None) -> tuple[str, subprocess.Popen, Path]:
    """Start ``r5_app.py`` headless on a free port; return its URL, the process and its log file."""
    port = _free_port()
    log = Path(os.environ.get("TMPDIR", "/tmp")) / f"r5_e2e_{port}.log"
    env = {**os.environ, "R5_DATA_DIR": str(_data_dir()), **(env_extra or {})}
    cmd = [
        sys.executable, "-m", "streamlit", "run", str(FULL_CODE_ROOT / "r5_app.py"),
        "--server.headless", "true", "--server.port", str(port), "--browser.gatherUsageStats", "false",
    ]  # fmt: skip
    proc = subprocess.Popen(cmd, cwd=FULL_CODE_ROOT.parent, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_healthy(url, proc)
    except Exception:
        proc.terminate()
        raise
    return url, proc, log


@pytest.fixture(scope="session")
def _playwright_ready():
    pw = pytest.importorskip("playwright.sync_api", reason="Playwright not installed (pip install -e '.[e2e]')")
    if not all((_data_dir() / f).is_file() for f in R5_FILES):
        pytest.skip(f"organiser data not found in {_data_dir()} (set R5_DATA_DIR)")
    return pw


@pytest.fixture(scope="session")
def app_url(_playwright_ready) -> Iterator[str]:
    """The dashboard as it runs today: personas explicitly off."""
    url, proc, _ = start_app({"ENABLE_PERSONAS": "0", "ENABLE_DEMO_LOGIN": "0"})
    yield url
    proc.terminate()
    proc.wait(timeout=20)


@pytest.fixture(scope="session")
def browser(_playwright_ready):
    with _playwright_ready.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # Chromium build missing
            pytest.skip(f"Chromium for Playwright not installed (playwright install chromium): {e}")
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    pg = ctx.new_page()
    pg.set_default_timeout(60_000)
    yield pg
    ctx.close()


@pytest.fixture(scope="session")
def persona_app(_playwright_ready, tmp_path_factory) -> Iterator[tuple[str, str]]:
    """The dashboard with ``ENABLE_PERSONAS`` and one-click demo sign-in on, in a throw-away workspace.

    Yields the URL and the demo password (random for this run, never written to disk).
    """
    import secrets

    password = secrets.token_urlsafe(18)
    env = {
        "ENABLE_PERSONAS": "1",
        "ENABLE_DEMO_LOGIN": "1",
        "R5_DEMO_PASSWORD": password,
        "R5_WORKSPACE_DIR": str(tmp_path_factory.mktemp("persona_ws")),
    }
    url, proc, _ = start_app(env)
    yield url, password
    proc.terminate()
    proc.wait(timeout=20)
