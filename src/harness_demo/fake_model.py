"""A test double for the model: no key, no cost, predictable.

Real runs use a real provider (see models.py). The fake model lets the app,
the tests and rehearsals run offline. It is deliberately simple; later
branches teach it a few more tricks so every feature can be demoed offline.
"""
from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def text_of(m: BaseMessage) -> str:
    c = m.content
    if isinstance(c, str):
        return c
    return " ".join(p.get("text", "") for p in c if isinstance(p, dict))


class FakeModel(BaseChatModel):
    """Echoes the last question, so you can see the plumbing work."""

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        question = next((text_of(m) for m in reversed(messages)
                         if m.type == "human"), "")
        msg = AIMessage(content=f"(fake model) You asked: {question[:200]}")
        return ChatResult(generations=[ChatGeneration(message=msg)])
