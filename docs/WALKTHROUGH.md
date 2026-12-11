# Walkthrough: from Mini ChatGPT to a reliable multi-agent system

Read this with the app open (`uv run streamlit run app.py`) and `src/harness_demo/stages.py` beside it. Each step names:
- the **problem** the previous stage leaves,
- the **code** that fixes it,
- **what to try** in the app,
- **what you should see**.

New to agents? Do the nine short lessons in [`learn/`](../learn) first; each one is a simple version of a step below.

Every step works with `MODEL=fake` (no key). With a real mini model the answers read better, but the behaviour is the same.

---

## Step 0 · Mini GPT (`v0`)

**Code:** `stages.mini_gpt`: one `model.invoke([system, *history])`.

**Try:** "How many days of annual leave do I get?"

**You'll see:** a guess. The model has never seen Brightline's handbook.

**What's missing:** tools, memory, rules and checks. That missing part is the *harness*.

---

## Step 1 · One agent with tools (`v1`)

**Problem:** the model can't look anything up.

**Code:** `stages.build_v1`:
```python
create_agent(model, tools=[search_docs, web_search, calculator],
             system_prompt=prompts.PROFILE)
```
`create_agent` runs the **agent loop** for you:
1. The model decides whether to call a tool.
2. LangChain runs the tool.
3. The result goes back to the model.
4. This repeats until the model answers without calling a tool.

**Read:** `tools.py`.
- Each tool is a typed function.
- Its **docstring is its description**, which the model reads to choose it.
- `calculator` parses an AST and allows only arithmetic, so it never `eval`s code.

**Try:**
- "How many days of annual leave do I get?" → the step line shows `search_docs`, and the answer cites `leave-policy.md`.
- "How much is 24 * 3 + 5?" → `calculator` → 77.

**Notice:** ask a follow-up and it has forgotten the first question. v1 has no memory.

---

## Step 2 · The harness (`v2`)

**Problem:** a bare loop can run forever, crash on one bad tool call, leak data, forget everything, and choke on long chats.

**Code:** `stages.build_v2` adds:
- `middleware=harness(model, PROFILE)`
- `context_schema=UserContext`
- a checkpointer (memory per chat)
- a store (memory per user)

Read `middleware.harness` top to bottom. Each line is one layer:

| Layer | Try this | You'll see |
|---|---|---|
| Dynamic prompt (`make_personalize`) | Switch the user in the sidebar | The prompt says who you are; memories are added |
| `PIIMiddleware` | "calculate 2+2, my card is 4111 1111 1111 1111" | The stored message shows `[REDACTED_CREDIT_CARD]` |
| Limits | (protects against loops) | Runs stop after `MAX_MODEL_CALLS` |
| Retries + `ToolErrorMiddleware` | "calculate 2 * (3 + 4" | "calculator failed: … Fix the input." instead of a crash |
| `guard_tools` hook | (used in step 3) | Blocks email outside the company |
| Context editing + summarization | Very long chats | Old tool results cleared; old messages summarized |
| Checkpointer | Ask two related questions in one chat | The second answer knows the first |
| Store + `remember`/`recall` | "Remember that I prefer short answers", then a **new chat**: "What do you know about me?" | The fact survives across chats |
| Permissions (`search_docs` + `UserContext`) | As **mayank**: "What are the salary bands?" Then as **alex** (HR) | Employee: "No matching section in the docs you can access." HR: the bands |

**Why the role filter lives in the tool, not the prompt:** a prompt can be talked around; code can't. Filtering *before* ranking means restricted text never reaches the model.

---

## Step 3 · Human approval for risky actions (`v3`)

**Problem:** sending an email can't be undone.

**Code:** `stages.build_v3` adds `send_email` and:
```python
HumanInTheLoopMiddleware(interrupt_on={"send_email": {
    "allowed_decisions": ["approve", "edit", "reject"]}})
```

**Try:** "Send an email to hr@brightline.example about my leave."

**You'll see:**
1. The run **pauses**, and the app shows the exact call with **Approve / Send edited / Reject**.
2. Change the body and press *Send edited*.
3. The **Outbox** in the sidebar shows the email sent **from you**: the sender comes from `UserContext`, not from the model.

**Try:** "Send an email to someone@gmail.com", then Approve.

**You'll see:** "Blocked by policy". The `guard_tools` hook runs *after* approval and still says no. That is defence in depth.

**How resume works:**
- The checkpointer saved the paused state.
- The app calls `agent.stream(Command(resume={"decisions": [...]}), same thread_id)`.

---

## Step 4 · Multi-agent: a supervisor and three specialists (`v4`)

**Problem:** one agent with every tool has a crowded context and a long prompt, and it mixes different jobs.

**Code:** `stages.specialists` + `stages.as_tool` + `stages.build_v4`.

**The specialists:**
- **docs_agent** (`search_docs`)
- **web_agent** (`web_search`)
- **people_agent**, whose tools come from an **MCP server** (`servers/directory_server.py`, loaded by `mcp_tools.py`)

**The supervisor:**
- Calls each specialist as a tool. Only the specialist's final answer comes back (**context isolation**).
- Passes the user's context down (**identity propagation**).
- Can **plan** with `write_todos` (`TodoListMiddleware`).
- Is the **only agent that can act**: `send_email`, behind approval.

**Try:**
- "What is the hotel limit per night?" → `ask_docs_agent`
- "Who is Lee?" → `ask_people_agent` → MCP `find_colleague` → Security
- As **alex**: "What are the salary bands?" → the docs specialist sees alex's role and answers. As **mayank** it doesn't.

**Design rule:** many readers, one writer. Specialists read and report. Only the supervisor writes the answer and takes actions.

---

## Step 5 · Reliability: state that survives, traces, evals (`v5`)

**Problems:** in-memory state dies with the process; you can't see what happened; "it worked once" isn't a guarantee.

**Code:** `stages.build_v5`:
- **Durable state:**
  - Chats go to `SqliteSaver` (`DB_PATH`).
  - Memories go to `SqliteStore` (a separate file).
  - Restart the app, reopen the thread, and the conversation is there. A run paused for approval can be approved later.
- **Tracing:** `middleware.Trace` records every model and tool call with timing and tokens. Open **Trace** in the sidebar. Set `LANGSMITH_TRACING=true` for hosted traces.
- **Evals:** `uv run python -m harness_demo.evals v4`.
  - **Golden set:** real questions, each with an expected fact and an expected tool, including one *negative* case: an employee must not get salary bands.
  - **Graders:**
    - an exact substring check;
    - an **LLM judge** that returns a validated `Verdict` object (`response_format=ToolStrategy(Verdict)`);
    - a trajectory check (the right tool was used).
  - **pass^3:** each case runs 3 times and must pass every time. That is what users actually experience.

**Try:** point `MODEL` and `JUDGE_MODEL` at real models and re-run the evals. That is the real quality measurement. The fake model passes by design.

---

## Where to go next

- Swap keyword search for a vector store. Keep the role filter before ranking.
- Add a second MCP server (a calendar, a ticketing system) in `mcp_tools.py`.
- Use Postgres savers in production; run MCP servers over HTTP.
- Add your own failure cases to `GOLDEN` whenever users report a bad answer.
