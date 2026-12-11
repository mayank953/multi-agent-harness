"""MCP: discovered tools, graceful failure, used by the agent (offline)."""
from harness_demo.agent import build_agent
from harness_demo.mcp_tools import load_mcp, mcp_status, mcp_tools, server_config
from harness_demo.run import final_answer
from harness_demo.user_context import DEMO_USERS


def test_directory_tools_are_discovered():
    assert {t.name for t in mcp_tools()} >= {"find_colleague", "team_members"}


def test_a_bad_server_is_reported_not_fatal(monkeypatch):
    monkeypatch.setenv("MCP_SERVERS", "directory,nonsense")
    load_mcp.cache_clear()
    status = {s.name: s for s in mcp_status()}
    assert status["directory"].ok and not status["nonsense"].ok
    assert mcp_tools()                       # the good server still works


def test_tavily_key_goes_in_a_header_not_the_url(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    cfg = server_config("tavily")
    assert "tvly-test" not in cfg["url"]
    assert cfg["headers"]["Authorization"] == "Bearer tvly-test"


def test_agent_finds_a_colleague_over_mcp():
    out = final_answer(build_agent(), {"messages": [("user", "Who is Lee?")]},
                       context=DEMO_USERS["mayank"])
    assert "Security" in out
