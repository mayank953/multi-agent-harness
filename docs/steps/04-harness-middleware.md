# 04 · The harness: middleware

**Where it fits:** Control & safety, Context, and Model & infra layers, wrapped around the Agent loop.

## What you build
`src/harness_demo/middleware.py` → `harness()` returns a list. Each line is one layer:

| Layer | LangChain piece | Why |
|---|---|---|
| Profile + who is asking | `@dynamic_prompt` | the prompt is rebuilt for every call |
| Card numbers redacted | `PIIMiddleware` | the model never sees them |
| Call limits | `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware` | no endless loops, no runaway bills |
| Retries | `ModelRetryMiddleware`, `ToolRetryMiddleware` (network blips and timeouts only, inside the error layer) | blips don't become errors; bad input isn't retried |
| Tool errors | `ToolErrorMiddleware` | a crash becomes a message the model can fix |
| Policy hook | `@wrap_tool_call guard_tools` | rules in code: no fetching internal addresses |
| Old tool results cleared | `ContextEditingMiddleware` | keeps each call small |
| Long chats summarised | `SummarizationMiddleware` | context stays under budget |
| Tool selection (optional) | `LLMToolSelectorMiddleware` | with many MCP tools, a small model picks the relevant 4 |
| Backup model (optional) | `ModelFallbackMiddleware` | survive a provider outage |

Design: the **Chain of Responsibility / Decorator** pattern. Each layer does one job and can be added, removed or reordered without touching the agent.

## Try it
```bash
uv run python learn/04_middleware.py
uv run streamlit run app.py
```
- *calculate 2 + 2, card 4111 1111 1111 1111* → the card number is redacted.
- *calculate 2 * (3 + 4* → the tool fails, the model reads the error.
- Set `MAX_MODEL_CALLS=1` and ask something that needs a tool: the limit stops it.

## Still missing
Refresh the page and the chat is gone; the assistant forgets you. Next: memory.
