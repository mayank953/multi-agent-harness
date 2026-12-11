# 09 · The advanced harness (production design)

**Not part of the live walkthrough.** This branch shows what changes when the assistant becomes a service that many people and teams rely on. Everything from 01–08 stays; this adds the service around it.

## The shape
```mermaid
flowchart LR
    U["Users / other apps"] -->|HTTPS + bearer token| API["API service (FastAPI)"]
    W["Streamlit screen"] --> AG
    API --> RL["Rate limit (per user)"] --> AG["Agent (supervisor + specialists)"]
    AG --> MW["Harness middleware"]
    AG --> MCP["MCP servers"]
    AG --> M["Model provider(s)"]
    AG --> PG[("Postgres: chats + memories")]
    AG -.-> LF["Langfuse traces + scores"]
    API -.-> LOG["JSON logs with request id"]
```

## What's added, and why
| Concern | Added | Design choice |
|---|---|---|
| Other apps need it, not just a screen | `service/api.py`: chat (streaming SSE or JSON), approvals, threads, memories | The agent is built **once** at startup (lifespan) and shared; the API is thin |
| Who is asking | `service/auth.py`: bearer token → `UserContext` | Identity comes from the server, never from the request body or the model |
| One user can't flood it | `service/ratelimit.py`: per-user token bucket behind a `RateLimiter` interface | In memory for one process; the same interface backed by Redis for a fleet |
| Many processes, backups | `persistence.open_postgres`: Postgres checkpointer + store on one pool | Same two interfaces as SQLite (Repository); chosen by `DATABASE_URL` |
| Follow one request | `service/logs.py`: JSON logs, `x-request-id` on every line and response | Matches API logs to Langfuse traces |
| Safe defaults | `Settings.problems()`: `APP_ENV=prod` refuses fake models, SQLite, demo tokens, fail-open guards | Misconfiguration fails at startup, not in front of users |
| Orchestrators can check it | `/healthz` (alive) and `/readyz` (database reachable) | Separate liveness from readiness |
| Isolation | a chat is readable only by its owner (`404` otherwise) | Never leak another user's thread id |
| Runs the same everywhere | `Dockerfile` (non-root, uv, healthcheck), `docker-compose.yml` (API + screen + Postgres) | One image, two commands |

## Try it
```bash
uv run uvicorn harness_demo.service.api:app --port 8000
curl -s localhost:8000/v1/chat -H "Authorization: Bearer dev-mayank" \
     -H "Content-Type: application/json" \
     -d '{"message": "How many days of annual leave?", "stream": false}'
# interactive docs: http://localhost:8000/docs

docker compose up --build          # API :8000, screen :8501, Postgres
```

## Next
Branch 10 maps this design onto AWS.
