"""Build the agent. Each branch adds to this one function.

Branch 02: a model, a profile and tools, in the loop `create_agent` runs:
the model asks for a tool → our code runs it → the result goes back → repeat
until the model answers.
Branch 03: + tools from MCP servers (web search, people, time, web pages).
Branch 04: + the harness: middleware around every model and tool call.
Branch 05: + memory: a checkpointer per chat, a store of facts per user.
Branch 06: + guardrails (decision models) and human approval for emails.
"""
from __future__ import annotations

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from . import prompts
from .decisions import get_decision_model
from .guardrails import guardrails
from .mcp_tools import mcp_tools
from .memory import MEMORY_TOOLS
from .middleware import harness
from .models import get_model
from .tools import TOOLS
from .user_context import UserContext


def build_agent(model=None, checkpointer=None, store=None):
    """The CreateHQ Assistant. Pass a durable checkpointer and store (see
    persistence.open_state); the in-memory defaults are for tests."""
    model = model or get_model()
    return create_agent(
        model,
        tools=[*TOOLS, *MEMORY_TOOLS, *mcp_tools()],
        middleware=[*guardrails(get_decision_model()),   # in, tools, out
                    *harness(model, prompts.PROFILE),
                    approval()],                        # a human decides
        context_schema=UserContext,      # who is asking travels with each run
        checkpointer=checkpointer or InMemorySaver(),   # chats, per thread
        store=store or InMemoryStore(),                 # facts, per user
    )


def approval():
    """Pause before sending an email; a person approves, edits or rejects."""
    return HumanInTheLoopMiddleware(interrupt_on={"send_email": {
        "allowed_decisions": ["approve", "edit", "reject"]}})
