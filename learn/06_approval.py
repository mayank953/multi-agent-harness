"""Lesson 6 · Human approval: pause before a risky action.

The run stops, a person decides, the run resumes with that decision.
Run:  uv run python learn/06_approval.py
"""
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from harness_demo.models import get_model
from harness_demo.tools import OUTBOX, send_email

agent = create_agent(
    get_model(), tools=[send_email],
    middleware=[HumanInTheLoopMiddleware(interrupt_on={"send_email": True})],
    checkpointer=InMemorySaver(),               # needed to pause + resume
)
cfg = {"configurable": {"thread_id": "1"}}

out = agent.invoke({"messages": [("user", "email hr@brightline.example")]}, cfg)
action = out["__interrupt__"][0].value["action_requests"][0]
print("paused, waiting for a human:", action["name"], action["args"]["to"])

agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
print("approved. outbox:", [e["to"] for e in OUTBOX])
