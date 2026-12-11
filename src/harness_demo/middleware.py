"""The harness, as LangChain middleware.

Middleware wraps the model call and the tool call. The order of the list
matters: `before_*` hooks run first to last, `after_*` hooks last to first,
and `wrap_*` hooks nest with the first one outermost.
"""
from __future__ import annotations

import logging
import time

from langchain.agents.middleware import (
    AgentMiddleware,
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    ModelRetryMiddleware,
    PIIMiddleware,
    SummarizationMiddleware,
    ToolCallLimitMiddleware,
    ToolErrorMiddleware,
    ToolRetryMiddleware,
    dynamic_prompt,
    wrap_tool_call,
)
from langchain.messages import ToolMessage

from .config import Settings, settings
from .models import get_model
from .user_context import current

log = logging.getLogger(__name__)


def tool_error_message(exc, request):
    """Turn a crashing tool into a message the model can read and fix."""
    return f"{request.tool_call['name']} failed: {exc}. Fix the input."


@wrap_tool_call
def guard_tools(request, handler):
    """A hook: runs before every tool call and can block it.
    Rule from the security policy: company email stays in the company."""
    call = request.tool_call
    domain = settings().company_domain
    if call["name"] == "send_email" and not str(
            call["args"].get("to", "")).endswith(domain):
        log.warning("blocked send_email to %s", call["args"].get("to"))
        return ToolMessage(
            content=f"Blocked by policy: emails only to *{domain}.",
            tool_call_id=call["id"])
    return handler(request)


def make_personalize(base_prompt: str):
    """Dynamic prompt: who is asking + what we remember about them."""
    @dynamic_prompt
    def personalize(request) -> str:
        user = current(request.runtime)
        prompt = f"{base_prompt}\nYou are helping {user.name} ({user.role})."
        store = request.runtime.store
        if store is not None:
            facts = store.search(("memories", user.user_id), limit=5)
            if facts:
                prompt += "\nKnown about them: " + "; ".join(
                    f.value["fact"] for f in facts)
        return prompt
    return personalize


def harness(model, base_prompt: str, cfg: Settings | None = None):
    """The harness around one agent: each line is one layer."""
    cfg = cfg or settings()
    layers = [
        make_personalize(base_prompt),                      # profile
        PIIMiddleware("credit_card", strategy="redact"),    # guardrail
        ModelCallLimitMiddleware(run_limit=cfg.max_model_calls),
        ToolCallLimitMiddleware(run_limit=cfg.max_tool_calls),
        ModelRetryMiddleware(max_retries=2),                # model blips
        ToolRetryMiddleware(max_retries=2, initial_delay=0.5),
        ToolErrorMiddleware(tool_error_message),            # no crashes
        guard_tools,                                        # hook
        ContextEditingMiddleware(edits=[ClearToolUsesEdit(
            trigger=20_000, keep=3)]),                      # old results
        SummarizationMiddleware(
            model, trigger=("messages", cfg.summarize_after),
            keep=("messages", cfg.keep_messages)),          # long chats
    ]
    if cfg.backup_model:                                    # outages
        layers.append(ModelFallbackMiddleware(get_model(cfg.backup_model)))
    return layers


class Trace(AgentMiddleware):
    """Observability: every model call and tool call, with timing and
    tokens. Production would send the same events to LangSmith/OTel."""

    def __init__(self):
        super().__init__()
        self.events: list[dict] = []

    def wrap_model_call(self, request, handler):
        start = time.perf_counter()
        response = handler(request)
        msg = response.result[-1]
        usage = getattr(msg, "usage_metadata", None) or {}
        self.events.append({
            "step": "model", "ms": _ms(start),
            "tools_called": [c["name"] for c in msg.tool_calls],
            "tokens": usage.get("total_tokens", 0)})
        return response

    def wrap_tool_call(self, request, handler):
        start = time.perf_counter()
        result = handler(request)
        self.events.append({"step": "tool:" + request.tool_call["name"],
                            "ms": _ms(start),
                            "args": request.tool_call["args"]})
        return result


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)
