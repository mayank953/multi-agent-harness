# 07 · Multi-agent

**Where it fits:** the Orchestration layer.

## What you build
`src/harness_demo/agents.py`:

```
supervisor ── ask_docs_agent   → search_docs            (our tool)
           ├─ ask_web_agent    → tavily_search, fetch   (MCP)
           └─ ask_people_agent → find_colleague, …      (MCP, our server)
```

- Each **specialist** is a small `create_agent` with its own prompt, its own tools and a lighter harness. The web specialist keeps the SSRF hook and the risky-tool screening for `fetch` and `tavily_extract`, because those tools now live there.
- `as_tool` wraps a specialist as a tool. Calling it runs the specialist's whole loop, and **only its final answer** comes back (context isolation). It passes the user down, so permissions still apply (Mayank's docs agent can't see HR-only files; Alex's can).
- The **supervisor** keeps the conversation, the memory, the risky tools (email) and the guardrails, and gets `TodoListMiddleware` to plan multi-part requests.
- **Model routing** (`ModelRouterMiddleware`, beta): set `SMALL_MODEL` and `LARGE_MODEL`, and the decision model sends each request to one of them. Easy questions stay cheap.

## When is this worth it?
Split work across agents when the parts are independent, need different tools or permissions, or would overflow one context. It costs more tokens and is harder to debug, so start with one agent (branch 06) and split only when the work splits.

## Try it
```bash
uv run streamlit run app.py
uv run python learn/07_subagent.py
```
- *What is the hotel limit, and who runs Security?* → two specialists, then one answer.
- Sign in as Alex and ask about salary bands, then as Mayank.

## Still missing
You can't see what happened inside a run, what it cost, or prove it's right. Next: tracing and evals.
