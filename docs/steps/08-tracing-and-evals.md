# 08 · Tracing and evals

**Where it fits:** the Observability and Verification layers. This branch is also `main`: the complete teaching system.

## Tracing: see every step
| View | What you get | Setup |
|---|---|---|
| **Trace panel** in the app (`observability.Trace`, our own middleware) | each model and tool call, its time and tokens | none |
| **Langfuse** (`langfuse.langchain.CallbackHandler`) | the full tree of every run (supervisor → specialist → tool), grouped by chat (`session`) and user, with tokens, cost and latency; eval scores over time | free account at cloud.langfuse.com → project → API keys → `.env` |

```bash
# .env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
uv run python scripts/check_setup.py     # Langfuse ✅
```
How it's wired: `run.thread()` builds every run's config; `observability.traced()` adds the Langfuse handler and the metadata `langfuse_session_id` (the chat) and `langfuse_user_id`. Nothing else in the code knows Langfuse exists.

## Evals: prove it works, every time
`src/harness_demo/evals.py`: a golden set of real questions (including *must refuse* and *must not see HR data*), each run 3 times.
- **Outcome**: an exact check (code) and an LLM judge with structured output (`ToolStrategy(Verdict)`).
- **Trajectory**: did it use a sensible tool, or none?
- **pass^k**: a case passes only if every trial passes. That's what users experience.
- With Langfuse on, each grade is sent as a score on the run's trace.

```bash
uv run python -m harness_demo.evals         # exits 1 if any case fails
uv run python learn/09_evals.py
```
CI runs the evals on every push, on the fake model.

## The whole system
See [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md), [`docs/HLD.md`](../HLD.md) and [`docs/LLD.md`](../LLD.md).
