"""The harness, as LangChain middleware.

Middleware wraps every model call and every tool call. The model decides;
middleware enforces. The order of the list matters: `before_*` hooks run
first to last, `after_*` hooks last to first, and `wrap_*` hooks nest with
the first one outermost.
"""
from __future__ import annotations

import ipaddress
import logging
import socket
from urllib.parse import urlparse

from langchain.agents.middleware import (
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    LLMToolSelectorMiddleware,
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


def make_profile(base_prompt: str):
    """Dynamic prompt: the profile + who is asking, built for every call."""
    @dynamic_prompt
    def profile(request) -> str:
        user = current(request.runtime)
        return f"{base_prompt}\nYou are helping {user.name} ({user.role})."
    return profile


TRANSIENT = (ConnectionError, TimeoutError)   # worth retrying; bad input isn't


def tool_error_message(exc, request):
    """Turn a crashing tool into a message the model can read and fix."""
    return f"{request.tool_call['name']} failed: {exc}. Fix the input."


def is_private_url(url: str) -> bool:
    """True for localhost, private networks and cloud metadata addresses
    (every address the name resolves to, IPv4 and IPv6)."""
    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return True                       # can't resolve: treat as unsafe
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            return True
    return False


@wrap_tool_call
def guard_tools(request, handler):
    """A hook: runs before every tool call and can block it.
    Policy: the agent may not read internal addresses (SSRF protection)."""
    call = request.tool_call
    if call["name"] == "fetch" and is_private_url(call["args"].get("url", "")):
        log.warning("blocked fetch of %s", call["args"].get("url"))
        return ToolMessage(content="Blocked by policy: internal addresses "
                           "can't be fetched.", tool_call_id=call["id"])
    return handler(request)


def harness(model, base_prompt: str, cfg: Settings | None = None):
    """The harness around one agent: each line is one layer."""
    cfg = cfg or settings()
    layers = [
        make_profile(base_prompt),                          # context
        PIIMiddleware("credit_card", strategy="redact"),    # guardrail
        ModelCallLimitMiddleware(run_limit=cfg.max_model_calls),
        ToolCallLimitMiddleware(run_limit=cfg.max_tool_calls),
        ModelRetryMiddleware(max_retries=2),                # model blips
        ToolErrorMiddleware(tool_error_message),            # no crashes
        ToolRetryMiddleware(max_retries=2, initial_delay=0.5,  # blips only
                            retry_on=TRANSIENT, on_failure="error"),
        guard_tools,                                        # policy hook
        ContextEditingMiddleware(edits=[ClearToolUsesEdit(
            trigger=20_000, keep=3)]),                      # old results
        SummarizationMiddleware(
            model, trigger=("messages", cfg.summarize_after),
            keep=("messages", cfg.keep_messages)),          # long chats
    ]
    if cfg.tool_selector_model:                             # many tools
        layers.append(LLMToolSelectorMiddleware(
            model=get_model(cfg.tool_selector_model), max_tools=4))
    if cfg.backup_model:                                    # outages
        layers.append(ModelFallbackMiddleware(get_model(cfg.backup_model)))
    return layers
