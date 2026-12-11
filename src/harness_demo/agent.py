"""Build the agent. Each branch adds to this one function.

Branch 02: a model, a profile and tools, in the loop `create_agent` runs:
the model asks for a tool → our code runs it → the result goes back → repeat
until the model answers.
"""
from __future__ import annotations

from langchain.agents import create_agent

from . import prompts
from .models import get_model
from .tools import TOOLS
from .user_context import UserContext


def build_agent(model=None):
    """The CreateHQ Assistant."""
    return create_agent(
        model or get_model(),
        tools=TOOLS,
        system_prompt=prompts.PROFILE,
        context_schema=UserContext,      # who is asking travels with each run
    )
