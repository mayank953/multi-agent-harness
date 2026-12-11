"""Lesson 3 · The agent loop, built for us.

create_agent repeats lesson 2 until the model stops asking for tools.
Run:  uv run python learn/03_agent_loop.py
"""
from langchain.agents import create_agent

from harness_demo.models import get_model
from harness_demo.tools import calculator, search_docs

agent = create_agent(
    get_model(),
    tools=[calculator, search_docs],
    system_prompt="Use the tools. Never guess numbers.",
)

out = agent.invoke({"messages": [("user", "How many days of annual leave?")]})
for m in out["messages"]:                        # human → ai → tool → ai
    text = str(m.content).replace("\n", " ")[:70]
    print(f"{m.type:>5}: {text or '(asks for a tool)'}")
