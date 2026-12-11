"""Lesson 8 · MCP: tools served by another program.

Start the directory server, ask it for its tools, call one.
Run:  uv run python learn/08_mcp.py
"""
import asyncio
import sys

from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({
    "directory": {"transport": "stdio", "command": sys.executable,
                  "args": ["servers/directory_server.py"]},
})


async def main():
    tools = await client.get_tools()             # discovered, not hard-coded
    print("tools:", [t.name for t in tools])
    find = next(t for t in tools if t.name == "find_colleague")
    result = await find.ainvoke({"name": "Lee"})
    print(result[0]["text"])                      # Lee · Security · …


asyncio.run(main())
