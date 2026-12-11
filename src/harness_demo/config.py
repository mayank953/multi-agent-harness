"""All settings in one place, read once from environment variables.

Nothing else in the package reads os.environ directly. That keeps the
configuration easy to find, easy to override in tests, and easy to document.
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


@dataclass(frozen=True)
class Settings:
    """Every knob of the system. Defaults run fully offline (fake model)."""

    model: str = "fake"            # e.g. anthropic:claude-haiku-5-5
    backup_model: str = ""         # used by ModelFallbackMiddleware
    judge_model: str = ""          # LLM-as-judge in evals ("" = model)
    tavily_api_key: str = ""       # real web search when set
    company_domain: str = "@brightline.example"
    max_model_calls: int = 8       # per run (ModelCallLimitMiddleware)
    max_tool_calls: int = 6        # per run (ToolCallLimitMiddleware)
    summarize_after: int = 30      # messages (SummarizationMiddleware)
    keep_messages: int = 10
    db_path: str = str(ROOT / "data" / "state.sqlite")
    docs_dir: pathlib.Path = field(default=ROOT / "data" / "docs")

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            model=os.getenv("MODEL", "fake"),
            backup_model=os.getenv("BACKUP_MODEL", ""),
            judge_model=os.getenv("JUDGE_MODEL", ""),
            tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
            company_domain=os.getenv("COMPANY_DOMAIN", "@brightline.example"),
            max_model_calls=_int("MAX_MODEL_CALLS", 8),
            max_tool_calls=_int("MAX_TOOL_CALLS", 6),
            summarize_after=_int("SUMMARIZE_AFTER", 30),
            keep_messages=_int("KEEP_MESSAGES", 10),
            db_path=os.getenv("DB_PATH", str(ROOT / "data" / "state.sqlite")),
        )


def settings() -> Settings:
    """Fresh settings from the current environment (cheap; call freely)."""
    return Settings.from_env()
