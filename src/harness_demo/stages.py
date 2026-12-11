"""The same assistant, six times: v0 Mini GPT → v5 a reliable multi-agent
system. Each stage adds one layer of the harness.

    v0  one model call (Mini GPT)
    v1  one agent + tools (the loop)
    v2  + the harness: profile, guardrail, limits, retries, hook, context,
          memory (short-term checkpointer + long-term store)
    v3  + a risky action with human approval
    v4  + multi-agent: supervisor, three specialists (one via MCP), planning
    v5  + reliability: durable SQLite state, tracing  (evals: evals.py)

The Streamlit app, the evals and the tests all build agents from here.
"""
from __future__ import annotations

import pathlib
import sqlite3
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, TodoListMiddleware
from langchain.tools import ToolRuntime, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from . import prompts
from .mcp_tools import load_directory_tools
from .middleware import Trace, harness
from .models import get_model
from .tools import calculator, recall, remember, search_docs, send_email, web_search
from .user_context import UserContext, current


def mini_gpt(model, history: list[dict]) -> str:
    """v0: no agent, no tools. One model call with the chat so far."""
    system = {"role": "system", "content": "You are a helpful assistant."}
    return model.invoke([system, *history]).content


def build_v1(model=None):
    """v1: one agent + tools. create_agent runs the loop for us:
    model → tool calls → tool results → model → … → answer."""
    return create_agent(
        model or get_model(),
        tools=[search_docs, web_search, calculator],
        system_prompt=prompts.PROFILE,
    )


def build_v2(model=None, checkpointer=None, store=None):
    """v2: the harness (middleware) + memory per thread + per user."""
    model = model or get_model()
    return create_agent(
        model,
        tools=[search_docs, web_search, calculator, remember, recall],
        middleware=harness(model, prompts.PROFILE),
        context_schema=UserContext,              # who is asking
        checkpointer=checkpointer or InMemorySaver(),   # this chat
        store=store or InMemoryStore(),          # facts across chats
    )


def build_v3(model=None, checkpointer=None, store=None):
    """v3: a risky action, guarded twice: the hook blocks outside
    addresses, and a human approves (or edits) every email first."""
    model = model or get_model()
    approve = HumanInTheLoopMiddleware(interrupt_on={"send_email": {
        "allowed_decisions": ["approve", "edit", "reject"]}})
    return create_agent(
        model,
        tools=[search_docs, web_search, calculator, remember, recall,
               send_email],
        middleware=[*harness(model, prompts.PROFILE), approve],
        context_schema=UserContext,
        checkpointer=checkpointer or InMemorySaver(),
        store=store or InMemoryStore(),
    )


def specialists(model):
    """Three small agents, each with its own tools and a clean context.
    The people agent's tools come from an MCP server."""
    docs = create_agent(model, tools=[search_docs], name="docs_agent",
                        system_prompt=prompts.DOCS_AGENT,
                        context_schema=UserContext)
    web = create_agent(model, tools=[web_search], name="web_agent",
                       system_prompt=prompts.WEB_AGENT,
                       context_schema=UserContext)
    people = create_agent(model, tools=list(load_directory_tools()),
                          name="people_agent",
                          system_prompt=prompts.PEOPLE_AGENT,
                          context_schema=UserContext)
    return docs, web, people


def as_tool(agent, name: str, description: str):
    """Wrap a specialist as a tool. Only its final answer comes back, and
    the caller's identity is passed down (permissions still apply)."""
    @tool(name, description=description)
    def ask(question: str, runtime: ToolRuntime[UserContext]) -> str:
        out = agent.invoke({"messages": [("user", question)]},
                           context=current(runtime))
        return out["messages"][-1].content
    return ask


def build_v4(model=None, checkpointer=None, store=None, trace=None):
    """v4: a supervisor that plans, delegates and owns the conversation."""
    model = model or get_model()
    docs, web, people = specialists(model)
    team = [
        as_tool(docs, "ask_docs_agent", "Company policy and product."),
        as_tool(web, "ask_web_agent", "News and recent public facts."),
        as_tool(people, "ask_people_agent", "Colleagues and teams."),
    ]
    approve = HumanInTheLoopMiddleware(interrupt_on={"send_email": {
        "allowed_decisions": ["approve", "edit", "reject"]}})
    return create_agent(
        model,
        tools=[*team, calculator, remember, recall, send_email],
        middleware=[*([trace] if trace else []),
                    *harness(model, prompts.SUPERVISOR),
                    TodoListMiddleware(), approve],   # plan, then act
        context_schema=UserContext,
        checkpointer=checkpointer or InMemorySaver(),
        store=store or InMemoryStore(),
    )


@dataclass
class ReliableAgent:
    """v5: the v4 system + durable state + a trace of every step."""
    agent: object
    trace: Trace = field(default_factory=Trace)


def build_v5(model=None, db_path: str | None = None) -> ReliableAgent:
    """Chats and memories live in SQLite, so they survive a restart, and
    a run paused for approval resumes later with the same thread_id."""
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.store.sqlite import SqliteStore

    from .config import settings
    chats = pathlib.Path(db_path or settings().db_path)   # short-term
    memory = chats.with_name(chats.stem + "-memory.sqlite")  # long-term
    saver = SqliteSaver(sqlite3.connect(chats, check_same_thread=False))
    store = SqliteStore(sqlite3.connect(           # manages its own BEGIN
        memory, check_same_thread=False, isolation_level=None))
    store.setup()
    trace = Trace()
    agent = build_v4(model, checkpointer=saver, store=store, trace=trace)
    return ReliableAgent(agent, trace)


STAGES = {
    "v0 · Mini GPT (one model call)": "v0",
    "v1 · One agent + tools": "v1",
    "v2 · Harness: limits, retries, hooks, memory": "v2",
    "v3 · Human approval for risky actions": "v3",
    "v4 · Multi-agent: supervisor + specialists": "v4",
    "v5 · Reliability: tracing + durable state": "v5",
}
