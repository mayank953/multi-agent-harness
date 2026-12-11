"""Lesson 2 · One tool call, by hand.

The model can't do maths reliably, but it can ASK for a tool. Our code runs
the tool and hands the result back. This is the heart of every agent.
Run:  uv run python learn/02_tool_by_hand.py
"""
from langchain.messages import HumanMessage, ToolMessage

from harness_demo.models import get_model
from harness_demo.tools import calculator

model = get_model().bind_tools([calculator])     # tell the model the tool
messages = [HumanMessage("How much is 24 * 3 + 5?")]

reply = model.invoke(messages)                   # 1. model asks for a tool
call = reply.tool_calls[0]
print("model asks for:", call["name"], call["args"])

result = calculator.invoke(call["args"])         # 2. OUR code runs it
messages += [reply, ToolMessage(result, tool_call_id=call["id"])]

final = model.invoke(messages)                   # 3. model answers with it
print("answer:", final.content)
