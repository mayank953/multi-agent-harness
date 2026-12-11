"""A small MCP server: Brightline's people directory.

Any MCP client (Claude Code, Claude Desktop, our agents) can use it.
Run on its own:  uv run python servers/directory_server.py   (stdio)
"""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("brightline-directory", log_level="WARNING")

PEOPLE = {
    "alex": {"name": "Alex", "team": "HR", "email": "alex@brightline.example"},
    "sam": {"name": "Sam", "team": "Platform", "email": "sam@brightline.example"},
    "lee": {"name": "Lee", "team": "Security", "email": "lee@brightline.example"},
}


@mcp.tool()
def find_colleague(name: str) -> str:
    """Find a colleague by first name: their team and email."""
    person = PEOPLE.get(name.strip().lower())
    if not person:
        return f"No one called {name} in the directory."
    return f"{person['name']} · {person['team']} · {person['email']}"


@mcp.tool()
def team_members(team: str) -> str:
    """List everyone in a team (HR, Platform, Security)."""
    names = [p["name"] for p in PEOPLE.values()
             if p["team"].lower() == team.strip().lower()]
    return ", ".join(names) or f"No team called {team}."


if __name__ == "__main__":
    mcp.run()  # stdio transport by default
