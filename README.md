<p align="center"><a href="https://learn.krishnaikacademy.com/web/checkout/6ace58af14ccec3b480b1a24"><img src="docs/assets/ai-system-design-bootcamp.jpg" alt="Complete AI System Design And Infrastructure Bootcamp" width="480"></a></p>

> ### 🚀 Complete AI System Design And Infrastructure Bootcamp · Krish Naik Academy
> Build, deploy and scale production-ready AI systems, from architecture to cloud.
>
> - **Mentors:** Mayank Aggarwal and Sourangshu Paul
> - **Starts:** 10 January 2027 · Saturdays and Sundays, 8–11 pm IST · live online + recordings
> - **Program:** 6.5 months (28 weeks) · 56 live sessions · 4 core modules + 6 production projects · intermediate to advanced
> - **You'll learn:** spec-driven AI development, AI coding agents, multi-agent systems with MCP and A2A, inference engineering (vLLM, SGLang, quantization, caching), AI infrastructure on AWS, GCP and Azure with Docker, Kubernetes and Terraform, and production RAG, voice AI, observability, security and evaluation
>
> **[Enroll here](https://learn.krishnaikacademy.com/web/checkout/6ace58af14ccec3b480b1a24)** and use the coupon code **`Mayank`** for an extra **15% off**.
>
> 📺 Like this project? **[Subscribe to my YouTube channel](https://www.youtube.com/@tech.mayankagg)** for more AI system design, agents and Claude Code tutorials.

---

# Multi-Agent Harness: from Mini ChatGPT to a reliable multi-agent system

**One project, built branch by branch.** You start with a chatbot in one screen and finish with a multi-agent system that has real tools, memory, guardrails, tracing and evals. Each branch adds one layer. Switch branches to see exactly what changed and why.

The app is the **CreateHQ Assistant**: an assistant for employees of CreateHQ, a made-up software company. It answers questions about company policy, searches the web, finds colleagues, does maths, remembers you, and sends emails (with your approval).

---

## The branches

| # | Branch | What it adds | You learn |
|---|---|---|---|
| 01 | `01-mini-chatgpt` | Setup, one model call per turn, streaming, any provider (OpenAI, Anthropic, OpenRouter, or offline) | What a chatbot really is; the model as a swappable dependency |
| 02 | `02-agent-and-tools` | `create_agent`, tools (company docs search, calculator), who is asking | The agent loop: the model asks, your code acts |
| 03 | `03-mcp-connections` | Real MCP servers: Tavily web search, our people directory, time, web page fetch | Tools served by other programs; adapters; failing gracefully |
| 04 | `04-harness-middleware` | Limits, retries, fallback model, tool errors, PII redaction, a policy hook, context editing, summarization, tool selection | The harness: rules in code around every call |
| 05 | `05-memory` | Chats saved to SQLite, long-term memory across chats (automatic + tools), a memory panel | Short-term vs long-term memory; state that survives restarts |
| 06 | `06-guardrails-and-approval` | Input and output guardrails driven by a **decision model**, risky-tool screening, human approval for emails | Guardrails as decisions with thresholds; humans in the loop |
| 07 | `07-multi-agent` | A supervisor with docs, web and people specialists, planning with a to-do list, model routing | When to split work across agents, and how |
| 08 | `08-tracing-and-evals` (= `main`) | Langfuse tracing, an in-app trace panel, a golden set with an LLM judge (pass^k) | Observability and proving it works |
| 09 | `09-advanced-harness` | The full design: service API, ports and adapters, Postgres, rate limits, structured logging, containers | Production-grade HLD and LLD |
| 10 | `10-aws-ready` | Bedrock, Aurora Postgres, S3, Secrets Manager, ECS Fargate, CloudWatch, infrastructure as code (not deployed) | Mapping the design onto a cloud |

Every branch builds on the one before, so the difference between two branches is the lesson:

```bash
git diff 03-mcp-connections 04-harness-middleware
```

## Setup (do this once)

1. **Install uv** (Python package manager): https://docs.astral.sh/uv/getting-started/installation/
2. **Get the code and the first branch:**
   ```bash
   git clone https://github.com/mayank953/multi-agent-harness.git
   cd multi-agent-harness
   git checkout 01-mini-chatgpt
   uv sync
   ```
3. **Configure:** `cp .env.example .env`. With `MODEL=fake` everything runs offline and free. For real answers, set `MODEL` and one key (see below).
4. **Check:** `uv run python scripts/check_setup.py`
5. **Run the app:** `uv run streamlit run app.py`
6. **Run the tests:** `uv run pytest -q`

Moving to the next branch: `git checkout 02-agent-and-tools && uv sync`.

### Which model?

| Option | `.env` | Key from |
|---|---|---|
| Offline (no key) | `MODEL=fake` | – |
| Anthropic | `MODEL=anthropic:claude-haiku-5-5` + `ANTHROPIC_API_KEY` | console.anthropic.com |
| OpenAI | `MODEL=openai:<model id>` + `OPENAI_API_KEY` | platform.openai.com |
| OpenRouter (one key, many models) | `MODEL=openrouter:<provider>/<model id>` + `OPENROUTER_API_KEY` | openrouter.ai |

Copy model ids exactly from the provider's model list.

## Step guides

Each branch has a short guide in [`docs/steps/`](docs/steps): what was added, where it fits in the system, how to try it, and what to look at in the code.

## License

MIT
