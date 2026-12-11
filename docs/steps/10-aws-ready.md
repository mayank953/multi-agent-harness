# 10 · AWS-ready

**Where it fits:** the same design as branch 09, mapped onto one cloud. The app gains three small adapters (Bedrock, S3, Secrets Manager) and a shared rate limiter; the AWS resources are written as code in `infra/`. **Nothing is deployed**: everything here is checked offline. The full design, assumptions, cost drivers and security are in [`docs/AWS.md`](../AWS.md).

## The shape
```mermaid
flowchart LR
    U["Users / other apps"] -->|HTTPS| ALB["Load balancer"]
    ALB --> API["API on ECS Fargate"]
    API --> BR["Bedrock"]
    API --> S3[("S3: handbook")]
    API --> SM["Secrets Manager"]
    API --> PG[("Aurora PostgreSQL")]
    API -.-> R[("Redis: shared rate limits")]
    API -.-> CW["CloudWatch logs + alarms"]
```

## What's added, and why
| Concern | Added | Design choice |
|---|---|---|
| A model inside the AWS account | `MODEL=bedrock_converse:<id>` in `models.py` | Same `init_chat_model` Strategy; Bedrock signs with the task's IAM role, so `PROVIDERS` allows a provider with no key |
| Docs that change without a new image | `docs_source.py`: `load_docs()` from `data/docs` or `DOCS_S3_URI` | One function, two sources; a short in-memory cache; stale copy if S3 fails; `search_docs` and the role filter unchanged |
| Database credentials nobody types | `config.py` builds `DATABASE_URL` from `DB_*` parts | ECS injects the RDS-generated password as its own variable; the URL is assembled and URL-encoded in one place |
| Keys out of images and files | `config.load_aws_secrets()` at startup | One JSON secret → env vars that aren't set yet; `config.py` is still the only module that reads the environment |
| Rate limits with many containers | `RedisTokenBucket` behind the existing `RateLimiter`, chosen by `REDIS_URL` | An atomic Lua script on Redis's clock; falls back to the local bucket if Redis is down |
| The infrastructure itself | `infra/`: one CDK stack (VPC, Aurora Serverless v2, S3, Secrets Manager, two Fargate services, load balancers, IAM, alarms) | Its own `pyproject.toml`: the app never depends on CDK. Tests assert on the synthesized template |
| Optional installs | extras `aws` (langchain-aws, boto3) and `redis` | The base install and CI stay small; a clear error says which extra is missing |

## Try it (offline)
```bash
uv sync --extra aws --extra redis
uv run pytest -q tests/test_aws.py     # Bedrock, S3, DB settings, secrets, Redis: all stubbed

cd infra && uv sync
uv run pytest -q                       # synthesizes the stack and checks it (needs Node.js)
npx aws-cdk synth -c model=bedrock_converse:<model or inference profile id>
```
Look at:
- `infra/assistant_stack.py`: read it top to bottom; each method is one part of the picture.
- `infra/tests/test_stack.py`: the task role may only touch Bedrock, the docs bucket and the app secret.
- `infra/cdk.out/CreateHQAssistant.template.json` after `synth`: what CloudFormation would create.

## New settings
| Variable | Meaning |
|---|---|
| `DOCS_S3_URI`, `DOCS_CACHE_SECONDS` | handbook from S3, and how long a listing is reused |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSLMODE` | Postgres from parts, used when `DATABASE_URL` is empty |
| `AWS_SECRETS_ID` | a Secrets Manager secret (JSON) loaded into unset env vars at startup |
| `REDIS_URL` | shared rate-limit buckets |

## Deploying (not done)
Bootstrap, deploy with `-c start_api=false`, fill in the app secret, deploy again, smoke-test, run the evals: the steps are listed in [`docs/AWS.md`](../AWS.md#deploying-it-later-not-done). None of them has been run.
