"""Which model answers.

Real runs use a mini model through `init_chat_model` (any provider string
LangChain supports, e.g. "anthropic:claude-haiku-5-5"). Offline runs and the
test-suite use `FakeModel`: deterministic, free, and good enough to drive
every stage, including tool calls, structured output and the LLM judge.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def get_model(name: str | None = None):
    """MODEL=anthropic:claude-haiku-5-5, openai:<mini model>, or fake."""
    from .config import settings
    name = name or settings().model
    if name == "fake":
        return FakeModel()
    return init_chat_model(name, temperature=0, max_retries=2)


# Which tool the fake model picks, by keywords in the user's message.
# The first rule whose tool is bound and whose pattern matches wins.
POLICY = (r"leave|holiday|expense|hotel|policy|security|pricing|handbook|"
          r"our |sick|parental|export|salary|band")
PEOPLE = r"who is|colleague|contact|team members|which team|in the .* team"
RULES = [
    ("send_email", r"\bemail\b|\bsend\b|\bmail\b"),
    ("remember", r"\bremember\b|note that"),
    ("recall", r"what do you (know|remember) about me|\brecall\b"),
    ("calculator", r"\d+\s*[-+*/]\s*\d+|calculate|how much is"),
    ("find_colleague", PEOPLE),
    ("ask_people_agent", PEOPLE),
    ("search_docs", POLICY),
    ("ask_docs_agent", POLICY),
    ("web_search", r"news|latest|today|web|online|this week|released"),
    ("ask_web_agent", r"news|latest|today|web|online|this week|released"),
]


def _text(m: BaseMessage) -> str:
    c = m.content
    if isinstance(c, str):
        return c
    return " ".join(p.get("text", "") for p in c if isinstance(p, dict))


class FakeModel(BaseChatModel):
    """A stand-in model: no key, no cost, predictable.

    - calls one bound tool when the question matches a rule, then answers
      from the tool result ("Here is what I found: …");
    - fills a `Verdict` schema when used as an LLM judge;
    - otherwise echoes the question.
    """

    tool_names: list[str] = []
    disable_streaming: bool = True  # tool calls must not be lost in streams

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        names = [t["name"] if isinstance(t, dict)
                 else getattr(t, "name", "") or getattr(t, "__name__", "")
                 for t in tools]
        return FakeModel(tool_names=names)

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        last = messages[-1]
        if isinstance(last, ToolMessage):
            msg = AIMessage(content=f"Here is what I found: {_text(last)[:600]}")
            return ChatResult(generations=[ChatGeneration(message=msg)])
        question = next((_text(m) for m in reversed(messages)
                         if m.type == "human"), "")
        call = self._judge(question) or self._pick_tool(question)
        if call:
            msg = AIMessage(content="", tool_calls=[call])
        elif "summar" in question.lower():
            msg = AIMessage(content="Summary: the user asked about policies.")
        else:
            msg = AIMessage(content=f"(fake model) You asked: {question[:200]}")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _judge(self, prompt: str) -> dict[str, Any] | None:
        if "Verdict" not in self.tool_names:
            return None
        exp = re.search(r"EXPECTED:\s*(.*)", prompt)
        ans = re.search(r"ANSWER:\s*([\s\S]*)", prompt)
        ok = bool(exp and ans and exp.group(1).strip().lower()
                  in ans.group(1).lower())
        return {"name": "Verdict", "id": "call_" + uuid.uuid4().hex[:8],
                "args": {"passed": ok, "reason": "fake judge: substring"}}

    def _pick_tool(self, question: str) -> dict[str, Any] | None:
        q = question.lower()
        for name, pattern in RULES:
            if name in self.tool_names and re.search(pattern, q):
                return {"name": name, "args": _args(name, question),
                        "id": "call_" + uuid.uuid4().hex[:8]}
        return None


def _args(name: str, question: str) -> dict[str, Any]:
    if name == "calculator":
        m = re.search(r"[\d.]+\s*[-+*/]\s*[\d.()+\-*/\s]+", question)
        return {"expression": (m.group(0) if m else "1+1").strip()}
    if name == "send_email":
        to = re.search(r"[\w.+-]+@[\w.-]+", question)
        return {"to": to.group(0).rstrip(".") if to else
                "team@brightline.example",
                "subject": "Note from the assistant", "body": question[:300]}
    if name == "remember":
        return {"fact": re.sub(r"(?i).*?(remember( that)?|note that)\s*", "",
                               question, count=1)[:200] or question}
    if name == "recall":
        return {}
    if name == "find_colleague":
        m = re.search(r"who is (\w+)|contact (\w+)|colleague (\w+)", question,
                      re.I)
        return {"name": next((g for g in (m.groups() if m else ()) if g),
                             "Sam")}
    if name in ("search_docs", "web_search"):
        return {"query": question[:200]}
    return {"question": question[:300]}


def describe(model) -> str:
    """A short label for the UI."""
    if isinstance(model, FakeModel):
        return "FakeModel (offline, no key)"
    return str(getattr(model, "model", getattr(model, "model_name", model)))
