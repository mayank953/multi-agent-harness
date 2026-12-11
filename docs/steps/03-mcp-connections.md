# 03 · MCP connections

**Where it fits:** the Tools layer. Tools no longer have to live in our code.

## What you build
- `src/harness_demo/mcp_tools.py`: connects to every server in `MCP_SERVERS`, asks each one which tools it has, and gives them to the agent.

| Server | What it adds | Setup |
|---|---|---|
| `directory` | `find_colleague`, `team_members` (our own server in `servers/`) | none |
| `tavily` | `tavily_search`, `tavily_extract`: real web search | optional `TAVILY_API_KEY` (free tier at tavily.com); sent in a header, never in the URL |
| `time` | `get_current_time`, `convert_time` | none (needs `uvx`, which comes with uv) |
| `fetch` | `fetch`: read any web page as text | none (needs `uvx`) |

- Each server is **optional**: one that is down is shown in red in the app and skipped; the agent keeps working with the rest. That's a system design choice (degrade gracefully, don't fail completely).
- `with_sync` is the **Adapter pattern**: MCP tools are async; our agent also calls them synchronously.
- `servers/directory_server.py`: a whole MCP server in ~30 lines with `FastMCP`. Any MCP client (Claude Desktop, Claude Code, Cursor) can use it too.

## Try it
```bash
# in .env
MCP_SERVERS=directory,tavily,time,fetch
TAVILY_API_KEY=tvly-...        # optional
uv run python scripts/check_setup.py      # shows each server and its tools
uv run streamlit run app.py               # sidebar → Connections
uv run python learn/08_mcp.py
```
Ask: *Who is Lee?* · *What's the latest news about LangChain?* · *What time is it?* · *Summarise https://example.com*

## Still missing
Nothing limits how many calls it makes, retries a blip, or blocks a risky action. Next: the harness.
