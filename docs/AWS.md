# The CreateHQ Assistant on AWS

**Status: designed, coded and checked offline. Not deployed.** The app code runs the same on a laptop and on AWS; the infrastructure is AWS CDK (Python) in [`infra/`](../infra), and its tests assert on the synthesized CloudFormation template with no AWS account. Nothing in this repository has been deployed, and no cost or performance figure below was measured.

## The architecture

```mermaid
flowchart LR
    U["Employees and other apps"] -->|HTTPS| ALB["Public load balancer"]
    OPS["People on the company network"] --> ILB["Internal load balancer"]

    subgraph VPC["VPC in 2 Availability Zones"]
        subgraph APP["Private app subnets"]
            API["API tasks: ECS Fargate, 2 to 10"]
            WEB["Screen tasks: Streamlit, 1 to 3"]
        end
        subgraph DATA["Isolated data subnets"]
            DB[("Aurora PostgreSQL Serverless v2")]
        end
        NAT["NAT gateway"]
    end

    ALB --> API
    ILB --> WEB
    API --> DB
    WEB --> DB
    API --> BR["Amazon Bedrock"]
    API --> S3[("S3: handbook docs")]
    API --> SM["Secrets Manager"]
    API -.-> CW["CloudWatch: logs, alarms"]
    API --> NAT
    NAT --> EXT["Other model APIs, MCP servers, Langfuse"]
    CW -.-> SNS["SNS: alarm emails"]
```

The screen talks to the same services as the API (Bedrock, S3, Secrets Manager); those arrows are left out to keep the picture readable.

One request: the load balancer checks `/healthz` and sends the call to an API task in a private subnet. The task checks the bearer token and the user's rate limit, runs the agent, which calls the model on Bedrock and its tools (handbook search reads S3, the directory MCP server runs inside the task), stores the chat in Aurora and logs one JSON line per event to CloudWatch.

## Each local piece and its AWS service

| On a laptop (branches 01–09) | On AWS (branch 10) | How the app finds it |
|---|---|---|
| SQLite files (`DB_PATH`) | **Aurora PostgreSQL Serverless v2** | `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` → `DATABASE_URL` built in `config.py` |
| `data/docs/*.md` | **S3** bucket, prefix `docs/` | `DOCS_S3_URI` → `docs_source.load_docs` |
| `.env` file with keys | **Secrets Manager**: an app secret (JSON) + the database secret RDS generates | `AWS_SECRETS_ID` → `config.load_aws_secrets` at startup; DB fields injected by ECS |
| `uvicorn` / `streamlit` process | **ECS Fargate**: two services from one image, behind load balancers | same `Dockerfile`, two commands |
| Logs in the terminal | **CloudWatch Logs** (JSON lines with request ids), **CloudWatch alarms** → SNS | `LOG_JSON=true` |
| In-memory rate limit | **ElastiCache for Redis** (not in this stack yet) | `REDIS_URL` → `RedisTokenBucket` |
| Anthropic / OpenAI APIs | **Amazon Bedrock**, or keep the provider and reach it through the NAT gateway | `MODEL=bedrock_converse:<id>`, or `MODEL=anthropic:…` with the key in the app secret |
| `docker compose` network | **VPC**: public, private app and isolated data subnets in 2 AZs | – |
| `/healthz`, `/readyz` | load balancer health checks, ECS deployment circuit breaker | – |

The app never names AWS outside three small adapters (`models.py` for Bedrock, `docs_source.py` for S3, `config.load_aws_secrets` for Secrets Manager), each behind something that already existed. That is why every test still runs offline.

## What the stack creates

| Piece | Choice | Why |
|---|---|---|
| Network | VPC, 2 AZs; public subnets (load balancers, NAT), private app subnets (tasks), isolated data subnets (database); one NAT gateway; S3 gateway endpoint | Nothing but the load balancers is reachable from the internet. The NAT lets tasks call model APIs and MCP servers outside AWS |
| Database | Aurora PostgreSQL Serverless v2, 0.5–4 capacity units, one writer, encrypted, 7-day backups, snapshot on delete, deletion protection | Chats and memories need a shared database once there is more than one task; capacity follows load |
| Docs | S3 bucket: private, encrypted, TLS only, versioned; `data/docs` uploaded at deploy | Policy docs change without a new image; old versions can be restored |
| Secrets | RDS-generated database secret; an app secret created as `{}` | No key is written in code, in the template or in the image |
| API | Fargate service, 1 vCPU / 2 GB per task, ARM, 2–10 tasks; public load balancer, health check `/healthz`; scales on CPU (60%) and requests per task; rolls back a failing deployment | Two tasks in two AZs: one keeps serving if a zone goes down (but see the NAT note under Assumptions) |
| Screen | Fargate service, 0.5 vCPU / 1 GB, 1–3 tasks; **internal** load balancer, health check `/_stcore/health`, sticky sessions | It has a "Signed in as" picker and no login, so it is not on the internet (see Security) |
| Permissions | one task role for both services | see Security |
| Watching | CloudWatch log group per service (30 days), Container Insights, alarms on API 5xx and p95 latency → SNS topic | Someone hears about errors before users report them |

Settings come from CDK context (`-c name=value`): `model` (required), `bedrock_arns` (comma-separated ARNs, overrides the ones derived from `model`), `certificate_arn`, `screen_cidr`, `alarm_email`, `p95_latency_seconds`, `start_api` (`false` on the first deploy, see below).

## Assumptions

These are design assumptions, not measurements. Change the numbers in `infra/assistant_stack.py` when real traffic says otherwise.

- **Users:** one company's employees, signed in with API tokens. Peak traffic is tens of chats at the same time, not thousands.
- **Work per request:** most time is spent waiting on the model, so tasks are I/O bound; CPU and requests per task are the scaling signals.
- **Data:** chats and memories are text; the handbook is a few markdown files (kilobytes). Aurora's smallest capacity is enough to start.
- **Region:** the chosen Bedrock model (or inference profile) is enabled in the region the stack is deployed to.
- **Starting thresholds:** 5 or more 5xx in 5 minutes; p95 time to first byte above 10 s for 15 minutes; 100 requests per task per minute before adding tasks.
- **Single NAT gateway and single database writer:** cheaper; a zone failure can cut egress for the tasks in the other zone, and a writer failover is slower without a reader. For higher availability use two NAT gateways and add an Aurora reader.
- **Rate limits are per task** until `REDIS_URL` points at a shared Redis. With 2 tasks a user can get up to twice `RATE_LIMIT_PER_MIN`.

## What drives the cost

No prices are quoted here: they vary by region and change over time. Use the AWS Pricing Calculator with your own traffic. These are the drivers, roughly in the order they tend to matter for an assistant:

1. **Model tokens** (Bedrock or another provider): every turn, plus guardrail checks, memory extraction, tool selection and summarization calls. The biggest lever: smaller models for `DECISION_MODEL`, `MEMORY_MODEL`, `SMALL_MODEL`; fewer tool calls; shorter prompts.
2. **Fargate:** vCPU and memory per task × hours × task count. Minimum task counts run all day.
3. **Aurora Serverless v2:** capacity units per hour (the minimum is always billed), storage and I/O, backups beyond the free retention.
4. **NAT gateway:** per hour, and per GB processed. Traffic to S3 skips it (gateway endpoint); Bedrock and Secrets Manager traffic goes through it unless you add interface endpoints, which have their own hourly charge.
5. **Load balancers:** two, each billed per hour and by capacity units used.
6. **CloudWatch:** log ingestion and storage, Container Insights metrics, alarms.
7. **Secrets Manager:** per secret per month and per API call (the app reads its secret once at startup).
8. **S3 and data transfer out:** small for a text handbook and JSON answers.

## Security

- **Least privilege.** The *task role* (what the code can do) allows only: `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the configured model or inference profile; read (get and list) on the docs bucket; `GetSecretValue` on the app secret. The *execution role* (what ECS does to start a task) pulls the image, writes logs and reads the database secret to inject `DB_USER` and `DB_PASSWORD`. The tests in `infra/tests` fail if the task role gains anything else.
- **Private by default.** Tasks and the database have no public IPs. The database accepts connections only from the two services' security groups. Only the API load balancer is internet-facing.
- **Secrets.** No key is in the code, the template, the image (`.dockerignore` excludes `.env`) or a plain environment variable in the task definition. The database password is generated by RDS and never seen by a person. The app secret is created empty and filled in by a human.
- **The screen.** Streamlit has no login here: anyone who reaches it can pick a user. It sits behind an internal load balancer (reachable from inside the VPC: VPN, Direct Connect, a bastion). `screen_cidr` opens it to one network only. Before giving it to everyone, put a real login in front (for example load balancer authentication with Amazon Cognito or your company's OIDC provider).
- **In transit.** Pass `certificate_arn` (ACM) to serve the API over HTTPS with HTTP redirected. **Without a certificate the API is HTTP only, which exposes bearer tokens**: use that only for a first private test. The app connects to Aurora with `sslmode=require`; S3 refuses non-TLS requests.
- **At rest.** Aurora storage, S3 objects and secrets are encrypted.
- **Safe startup.** `APP_ENV=prod` makes the API refuse to start with a fake model, SQLite, demo tokens or fail-open guardrails. Until someone puts `API_TOKENS` into the app secret, the API tasks fail their start on purpose; that is why the first deploy runs with `-c start_api=false`.
- **Not in this stack:** AWS WAF on the API load balancer, load balancer access logs, VPC flow logs, VPC interface endpoints for Bedrock and Secrets Manager, KMS customer-managed keys. Each is a reasonable next step.

## How the app changed for AWS

| File | Change |
|---|---|
| `models.py` | `MODEL=bedrock_converse:<model id>` through `init_chat_model`; a provider may have no key (`PROVIDERS[...] = None`); a clear error if the `aws` extra is missing |
| `docs_source.py` | `load_docs()` returns `(name, text)` pairs from `data/docs` or `DOCS_S3_URI`, cached for `DOCS_CACHE_SECONDS`, served stale if S3 fails; `search_docs` and its role filter are unchanged |
| `config.py` | `DATABASE_URL` built from `DB_*` parts (password URL-encoded); `load_aws_secrets()` copies the JSON app secret into unset env vars at startup; still the only module that reads the environment |
| `service/ratelimit.py` | `RedisTokenBucket` (one atomic Lua script, Redis clock, local fallback) behind the same `RateLimiter` interface, chosen by `REDIS_URL` |
| `pyproject.toml`, `Dockerfile` | optional extras `aws` (langchain-aws, boto3) and `redis`; the image installs both |

## Deploying it later (NOT DONE)

None of these steps has been run. They are the order you would follow with an AWS account.

1. **Prerequisites (not done):** an AWS account and credentials for a deploy role; Docker running (the image is built for ARM); Node.js; access to the chosen model enabled in the Bedrock console for your region.
2. **Bootstrap the account and region once (not done):**
   ```bash
   cd infra && uv sync
   npx aws-cdk bootstrap
   ```
3. **Check, then deploy with the API held at 0 tasks (not done).** The API would refuse to start until its secret has `API_TOKENS`, so the first deploy creates everything but runs no API tasks:
   ```bash
   uv run pytest -q
   npx aws-cdk diff   -c model=bedrock_converse:<model or inference profile id>
   npx aws-cdk deploy -c model=bedrock_converse:<model or inference profile id> \
       -c certificate_arn=<ACM certificate ARN> -c alarm_email=<on-call address> \
       -c start_api=false
   ```
4. **Set the app secret (not done).** Write a JSON object of env vars to a local file outside the repo, e.g. `{"API_TOKENS": "<token>:mayank,<token>:alex", "LANGFUSE_PUBLIC_KEY": "...", "LANGFUSE_SECRET_KEY": "..."}`, then:
   ```bash
   aws secretsmanager put-secret-value --secret-id <AppSecretName output> \
       --secret-string file://app-secret.json
   ```
   Then deploy again with the same options but without `-c start_api=false`: the API starts 2 tasks. CDK will not overwrite the secret's values on later deploys as long as its definition in the stack is unchanged.
5. **Upload docs (not done).** The deploy copies `data/docs` to the bucket. To change a doc later without a deploy: `aws s3 sync data/docs s3://<DocsBucketName output>/docs/`. Tasks see it within `DOCS_CACHE_SECONDS`.
6. **Smoke-test the API (not done):** `curl https://<api domain>/readyz`, then one chat with a real token (the `curl` in [the branch 09 guide](steps/09-advanced-harness.md)).
7. **Run the evals against the deployed setup (not done).** The eval runner calls the agent in-process today. Run it from a machine with AWS credentials and the same settings (`MODEL=bedrock_converse:<id> uv run python -m harness_demo.evals`), or add a runner that sends the golden set to the API over HTTP. Watch the 5xx and latency alarms while it runs.
8. **Shared rate limits (not done):** add ElastiCache for Redis in the data subnets, allow the API security group to reach it, and set `REDIS_URL=rediss://<endpoint>:6379`.

To remove the stack later, turn off deletion protection on the database first; the database leaves a final snapshot, and the docs bucket and log groups are kept.

## Known limits

- First start on an empty database: every task runs the LangGraph Postgres migrations (`setup()`); if two collide, ECS restarts the loser and it succeeds next time. For real use, run the migrations once as a one-off task before starting the services.
- The MCP servers `tavily`, `time` and `fetch` are off on AWS (`MCP_SERVERS=directory`). Turning them on needs their keys in the app secret and egress through the NAT.
- The screen keeps per-browser state in the task that served it, hence sticky sessions.
