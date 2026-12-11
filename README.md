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
| Amazon Bedrock (branch 10) | `MODEL=bedrock_converse:<model id>` + AWS credentials, `uv sync --extra aws` | AWS console → Bedrock → model access |

Copy model ids exactly from the provider's model list.

## Step guides

Each branch has a short guide in [`docs/steps/`](docs/steps): what was added, where it fits in the system, how to try it, and what to look at in the code.

Branch 10 maps the design onto AWS: architecture, service mapping, assumptions, cost drivers, security and the (not yet run) deploy steps are in [`docs/AWS.md`](docs/AWS.md). The infrastructure is AWS CDK in [`infra/`](infra), checked offline; nothing is deployed.

## License

MIT
