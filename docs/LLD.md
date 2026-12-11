# Low-Level Design: modules, classes and data

This document covers **how the code is organised**: each module's responsibility, the main classes and functions, the middleware order, the data shapes and the key sequences. The architecture and its reasons are in [HLD.md](HLD.md).

---

## 1. Module map and dependencies

```mermaid
flowchart LR
  app[app.py] --> stages
  stages --> middleware & tools & mcp_tools & models & prompts & user_context
  middleware --> config & models & user_context
  tools --> config & user_context
  mcp_tools --> config
  evals --> stages & models & user_context
  models --> config
```

| Module | Responsibility | Depends on |
|---|---|---|
| `config.py` | `Settings`: the only place that reads environment variables | – |
| `user_context.py` | `UserContext` (who is asking), demo users, `current(runtime)` | – |
| `models.py` | `get_model()` (real provider or `FakeModel`), `FakeModel` | config |
| `prompts.py` | Instruction strings for each agent | – |
| `tools.py` | All local tools (`@tool` functions) | config, user_context |
| `mcp_tools.py` | Loads MCP tools from `servers/directory_server.py` and gives them a sync wrapper | config |
| `middleware.py` | The harness: custom middleware + `harness()` builder + `Trace` | config, models, user_context |
| `stages.py` | Builders for v0–v5 (agent graphs) | everything above |
| `evals.py` | Golden set, LLM judge, grader, CLI | stages, models |
| `app.py` | Streamlit UI | stages, models, tools, user_context |

Design rules:
- **Dependencies point one way:** `app` → `stages` → building blocks. Building blocks never import `stages` or `app`.
- **Configuration is injected, not scattered:** `settings()` is called where it's needed, and tests override it with environment variables.
- **Identity is data, not prompt:** `UserContext` travels as run context, never as message text.

---

## 2. Key types

```python
@dataclass(frozen=True)
class Settings:                 # config.py
    model: str = "fake"; backup_model: str = ""; judge_model: str = ""
    tavily_api_key: str = ""; company_domain: str = "@brightline.example"
    max_model_calls: int = 8; max_tool_calls: int = 6
    summarize_after: int = 30; keep_messages: int = 10
    db_path: str; docs_dir: Path

@dataclass(frozen=True)
class UserContext:              # user_context.py
    user_id: str = "mayank"; name: str = "Mayank"
    role: str = "employee"      # or "hr"
    email: str = "mayank@brightline.example"

class Verdict(BaseModel):       # evals.py: structured output of the judge
    passed: bool
    reason: str

@dataclass
class ReliableAgent:            # stages.py: v5 result
    agent: CompiledStateGraph
    trace: Trace
```

---

## 3. Tools (`tools.py`, `mcp_tools.py`)

| Tool | Signature (model-visible args) | Uses `runtime` for | Side effects |
|---|---|---|---|
| `search_docs` | `(query: str)` | The user's **role**: HR-only docs are filtered out *before* ranking | None |
| `web_search` | `(query: str)` | – | HTTP to Tavily (only if a key is set) |
| `calculator` | `(expression: str)` | – | None. Parses an AST that allows only `+ - * /` and numbers |
| `send_email` | `(to, subject, body)` | The **sender's** email | Appends to `OUTBOX` |
| `remember` | `(fact: str)` | `runtime.store`, user id | Writes to the store |
| `recall` | `()` | `runtime.store`, user id | None |
| `find_colleague` (MCP) | `(name: str)` | – | Runs in the MCP server process |
| `team_members` (MCP) | `(team: str)` | – | Runs in the MCP server process |

Notes:
- A `runtime: ToolRuntime[UserContext]` parameter is injected by LangChain and **hidden from the model**. Typing it with `UserContext` gives a correct schema, so nothing gets serialized as `None`.
- Docstrings are the tools' descriptions: they say *what* the tool does and *when* to use it.
- `search_docs` splits each Markdown file into `## ` sections, skips sections with a title but no text, scores whole-word matches (minus stopwords) and returns the top 2 sections labelled `[file · section]`.
- MCP tools from `langchain-mcp-adapters` are async-only. `_with_sync` wraps each one so `tool.invoke(...)` runs the coroutine with `asyncio.run`. Each call opens a short stdio session to the server.

---

## 4. The harness: middleware order (`middleware.harness`)

`harness(model, base_prompt, cfg)` returns this list. Order matters:
- `before_*` hooks run first to last.
- `after_*` hooks run last to first.
- `wrap_*` hooks nest, with the first one outermost.

| # | Middleware | Hook type | Purpose |
|---|---|---|---|
| 1 | `make_personalize(base_prompt)` | `@dynamic_prompt` | System prompt = instructions + "You are helping {name} ({role})" + up to 5 memories from the store |
| 2 | `PIIMiddleware("credit_card", strategy="redact")` | before model | Card numbers in the input become `[REDACTED_CREDIT_CARD]` |
| 3 | `ModelCallLimitMiddleware(run_limit=8)` | before model | Ends a run that makes too many model calls |
| 4 | `ToolCallLimitMiddleware(run_limit=6)` | wrap tool | Caps tool calls per run |
| 5 | `ModelRetryMiddleware(max_retries=2)` | wrap model | Retries failed model calls with backoff |
| 6 | `ToolRetryMiddleware(max_retries=2, initial_delay=0.5)` | wrap tool | Retries failed tool calls with backoff and jitter |
| 7 | `ToolErrorMiddleware(tool_error_message)` | wrap tool | Turns an exception into a `ToolMessage` the model can read |
| 8 | `guard_tools` | `@wrap_tool_call` | **Policy hook:** blocks `send_email` outside `COMPANY_DOMAIN` |
| 9 | `ContextEditingMiddleware([ClearToolUsesEdit(trigger=20_000, keep=3)])` | before model | Clears old tool results in long contexts |
| 10 | `SummarizationMiddleware(model, trigger=("messages", 30), keep=("messages", 10))` | before model | Summarizes older messages |
| 11 | `ModelFallbackMiddleware(get_model(BACKUP_MODEL))` | wrap model | Only if `BACKUP_MODEL` is set |

Stage-specific additions:
- **v3:** `HumanInTheLoopMiddleware(interrupt_on={"send_email": {"allowed_decisions": ["approve", "edit", "reject"]}})`.
- **v4:** `TodoListMiddleware()` (adds the `write_todos` planning tool) and the same human-in-the-loop middleware.
- **v5:** `Trace()` goes first, so it is outermost and times everything.

### Custom middleware in detail
- **`guard_tools`** (`@wrap_tool_call`): it receives the `ToolCallRequest` and the `handler`.
  - If the call is `send_email` to an outside address, it returns a `ToolMessage` ("Blocked by policy…") and **never calls `handler`**, so the tool never runs.
  - Otherwise it returns `handler(request)`.
- **`make_personalize`** returns a `@dynamic_prompt` function that reads `request.runtime.context` (user) and `request.runtime.store` (memories).
- **`Trace`** (an `AgentMiddleware` subclass) implements both `wrap_model_call` and `wrap_tool_call`.
  - Model calls: it times the call and appends `{"step": "model", "ms", "tools_called", "tokens"}`.
  - Tool calls: it appends `{"step": "tool:<name>", "ms", "args"}`.

---

## 5. Stage builders (`stages.py`)

| Builder | Returns | Tools | Middleware | Checkpointer / Store |
|---|---|---|---|---|
| `mini_gpt(model, history)` | `str` | – | – | – |
| `build_v1(model)` | agent | docs, web, calculator | – (static `system_prompt`) | – / – |
| `build_v2(model, checkpointer, store)` | agent | + remember, recall | `harness(...)` | `InMemorySaver` / `InMemoryStore` |
| `build_v3(...)` | agent | + send_email | harness + human approval | same |
| `build_v4(..., trace)` | agent | 3 specialist tools, calculator, memory, send_email | [trace] + harness(SUPERVISOR) + TodoList + human approval | same |
| `build_v5(model, db_path)` | `ReliableAgent` | as v4 | as v4 + `Trace` | `SqliteSaver` / `SqliteStore` |

### Specialists as tools (`specialists`, `as_tool`)
```python
def as_tool(agent, name, description):
    @tool(name, description=description)
    def ask(question: str, runtime: ToolRuntime[UserContext]) -> str:
        out = agent.invoke({"messages": [("user", question)]},
                           context=current(runtime))   # identity flows down
        return out["messages"][-1].content             # only the answer
    return ask
```
- **Context isolation:** the specialist's tool calls and long tool results stay inside the specialist. The supervisor sees one short `ToolMessage`.
- **Identity propagation:** the same `UserContext` is passed to the specialist, so the role filter in `search_docs` still applies.
- **Least privilege:** specialists can't send email. Only the supervisor has `send_email`, and it is behind approval.

### Durable state (v5)
- Chats are stored in `DB_PATH` (`SqliteSaver`, a normal connection).
- Memories are stored in `<DB_PATH stem>-memory.sqlite` (`SqliteStore`, connection with `isolation_level=None` because the store manages its own transactions; `store.setup()` creates its tables).
- They are separate files and separate connections, so the checkpointer's and the store's transactions never collide.

---

## 6. Key sequences

### Interrupt and resume (approval)
```mermaid
sequenceDiagram
  participant UI
  participant A as Agent (checkpointer)
  participant HITL as HumanInTheLoopMiddleware
  participant G as guard_tools
  participant T as send_email
  UI->>A: stream({"messages": [...]}, thread_id)
  A->>HITL: model wants send_email(...)
  HITL-->>UI: update {"__interrupt__": [Interrupt(value={action_requests, review_configs})]}
  Note over A: state saved under thread_id
  UI->>A: stream(Command(resume={"decisions": [{"type": "edit", ...}]}), thread_id)
  A->>G: tool call (edited args)
  G->>T: allowed (company domain)
  T-->>A: "Email sent to … (from …)"
  A-->>UI: final answer
```

Interrupt payload (`interrupt.value`):
```python
{"action_requests": [{"name": "send_email", "args": {"to": ..., "subject": ..., "body": ...},
                      "description": "Tool execution requires approval ..."}],
 "review_configs": [{"action_name": "send_email",
                     "allowed_decisions": ["approve", "edit", "reject"]}]}
```

Decisions:
- `{"type": "approve"}`
- `{"type": "edit", "edited_action": {"name": "send_email", "args": {...}}}`
- `{"type": "reject", "message": "..."}`

### Streaming in the UI (`app.run`)
`agent.stream(payload, cfg, context=user, stream_mode=["updates", "messages"])` yields `(mode, chunk)` pairs:
- `("messages", (token, metadata))`: tokens are appended only when `metadata["langgraph_node"] == "model"`, so tool output isn't shown as answer text.
- `("updates", {node: {"messages": [...]}})`: tool calls and tool results become step lines in `st.status`.
- `("updates", {"__interrupt__": [...]})`: the run paused for approval; the UI stores it and renders Approve, Edit and Reject.

---

## 7. Data shapes

| Item | Shape |
|---|---|
| Agent input | `{"messages": [("user", "text")]}` or `Command(resume=...)` |
| Run config | `{"configurable": {"thread_id": "<id>"}}` + `context=UserContext(...)` |
| State | `{"messages": [HumanMessage, AIMessage(tool_calls=[...]), ToolMessage, ...], "todos"?: [...]}` |
| Store item | namespace `("memories", user_id)`, key `uuid4().hex`, value `{"fact": "..."}` |
| Trace event | `{"step": "model" or "tool:<name>", "ms": int, ...}` |
| Eval result | `{"q", "passed", "trials", "all_passed", "why_failed"}` |

---

## 8. `FakeModel`: the offline stand-in

A `BaseChatModel` subclass:
- **`bind_tools(tools)`** returns a new `FakeModel(tool_names=[...])`.
- **`_generate`** works as follows:
  1. If the last message is a `ToolMessage`, answer "Here is what I found: <result>".
  2. If a `Verdict` tool is bound (judge mode), fill it: `passed` is true when the EXPECTED text appears in the ANSWER.
  3. Otherwise pick the first rule in `RULES` whose tool is bound and whose regex matches the question, and emit one tool call with arguments from `_args`.
  4. Otherwise echo the question.
- **`disable_streaming = True`** stops streaming from dropping tool calls. The base class falls back to `_generate`.

It makes every stage, the UI and the evals deterministic and testable without keys. **It is not a quality measure:** run the evals against a real `MODEL`.

---

## 9. Error handling summary

| Where | Error | Handling |
|---|---|---|
| Tool body | Any exception | `ToolRetryMiddleware` → `ToolErrorMiddleware` → readable `ToolMessage` |
| Model call | Provider error | `ModelRetryMiddleware` → `ModelFallbackMiddleware` (if configured) |
| Loop | Too many calls | Limit middleware ends the run |
| Policy | Outside email | `guard_tools` returns "Blocked by policy" |
| Web | No key | `web_search` returns a clear offline message |
| Memory | No store (v1) | Tools return "Long-term memory is off in this stage." |

---

## 10. Testing strategy (`tests/`)

| File | Covers |
|---|---|
| `test_stages.py` | Every stage and harness layer: loop shape, middleware order, fallback, redaction, tool errors, permissions, both memories, approve, edit and reject, the hook, delegation to each specialist (MCP included), identity propagation, planning tool, trace, restart durability |
| `test_app.py` | The Streamlit UI driven headlessly (`streamlit.testing.v1.AppTest`): v0, v1, the v3 approval flow, v4 via MCP |
| `test_evals.py` | The judge returns a validated `Verdict`; the golden set passes on v1, v2 and v4 |
| `conftest.py` | Forces `MODEL=fake`, isolates `DB_PATH` per test, clears the outbox |
