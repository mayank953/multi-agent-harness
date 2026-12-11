"""Tools from an MCP server, ready for a synchronous agent.

MCP (Model Context Protocol) lets any agent use tools served by another
process. langchain-mcp-adapters turns each MCP tool into a LangChain tool.
Those tools are async-only, so we give each one a sync wrapper; every call
opens a short stdio session to the server (stateless and simple).
"""
from __future__ import annotations

import asyncio
import functools
import sys

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from .config import ROOT

SERVER = ROOT / "servers" / "directory_server.py"


def directory_client() -> MultiServerMCPClient:
    return MultiServerMCPClient({
        "directory": {"transport": "stdio", "command": sys.executable,
                      "args": [str(SERVER)]},
    })


@functools.cache
def load_directory_tools() -> tuple[StructuredTool, ...]:
    """Ask the MCP server which tools it has (cached for the process)."""
    tools = asyncio.run(directory_client().get_tools())
    return tuple(_with_sync(t) for t in tools)


def _with_sync(t: StructuredTool) -> StructuredTool:
    def run(**kwargs):
        return asyncio.run(t.coroutine(**kwargs))  # (content, artifact)
    return StructuredTool(name=t.name, description=t.description,
                          args_schema=t.args_schema, func=run,
                          coroutine=t.coroutine,
                          response_format=t.response_format)
