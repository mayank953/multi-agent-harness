"""Lesson 9 · Evals: prove it works, every time.

Run each question several times; it passes only if EVERY run is right.
Run:  uv run python learn/09_evals.py
"""
from langchain.agents import create_agent

from harness_demo.models import get_model
from harness_demo.tools import calculator, search_docs

agent = create_agent(get_model(), tools=[calculator, search_docs])
GOLDEN = [("How many days of annual leave?", "24 days"),
          ("How much is 24 * 3 + 5?", "77")]

for question, expected in GOLDEN:
    runs = [agent.invoke({"messages": [("user", question)]})
            for _ in range(3)]
    passed = all(expected in r["messages"][-1].content for r in runs)
    print("PASS" if passed else "FAIL", question)
