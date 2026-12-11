"""All settings in one place, read once from environment variables.

`.env` is loaded automatically, so `cp .env.example .env` is all the setup a
learner needs. Nothing else in the package reads os.environ directly.
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field

from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Every knob of the system. Defaults run fully offline (fake model)."""

    model: str = "fake"            # provider:model, e.g. anthropic:claude-haiku-5-5
    docs_dir: pathlib.Path = field(default=ROOT / "data" / "docs")
    mcp_servers: tuple[str, ...] = ("directory",)   # see mcp_tools.py
    tavily_api_key: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            model=os.getenv("MODEL", "fake"),
            mcp_servers=tuple(s.strip() for s in os.getenv(
                "MCP_SERVERS", "directory").split(",") if s.strip()),
            tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
        )


def settings() -> Settings:
    """Fresh settings from the current environment (cheap; call freely)."""
    return Settings.from_env()
