"""CDK entry point: one stack, every setting from CDK context (-c name=value).

    cdk synth -c model=bedrock_converse:<Bedrock model or inference profile id>

Optional context: bedrock_arns (comma-separated, overrides the derived ARNs),
certificate_arn (HTTPS on the API), screen_cidr (open the screen to one
network), alarm_email, p95_latency_seconds, start_api (false on the first
deploy: no API tasks until the app secret is filled in). See docs/AWS.md.
"""
from __future__ import annotations

import pathlib

import aws_cdk as cdk

from assistant_stack import AssistantStack

REPO = pathlib.Path(__file__).resolve().parents[1]

app = cdk.App()
ctx = app.node.try_get_context
if not ctx("model"):
    raise SystemExit("Pass the model: cdk synth -c model=bedrock_converse:<model id>")
AssistantStack(
    app, "CreateHQAssistant",
    repo_root=REPO,
    model=ctx("model"),
    bedrock_arns=[a for a in (ctx("bedrock_arns") or "").split(",") if a],
    certificate_arn=ctx("certificate_arn") or None,
    screen_cidr=ctx("screen_cidr") or None,
    alarm_email=ctx("alarm_email") or None,
    p95_latency_seconds=float(ctx("p95_latency_seconds") or 10),
    start_api=str(ctx("start_api") if ctx("start_api") is not None else "true").lower() != "false",
    description="CreateHQ Assistant: API + screen on ECS Fargate, Aurora, S3, Bedrock",
)
app.synth()
