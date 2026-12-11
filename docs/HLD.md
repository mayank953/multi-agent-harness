# High-Level Design: Brightline Mini ChatGPT (multi-agent)

This document describes **what the system is made of and why**, using a normal system design flow: requirements → numbers → architecture → request flow → deep dives → trade-offs.

For classes, functions and data shapes, see [LLD.md](LLD.md). For a guided tour of the code stage by stage, see [WALKTHROUGH.md](WALKTHROUGH.md).

---

## 1. Problem and requirements

Brightline employees want one chat assistant that can answer questions about **company policy**, **colleagues**, **recent news** and **numbers**, and can **act** (send an email) safely.

### Functional
- Chat in threads; reopen a thread and continue it.
- Answer policy questions from the handbook, **with the source document named**.
- Answer questions about colleagues and teams from the company directory.
- Search the web for recent facts.
- Do exact arithmetic.
- Remember lasting facts about a user ("I prefer short answers") across chats.
- Send an email from the signed-in user.

### Non-functional (what "good" means)
| Concern | Requirement | How it's met |
|---|---|---|
| **Safety** | No email outside the company domain. A human approves every email. | `guard_tools` hook + `HumanInTheLoopMiddleware` |
| **Privacy** | HR-only docs never reach non-HR users. Card numbers never reach the model. | Role filter in retrieval; `PIIMiddleware` |
| **Bounded cost** | No run can loop forever. | Model-call and tool-call limits |
| **Resilience** | Tool blips, tool crashes and provider outages don't end the chat. | Retries, errors as messages, fallback model |
| **Context health** | Long chats stay small and focused. | Context editing + summarization |
| **Durability** | Chats and memories survive a restart. Paused runs resume. | SQLite checkpointer + store (v5) |
| **Observability** | Every step can be inspected. | `Trace` middleware (and optional LangSmith) |
| **Quality** | Measured, not assumed. | Golden-set evals, LLM judge, pass^k |

### Out of scope
Real authentication (demo users stand in), real email delivery (an outbox list), vector search (keyword search stands in; see §8).

---

## 2. Back-of-the-envelope numbers

These are illustrative numbers for sizing, not measurements.

| Quantity | Estimate | Why it matters |
|---|---|---|
| Model calls per single-agent answer | 2 (decide on a tool → answer) | Base cost unit |
| Model calls per multi-agent answer | about 4 (supervisor 2 + specialist 2) | Multi-agent costs more. Published figures: agents use about 4× the tokens of chat, multi-agent systems about 15× (Anthropic, 2025) |
| Hard ceiling per run | `MAX_MODEL_CALLS=8`, `MAX_TOOL_CALLS=6` | Worst-case cost is known in advance |
| Prompt growth | about 120 tokens per message | Summarize after 30 messages, keep the last 10 |
| MCP call overhead | one short stdio session per call | Fine for a demo. Use a long-lived session in production |

**Design consequence:** use a **mini model** by default, delegate only when a specialist adds value, and cap every loop.

---

## 3. Architecture: the harness in layers

**Agent = Model + Harness.** The model predicts text. The harness turns it into a system that can act safely. We organise the harness in layers, from the screen down to the model:

| # | Layer | What lives there | In this repo |
|---|---|---|---|
| 1 | **Interface** | Chat UI, threads, streaming, approvals | `app.py` (Streamlit) |
| 2 | **Orchestration** | Single agent vs supervisor + specialists | `stages.build_v4`, `as_tool` |
| 3 | **Agent loop** | Model → tools → model, stop conditions | `create_agent` + call limits |
| 4 | **Context & memory** | Instructions, dynamic prompt, summarization, checkpointer, store | `prompts.py`, `make_personalize`, harness, v5 |
| 5 | **Tools** | Typed functions the model can call; MCP | `tools.py`, `mcp_tools.py`, `servers/` |
| 6 | **Control & safety** | Guardrails, hooks, permissions, human approval | `PIIMiddleware`, `guard_tools`, role filter, HITL |
| 7 | **Verification** | Evals, LLM judge | `evals.py` |
| 8 | **State & durability** | Checkpoints, resume after crash | `SqliteSaver`, `SqliteStore` |
| 9 | **Model & infra** | Provider, retries, fallback | `init_chat_model`, `ModelRetry/Fallback` |
| ⟂ | **Observability** (cross-cutting) | Traces of every step | `Trace`, LangSmith (optional) |

```mermaid
flowchart TB
  subgraph L1["1 · Interface"]
    UI[Streamlit: threads · streaming · approve/edit/reject]
  end
  subgraph L2["2 · Orchestration"]
    SUP[Supervisor agent]
    DA[Docs specialist]
    PA[People specialist]
    WA[Web specialist]
  end
  subgraph L5["5 · Tools"]
    SD[search_docs]
    MCP[[MCP directory server]]
    WS[web_search]
    CALC[calculator]
    MEM[remember / recall]
    MAIL[send_email]
  end
  subgraph L8["8 · State"]
    CK[(checkpointer · chats)]
    ST[(store · memories)]
  end
  M[9 · Model + fallback]
  UI --> SUP
  SUP --> DA --> SD
  SUP --> PA --> MCP
  SUP --> WA --> WS
  SUP --> CALC & MEM & MAIL
  SUP -.-> CK & ST
  SUP -.-> M
  H{{"3,4,6 · Harness middleware wraps every model and tool call"}} -.- SUP
```

### Why a supervisor with specialists (and not a swarm)
- The **supervisor owns the conversation** and is the **single writer** of the answer and the only agent that can act (send email). Specialists only **read** and report back.
- Each specialist has a **clean, small context** (its own prompt and tools). Only its final answer returns to the supervisor, so the supervisor's context stays focused (context isolation).
- **Cost control:** the supervisor delegates only when needed, and every agent has its own limits.
- This follows the 2025–26 guidance: multi-agent works best for parallel read and research work with one writer. Parallel writers make conflicting decisions.

---

## 4. Request flow

### A policy question (v4)

```mermaid
sequenceDiagram
  actor U as Employee
  participant UI as Streamlit
  participant H as Harness (middleware)
  participant S as Supervisor model
  participant D as Docs specialist
  participant T as search_docs
  U->>UI: "How many days of annual leave?"
  UI->>H: stream(messages, thread_id, context=user)
  H->>H: dynamic prompt (user + memories), PII redaction, limits
  H->>S: call model
  S-->>H: tool call ask_docs_agent(question)
  H->>D: run specialist (context passed down)
  D->>T: search_docs(query) with the user's role
  T-->>D: matching sections (role-filtered)
  D-->>H: short answer + source
  H->>S: tool result
  S-->>UI: final answer (streamed)
  H->>H: checkpoint state (thread_id)
```

### A risky action (v3/v4)

1. The model asks for `send_email(to, subject, body)`.
2. `HumanInTheLoopMiddleware` **pauses** the run. The state is saved by the checkpointer, and the UI shows **Approve / Edit / Reject**.
3. The UI resumes with `Command(resume={"decisions": [...]})` on the same `thread_id`.
4. Before the tool runs, the `guard_tools` hook checks the domain. Outside addresses are **blocked even if approved** (defence in depth).
5. The tool sends the email from the **signed-in user** (taken from the run context, never from the model).

---

## 5. Deep dives

### 5.1 Failure handling
| Failure | Layer | Behaviour |
|---|---|---|
| Model call fails briefly | `ModelRetryMiddleware` | Retry with backoff |
| Provider down | `ModelFallbackMiddleware` | Switch to `BACKUP_MODEL` |
| Tool fails briefly | `ToolRetryMiddleware` | Retry with backoff and jitter |
| Tool crashes on bad input | `ToolErrorMiddleware` | The error becomes a message the model can read and correct |
| Agent loops | `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware` | Run ends at the limit |
| Process restarts | `SqliteSaver` | Chat and paused runs resume from the last checkpoint |

### 5.2 Context and memory
- **Short-term memory** = the checkpointer, keyed by `thread_id` (one chat).
- **Long-term memory** = the store, keyed by `("memories", user_id)` (all chats). Memories are injected by the dynamic prompt.
- **Context editing** clears old tool results once the context passes a token threshold.
- **Summarization** replaces older messages with a summary once a chat passes `SUMMARIZE_AFTER` messages.

### 5.3 Security
- **Identity** comes from the run context (`UserContext`), set by the application. The model can neither see nor change it.
- **Permission-aware retrieval:** documents are filtered by role *before* ranking, so restricted text never enters any prompt. Identity is passed down to specialists.
- **The lethal trifecta:** this system has private data (the handbook), untrusted content (the web) and a way out (email). Mitigations: email only to the company domain (a hook in code, not a prompt), human approval for every email, and a redacting guardrail on input.
- **Least privilege:** specialists have only the tools they need. Only the supervisor can send email.

### 5.4 Observability and quality
- The `Trace` middleware records every model and tool call with timing, requested tools and tokens. Set `LANGSMITH_TRACING=true` for hosted traces.
- **Evals** (`evals.py`): a golden set, several trials each, graded on the outcome (exact check + LLM judge with structured output) and the trajectory (expected tool). **pass^k** must be 100%.

---

## 6. Data

| Data | Store | Key |
|---|---|---|
| Conversation state (messages, interrupts) | Checkpointer (memory → SQLite) | `thread_id` |
| User memories | Store (memory → SQLite) | `("memories", user_id)` |
| Handbook | Markdown files in `data/docs/` | File + section; `<!-- access: hr -->` marks restricted docs |
| Directory | Inside the MCP server process | Name |
| Outbox | In-process list (demo) | – |

---

## 7. Deployment (target shape)

```mermaid
flowchart LR
  B[Browser] --> APP[Streamlit app<br/>N stateless replicas]
  APP --> PG[(Postgres<br/>checkpointer + store)]
  APP --> MCPS[MCP servers<br/>HTTP transport]
  APP --> LLM[LLM provider + fallback]
  APP --> OBS[LangSmith / OTel]
```

- Swap SQLite for `langgraph-checkpoint-postgres`, so app replicas stay stateless.
- Run MCP servers over HTTP (streamable HTTP transport) with long-lived sessions.
- Put real auth in front of the app and fill `UserContext` from it.

---

## 8. Trade-offs and alternatives

| Decision | Chosen | Alternative | Why |
|---|---|---|---|
| Orchestration | Supervisor + subagents as tools | Handoffs, swarm | One writer, clean contexts, simpler to reason about |
| Retrieval | Keyword sections + role filter | Vector DB | Transparent for learning. The interface stays the same when swapped |
| MCP calls | One stdio session per call | Persistent session | Simplest correct code; slower |
| State | SQLite | Postgres | Zero setup locally. Same interfaces as Postgres |
| Safety for email | Hook + human approval | Prompt instructions | Code can't be talked out of a rule; prompts can |
| Default model | Mini model | Large model | Cost and latency. Escalate only when evals show a need |
