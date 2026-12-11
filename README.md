# Mini ChatGPT → Multi-Agent System: a harness, layer by layer

A complete, working **multi-agent assistant** built with **LangChain v1** (`create_agent` + middleware), **LangGraph** persistence, **MCP** and **Streamlit**. It starts as a one-call Mini ChatGPT and grows, one stage at a time, into a reliable multi-agent system.

The example company is **Brightline Software** (fictional). Its employees ask the assistant about company policy, colleagues, the news and maths, and ask it to send emails.

> **Agent = Model + Harness.** The model is the chip; the harness is everything around it: the loop, instructions, tools, context and memory, rules and checks, state and observability. This repo builds every one of those layers in code.

- **Docs:** [Walkthrough (start here)](docs/WALKTHROUGH.md) · [High-level design](docs/HLD.md) · [Low-level design](docs/LLD.md)
- **Runs fully offline** with a built-in fake model. No API key is needed to explore, test or evaluate.

---

## Contents
- [Quick start](#quick-start)
- [What it does](#what-it-does)
- [The six stages](#the-six-stages)
- [LangChain and LangGraph features used](#langchain-and-langgraph-features-used)
- [Architecture at a glance](#architecture-at-a-glance)
- [Project structure](#project-structure)
- [Configuration](#configuration)
- [Testing and evals](#testing-and-evals)
- [Extending it](#extending-it)

---

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/mayank953/multi-agent-harness.git
cd multi-agent-harness
uv sync
cp .env.example .env            # MODEL=fake works with no key
uv run --env-file .env streamlit run app.py
```

For real answers, set one of these in `.env`:
- `MODEL=anthropic:claude-haiku-5-5` with `ANTHROPIC_API_KEY`
- `MODEL=openai:<your mini model>` with `OPENAI_API_KEY`

```bash
uv run pytest -q                              # 27 tests: every stage, the UI, the evals
uv run python -m harness_demo.evals v4        # golden set, LLM judge, pass^3
uv run python servers/directory_server.py     # the MCP server on its own (stdio)
```

---

## What it does

| Ask | What happens |
|---|---|
| "How many days of annual leave do I get?" | The supervisor asks the **docs specialist**, which searches the handbook and cites `leave-policy.md`. |
| "What are the salary bands?" | Answered **only for HR users**: retrieval is permission-aware, using the signed-in user's role from the run context. |
| "Who is Sam?" | The **people specialist** calls the **MCP** directory server. |
| "Any AI news this week?" | The **web specialist** searches the web (Tavily when `TAVILY_API_KEY` is set). |
| "How much is 24 * 3 + 5?" | A safe **calculator** tool, never a guessed number. |
| "Remember that I prefer short answers" | Saved to **long-term memory** (a store) and injected into future prompts. |
| "Email the leave policy to hr@brightline.example" | The run **pauses for human approval**. You can approve, edit the email or reject it. Outside domains are **blocked by a hook**, even if approved. |
| A message containing a card number | **Redacted** before the model sees it. |

Every step streams into the UI. In v5, chats and memories survive a restart, and the sidebar shows a **trace** of every model and tool call.

---

## The six stages

One Streamlit screen; pick the stage in the sidebar. Each stage adds one layer.

| Stage | Adds | Code |
|---|---|---|
| **v0** · Mini GPT | One model call. No tools, no memory, no rules | `stages.mini_gpt` |
| **v1** · One agent | `create_agent` runs the loop over tools: docs search, web search, calculator | `stages.build_v1` |
| **v2** · The harness | Dynamic prompt with user and memories, PII guardrail, call limits, model and tool retries, tool errors as messages, a policy hook, context editing, summarization, short-term (checkpointer) and long-term (store) memory, optional fallback model | `middleware.harness`, `stages.build_v2` |
| **v3** · Human approval | `send_email` behind `HumanInTheLoopMiddleware` (approve, edit or reject) | `stages.build_v3` |
| **v4** · Multi-agent | A supervisor that plans (`TodoListMiddleware`) and delegates to three specialists wrapped as tools. Docs and web are local; people comes via **MCP**. Identity flows down to every specialist | `stages.build_v4` |
| **v5** · Reliability | Durable SQLite checkpointer and store, a `Trace` middleware, and evals with a structured-output LLM judge | `stages.build_v5`, `evals.py` |

---

## LangChain and LangGraph features used

| Feature | Where |
|---|---|
| `create_agent` (agent loop) | `stages.py` |
| `init_chat_model` (any provider via `provider:model`) | `models.get_model` |
| `@tool`, `ToolRuntime[Context]`: tools that know who is asking | `tools.py` |
| `context_schema` (run context that the model can't see or forge) | `user_context.UserContext` |
| `@dynamic_prompt` middleware | `middleware.make_personalize` |
| `@wrap_tool_call` custom middleware (policy hook) | `middleware.guard_tools` |
| Class-based `AgentMiddleware` (`wrap_model_call` + `wrap_tool_call`) | `middleware.Trace` |
| `PIIMiddleware` | harness |
| `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware` | harness |
| `ModelRetryMiddleware`, `ToolRetryMiddleware`, `ToolErrorMiddleware` | harness |
| `ModelFallbackMiddleware` | harness (when `BACKUP_MODEL` is set) |
| `ContextEditingMiddleware` + `ClearToolUsesEdit` | harness |
| `SummarizationMiddleware` | harness |
| `HumanInTheLoopMiddleware` (approve, edit, reject) + `Command(resume=...)` | v3, v4, app |
| `TodoListMiddleware` (planning) | v4 supervisor |
| Multi-agent: subagents as tools, with context propagation | `stages.as_tool` |
| Structured output: `response_format=ToolStrategy(Verdict)` | `evals.make_judge` |
| Short-term memory: `InMemorySaver` → `SqliteSaver`, `thread_id` | v2–v5 |
| Long-term memory: `InMemoryStore` → `SqliteStore`, `runtime.store` | `tools.remember`/`recall`, prompt |
| Streaming: `stream_mode=["updates", "messages"]` | `app.py` |
| MCP: `langchain-mcp-adapters` `MultiServerMCPClient` + a `FastMCP` server | `mcp_tools.py`, `servers/` |
| Optional LangSmith tracing | `.env` (`LANGSMITH_TRACING`) |

---

## Architecture at a glance

```mermaid
flowchart TB
  UI["Streamlit UI<br/>chats · streaming · approve/edit/reject · trace"] --> SUP
  subgraph Harness["Harness (middleware)"]
    SUP["Supervisor agent<br/>create_agent"]
  end
  SUP -->|ask_docs_agent| DOCS["Docs specialist"] --> SD[(handbook<br/>permission-aware)]
  SUP -->|ask_people_agent| PEOPLE["People specialist"] --> MCP[["MCP server<br/>directory"]]
  SUP -->|ask_web_agent| WEB["Web specialist"] --> TAV[(Tavily)]
  SUP --> CALC[calculator] & MEM[remember / recall] & MAIL[send_email ⏸ approval]
  SUP -.-> CK[(SQLite checkpointer<br/>short-term)] & ST[(SQLite store<br/>long-term)]
  SUP -.-> M["Model<br/>(+ fallback)"]
```

The full picture is in [docs/HLD.md](docs/HLD.md): layers, request flow, failure handling, security, scaling and deployment. Classes, middleware order, sequences and data shapes are in [docs/LLD.md](docs/LLD.md).

---

## Project structure

```
app.py                         Streamlit UI (Mini ChatGPT)
servers/directory_server.py    MCP server: people directory (FastMCP, stdio)
src/harness_demo/
  config.py                    Settings from the environment (one place)
  user_context.py              UserContext: who is asking (run context)
  models.py                    get_model() + FakeModel for offline runs
  prompts.py                   Instructions per agent ("settings profile")
  tools.py                     Tools: docs, web, calculator, email, memory
  mcp_tools.py                 MCP tools → sync LangChain tools
  middleware.py                The harness: guardrails, limits, hook, trace…
  stages.py                    v0–v5 builders (single + multi-agent)
  evals.py                     Golden set, LLM judge, pass^k
data/docs/                     The fictional company handbook
tests/                         27 tests (stages, UI, evals), all offline
docs/WALKTHROUGH.md            Step-by-step guide through v0 → v5
docs/HLD.md, docs/LLD.md       High- and low-level design
```

---

## Configuration

Everything is read once in `config.py`. See [.env.example](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `MODEL` | `fake` | `provider:model` for `init_chat_model`, or `fake` |
| `BACKUP_MODEL` | – | Enables `ModelFallbackMiddleware` |
| `JUDGE_MODEL` | `MODEL` | The evals' LLM judge |
| `TAVILY_API_KEY` | – | Real web search |
| `COMPANY_DOMAIN` | `@brightline.example` | Emails allowed only to this domain |
| `MAX_MODEL_CALLS` / `MAX_TOOL_CALLS` | 8 / 6 | Per-run limits |
| `SUMMARIZE_AFTER` / `KEEP_MESSAGES` | 30 / 10 | Summarization trigger and messages kept |
| `DB_PATH` | `data/state.sqlite` | v5 durable chats (memory sits next to it) |

---

## Testing and evals

- **`uv run pytest -q`**: 27 tests, offline.
  - Every harness layer: redaction, tool errors, permissions, short- and long-term memory, approve, edit and reject, the hook.
  - Every specialist, including MCP.
  - Durability across a "restart".
  - The Streamlit screen, driven headlessly with `streamlit.testing`.
- **`uv run python -m harness_demo.evals v4`**: the golden set.
  - Each case runs 3 times and is graded on the **outcome** (an exact check plus an LLM judge with structured output) and the **trajectory** (sensible tool or none).
  - It reports **pass^3**: every trial must pass.
  - With the fake model everything passes by design. Point `MODEL` and `JUDGE_MODEL` at real models to measure real behaviour.
- **`uv run ruff check .`**: lint.

CI runs all three on every push ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

---

## Extending it

- **Real retrieval:** replace `search_docs` with a vector store retriever. Keep the role filter *before* ranking.
- **More MCP servers:** add entries to `MultiServerMCPClient` in `mcp_tools.py`.
- **Production state:** swap `SqliteSaver`/`SqliteStore` for the Postgres versions (`langgraph-checkpoint-postgres`).
- **Handoffs instead of subagents:** see the LangChain multi-agent docs. The tool and state shapes stay the same.
- **Real auth:** fill `UserContext` from your identity provider. Never take identity from the model or the prompt.

## License

MIT. See [LICENSE](LICENSE).
