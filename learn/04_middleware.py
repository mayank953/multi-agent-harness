"""Lesson 4 · Middleware: code that wraps every call.

The model decides; middleware enforces. Here: one limit and one hook.
Run:  uv run python learn/04_middleware.py
"""
from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, wrap_tool_call

from harness_demo.models import get_model
from harness_demo.tools import calculator


@wrap_tool_call
def log_tools(request, handler):
    """Runs around EVERY tool call: before, the call; after, the result."""
    print("→ tool:", request.tool_call["name"], request.tool_call["args"])
    result = handler(request)                    # the real tool runs here
    print("← result:", result.content)
    return result


agent = create_agent(
    get_model(), tools=[calculator],
    middleware=[ModelCallLimitMiddleware(run_limit=5), log_tools],
)
agent.invoke({"messages": [("user", "calculate 12 * 12")]})
