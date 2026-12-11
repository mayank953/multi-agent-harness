"""The CreateHQ Assistant on AWS: one CDK stack, read top to bottom.

    network    VPC in 2 AZs: public (load balancers, NAT), app (tasks), data (DB)
    data       Aurora PostgreSQL Serverless v2 (chats + memories), S3 (handbook)
    secrets    RDS-generated DB secret; an app secret a human fills in later
    compute    one image, two ECS Fargate services: the API and the screen
    access     one task role: Bedrock (this model only), read docs, read app secret
    watch      CloudWatch logs, and alarms on API 5xx and p95 latency

Nothing here calls AWS at synth time (no lookups), so the template can be
built and tested offline.
"""
from __future__ import annotations

import pathlib

from aws_cdk import (
    Aws,
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    Token,
)
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_ecs_patterns as patterns
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subs
from constructs import Construct

DB_NAME = "assistant"
DOCS_PREFIX = "docs/"
# Cross-region inference profile ids start with a geography, e.g. "us.".
GEO_PREFIXES = {"us", "us-gov", "eu", "apac", "global"}


def bedrock_arns(model: str) -> list[str]:
    """The Bedrock resources the task may invoke, derived from MODEL.

    A foundation model id ("provider.model") is one ARN in this region. An
    inference profile id ("us.provider.model") routes across regions, so the
    role needs the profile and the model in any region it may route to.
    Any other provider (e.g. anthropic: over the NAT) needs no Bedrock access.
    """
    provider, _, model_id = model.partition(":")
    if provider != "bedrock_converse" or not model_id:
        return []
    arn = f"arn:{Aws.PARTITION}:bedrock"
    geo, _, base = model_id.partition(".")
    if geo in GEO_PREFIXES and base:
        return [f"{arn}:{Aws.REGION}:{Aws.ACCOUNT_ID}:inference-profile/{model_id}",
                f"{arn}:*::foundation-model/{base}"]
    return [f"{arn}:{Aws.REGION}::foundation-model/{model_id}"]


class AssistantStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, repo_root: pathlib.Path,
                 model: str, bedrock_arns: list[str] | None = None,
                 certificate_arn: str | None = None, screen_cidr: str | None = None,
                 alarm_email: str | None = None, p95_latency_seconds: float = 10,
                 start_api: bool = True, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        vpc = self.network()
        db = self.database(vpc)
        docs = self.docs_bucket(repo_root)
        app_secret = self.app_secret()
        role = self.task_role(model, bedrock_arns, docs, app_secret)

        cluster = ecs.Cluster(self, "Cluster", vpc=vpc,
                              container_insights_v2=ecs.ContainerInsights.ENABLED)
        image = ecs.ContainerImage.from_docker_image_asset(self.image(repo_root))
        env = {
            "APP_ENV": "prod", "MODEL": model, "LOG_JSON": "true",
            "MCP_SERVERS": "directory",
            "DOCS_S3_URI": f"s3://{docs.bucket_name}/{DOCS_PREFIX}",
            "AWS_SECRETS_ID": app_secret.secret_arn,
            "DB_HOST": db.cluster_endpoint.hostname,
            "DB_PORT": Token.as_string(db.cluster_endpoint.port),
            "DB_NAME": DB_NAME, "DB_SSLMODE": "require",
        }
        # injected by ECS from the secret RDS generated (read by the execution
        # role at task start); the app builds DATABASE_URL from DB_* parts
        db_secrets = {"DB_USER": ecs.Secret.from_secrets_manager(db.secret, "username"),
                      "DB_PASSWORD": ecs.Secret.from_secrets_manager(db.secret, "password")}

        api = self.api_service(cluster, image, role, env, db_secrets, certificate_arn,
                               tasks=2 if start_api else 0)
        screen = self.screen_service(cluster, image, role, env, db_secrets, vpc, screen_cidr)
        for svc in (api.service, screen.service):
            db.connections.allow_default_port_from(svc, "chats and memories")
            # start tasks once the writer instance exists, not just the cluster
            svc.node.add_dependency(db.node.find_child("writer"))
        self.alarms(api, alarm_email, p95_latency_seconds)

        CfnOutput(self, "DocsBucketName", value=docs.bucket_name)
        CfnOutput(self, "AppSecretName", value=app_secret.secret_name)

    # ------------------------------------------------------------ network
    def network(self) -> ec2.Vpc:
        """Tasks and the database never get public IPs. One NAT gateway lets
        tasks reach model APIs and MCP servers outside AWS (two for HA).
        S3 traffic stays inside AWS through a free gateway endpoint."""
        return ec2.Vpc(
            self, "Vpc", max_azs=2, nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="public", cidr_mask=24,
                                        subnet_type=ec2.SubnetType.PUBLIC),
                ec2.SubnetConfiguration(name="app", cidr_mask=22,
                                        subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
                ec2.SubnetConfiguration(name="data", cidr_mask=24,
                                        subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            ],
            gateway_endpoints={"S3": ec2.GatewayVpcEndpointOptions(
                service=ec2.GatewayVpcEndpointAwsService.S3)},
        )

    # ------------------------------------------------------------ data
    def database(self, vpc: ec2.Vpc) -> rds.DatabaseCluster:
        """Aurora PostgreSQL Serverless v2: scales capacity with load, so a
        quiet assistant costs little. RDS generates the password into a
        secret; nobody types it. Snapshot on delete, protected from deletion."""
        return rds.DatabaseCluster(
            self, "Db",
            engine=rds.DatabaseClusterEngine.aurora_postgres(
                version=rds.AuroraPostgresEngineVersion.VER_16_8),
            writer=rds.ClusterInstance.serverless_v2("writer"),
            serverless_v2_min_capacity=0.5, serverless_v2_max_capacity=4,
            credentials=rds.Credentials.from_generated_secret("assistant"),
            default_database_name=DB_NAME,
            vpc=vpc, vpc_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            storage_encrypted=True,
            backup=rds.BackupProps(retention=Duration.days(7)),
            deletion_protection=True,
            removal_policy=RemovalPolicy.SNAPSHOT,
        )

    def docs_bucket(self, repo_root: pathlib.Path) -> s3.Bucket:
        """The handbook lives in S3 so docs can change without a new image.
        Private, encrypted, TLS-only, versioned (an edit can be rolled back)."""
        bucket = s3.Bucket(
            self, "Docs", block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
            versioned=True, removal_policy=RemovalPolicy.RETAIN)
        s3deploy.BucketDeployment(
            self, "DocsUpload", destination_bucket=bucket,
            destination_key_prefix=DOCS_PREFIX,
            sources=[s3deploy.Source.asset(str(repo_root / "data" / "docs"))])
        return bucket

    def app_secret(self) -> secretsmanager.Secret:
        """Model keys, LANGFUSE_* and API_TOKENS, as one JSON object. Created
        as {} so no value is ever in code or the template; a human sets it
        after the first deploy. The app loads it at startup (AWS_SECRETS_ID)."""
        return secretsmanager.Secret(
            self, "AppSecret", secret_object_value={},
            description="CreateHQ Assistant app settings: JSON object of env vars")

    # ------------------------------------------------------------ access
    def task_role(self, model: str, arns: list[str] | None, docs: s3.Bucket,
                  app_secret: secretsmanager.Secret) -> iam.Role:
        """What the running code may do, and nothing more: invoke this model,
        read the handbook, read the app secret. (Pulling the image, writing
        logs and reading the DB secret belong to the execution role.)"""
        role = iam.Role(self, "TaskRole",
                        assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
                        description="CreateHQ Assistant tasks: Bedrock, docs, app secret")
        if resources := arns or bedrock_arns(model):
            role.add_to_policy(iam.PolicyStatement(
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=resources))
        docs.grant_read(role)
        app_secret.grant_read(role)
        return role

    # ------------------------------------------------------------ compute
    def image(self, repo_root: pathlib.Path) -> ecr_assets.DockerImageAsset:
        """The repo's Dockerfile, built once for both services (ARM: Graviton)."""
        return ecr_assets.DockerImageAsset(
            self, "Image", directory=str(repo_root),
            platform=ecr_assets.Platform.LINUX_ARM64,
            exclude=["infra", "**/cdk.out", "**/.venv", ".git"])

    def task(self, name: str, image, role, env, secrets, *, port: int,
             cpu: int, memory: int, command: list[str] | None = None):
        task = ecs.FargateTaskDefinition(
            self, f"{name}Task", cpu=cpu, memory_limit_mib=memory, task_role=role,
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.ARM64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX))
        log_group = logs.LogGroup(self, f"{name}Logs",
                                  retention=logs.RetentionDays.ONE_MONTH)
        task.add_container(
            name.lower(), image=image, command=command, environment=env,
            secrets=secrets, port_mappings=[ecs.PortMapping(container_port=port)],
            logging=ecs.LogDrivers.aws_logs(stream_prefix=name.lower(),
                                            log_group=log_group))
        return task

    def api_service(self, cluster, image, role, env, secrets, certificate_arn, tasks):
        """The API behind a public load balancer, at least 2 tasks in 2 AZs.
        HTTPS when a certificate is given; without one it is HTTP only, which
        exposes bearer tokens: fine for a first test, not for real users.
        tasks=0 on the first deploy: with APP_ENV=prod the API refuses to start
        until a human has put API_TOKENS into the app secret."""
        https = dict(certificate=acm.Certificate.from_certificate_arn(
            self, "Cert", certificate_arn), redirect_http=True,
            protocol=elbv2.ApplicationProtocol.HTTPS) if certificate_arn else {}
        api = patterns.ApplicationLoadBalancedFargateService(
            self, "Api", cluster=cluster, desired_count=max(tasks, 1),
            task_definition=self.task("Api", image, role, env, secrets,
                                      port=8000, cpu=1024, memory=2048),
            public_load_balancer=True,
            task_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            idle_timeout=Duration.seconds(300),       # long streamed answers
            health_check_grace_period=Duration.seconds(90),
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            min_healthy_percent=100, **https)
        api.target_group.configure_health_check(path="/healthz", healthy_http_codes="200")
        if tasks == 0:   # the pattern insists on >= 1; CloudFormation allows 0
            api.service.node.default_child.add_property_override("DesiredCount", 0)
        scaling = api.service.auto_scale_task_count(min_capacity=tasks, max_capacity=10)
        scaling.scale_on_cpu_utilization("Cpu", target_utilization_percent=60)
        scaling.scale_on_request_count("Requests", requests_per_target=100,
                                       target_group=api.target_group)
        return api

    def screen_service(self, cluster, image, role, env, secrets, vpc, screen_cidr):
        """The Streamlit screen. It has a "Signed in as" picker and no login,
        so it is never open to the internet: an internal load balancer reached
        from inside the VPC (VPN, bastion), or, with screen_cidr, a public one
        that admits only that network. Put a real login in front before more."""
        screen = patterns.ApplicationLoadBalancedFargateService(
            self, "Screen", cluster=cluster, desired_count=1,
            task_definition=self.task(
                "Screen", image, role, env, secrets, port=8501, cpu=512, memory=1024,
                command=["streamlit", "run", "app.py", "--server.address=0.0.0.0",
                         "--server.port=8501", "--server.headless=true"]),
            public_load_balancer=bool(screen_cidr), open_listener=False,
            task_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            idle_timeout=Duration.seconds(300), min_healthy_percent=100,
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True))
        peer = ec2.Peer.ipv4(screen_cidr or vpc.vpc_cidr_block)
        screen.load_balancer.connections.allow_from(peer, ec2.Port.tcp(80), "screen users")
        screen.target_group.configure_health_check(path="/_stcore/health")
        # a Streamlit session is a websocket to one task: keep users on it
        screen.target_group.enable_cookie_stickiness(Duration.hours(8))
        screen.service.auto_scale_task_count(min_capacity=1, max_capacity=3) \
            .scale_on_cpu_utilization("Cpu", target_utilization_percent=60)
        return screen

    # ------------------------------------------------------------ watch
    def alarms(self, api, alarm_email: str | None, p95_seconds: float) -> None:
        """Page a human when users see errors or slow answers. Thresholds are
        starting points: tune them from real traffic."""
        topic = sns.Topic(self, "Alarms", display_name="CreateHQ Assistant alarms")
        if alarm_email:
            topic.add_subscription(subs.EmailSubscription(alarm_email))
        lb, tg = api.load_balancer.metrics, api.target_group.metrics
        five_min = Duration.minutes(5)
        errors = cw.MathExpression(
            expression="target + lb", period=five_min, label="API 5xx",
            using_metrics={
                "target": tg.http_code_target(elbv2.HttpCodeTarget.TARGET_5XX_COUNT,
                                              period=five_min),
                "lb": lb.http_code_elb(elbv2.HttpCodeElb.ELB_5XX_COUNT,
                                       period=five_min)})
        for alarm in (
            errors.create_alarm(
                self, "Api5xx", threshold=5, evaluation_periods=1,
                alarm_description="API returned 5xx responses (target or load balancer)",
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                treat_missing_data=cw.TreatMissingData.NOT_BREACHING),
            tg.target_response_time(statistic="p95", period=five_min).create_alarm(
                self, "ApiLatencyP95", threshold=p95_seconds, evaluation_periods=3,
                alarm_description=f"API p95 time to first byte above {p95_seconds:g}s",
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cw.TreatMissingData.NOT_BREACHING),
        ):
            alarm.add_alarm_action(cw_actions.SnsAction(topic))
