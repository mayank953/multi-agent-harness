"""Lesson 7 · A specialist agent, used like a tool.

The main agent delegates; the specialist works in its own clean context
and only its final answer comes back.
Run:  uv run python learn/07_subagent.py
"""
from langchain.agents import create_agent
from langchain.tools import tool

from harness_demo.models import get_model
from harness_demo.tools import search_docs

docs_agent = create_agent(get_model(), tools=[search_docs],
                          system_prompt="Answer from the docs. Cite them.")


@tool
def ask_docs_agent(question: str) -> str:
    """Ask the docs specialist about company policy."""
    out = docs_agent.invoke({"messages": [("user", question)]})
    return out["messages"][-1].content          # only the final answer


boss = create_agent(get_model(), tools=[ask_docs_agent])
out = boss.invoke({"messages": [("user", "What is our hotel limit?")]})
print(out["messages"][-1].content[:200])
