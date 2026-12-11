"""Lesson 5 · Memory: the model forgets, the checkpointer remembers.

Same thread_id = same conversation. New thread_id = a fresh chat.
Run:  uv run python learn/05_memory.py
"""
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from harness_demo.models import get_model

agent = create_agent(get_model(), tools=[], checkpointer=InMemorySaver())


def ask(text, thread):
    cfg = {"configurable": {"thread_id": thread}}
    out = agent.invoke({"messages": [("user", text)]}, cfg)
    return len(out["messages"])                  # messages in this chat


print("chat A, turn 1:", ask("hello", "A"), "messages")
print("chat A, turn 2:", ask("again", "A"), "messages")   # remembers A
print("chat B, turn 1:", ask("hello", "B"), "messages")   # fresh start
