"""Every test runs offline: fake model, only our local MCP server."""
import pytest

from harness_demo.mcp_tools import load_mcp


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setenv("MODEL", "fake")
    monkeypatch.setenv("MCP_SERVERS", "directory")
    load_mcp.cache_clear()
    yield
    load_mcp.cache_clear()
