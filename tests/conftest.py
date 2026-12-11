"""Shared test setup: offline fake model, isolated settings, clean outbox."""
import os

import pytest

os.environ["MODEL"] = "fake"
for var in ("BACKUP_MODEL", "JUDGE_MODEL", "TAVILY_API_KEY"):
    os.environ.pop(var, None)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Each test gets its own SQLite file and an empty outbox."""
    from harness_demo.tools import OUTBOX
    monkeypatch.setenv("DB_PATH", str(tmp_path / "state.sqlite"))
    OUTBOX.clear()
    yield


@pytest.fixture
def mayank():
    from harness_demo.user_context import DEMO_USERS
    return DEMO_USERS["mayank"]


@pytest.fixture
def alex():
    from harness_demo.user_context import DEMO_USERS
    return DEMO_USERS["alex"]


def cfg(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}
