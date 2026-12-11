"""The stack, checked offline: synthesize the template and assert on it.
No AWS account, credentials or network needed (Node runs the CDK library)."""
from __future__ import annotations

import pathlib

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from assistant_stack import AssistantStack, bedrock_arns

REPO = pathlib.Path(__file__).resolve().parents[2]
MODEL = "bedrock_converse:us.anthropic.example-model-v1:0"


def synth(**kw) -> Template:
    app = cdk.App()
    stack = AssistantStack(app, "Test", repo_root=REPO, **{"model": MODEL, **kw})
    return Template.from_stack(stack)


@pytest.fixture(scope="module")
def template() -> Template:
    return synth()


def test_the_main_resources_exist(template):
    template.resource_count_is("AWS::RDS::DBCluster", 1)
    template.has_resource_properties("AWS::RDS::DBCluster", {
        "Engine": "aurora-postgresql", "StorageEncrypted": True,
        "DatabaseName": "assistant", "ServerlessV2ScalingConfiguration": Match.any_value()})
    template.has_resource_properties("AWS::RDS::DBInstance", {
        "DBInstanceClass": "db.serverless", "PubliclyAccessible": False})
    template.resource_count_is("AWS::ECS::Service", 2)
    template.all_resources_properties("AWS::ECS::Service", {"LaunchType": "FARGATE"})
    template.resource_count_is("AWS::ElasticLoadBalancingV2::LoadBalancer", 2)
    template.resource_count_is("AWS::S3::Bucket", 1)
    template.resource_count_is("Custom::CDKBucketDeployment", 1)
    template.resource_count_is("AWS::SecretsManager::Secret", 2)    # DB + app
    template.resource_count_is("AWS::CloudWatch::Alarm", 2)
    template.resource_count_is("AWS::EC2::NatGateway", 1)


def test_the_app_secret_holds_no_values(template):
    template.has_resource_properties("AWS::SecretsManager::Secret", {"SecretString": "{}"})


def test_api_is_public_and_the_screen_is_not(template):
    lbs = template.find_resources("AWS::ElasticLoadBalancingV2::LoadBalancer")
    schemes = {k[:3]: r["Properties"]["Scheme"] for k, r in lbs.items()}
    assert schemes == {"Api": "internet-facing", "Scr": "internal"}
    template.has_resource_properties("AWS::ElasticLoadBalancingV2::TargetGroup",
                                     {"HealthCheckPath": "/healthz", "Port": 80})
    template.has_resource_properties("AWS::ElasticLoadBalancingV2::TargetGroup",
                                     {"HealthCheckPath": "/_stcore/health"})


def test_containers_get_prod_settings_and_db_secrets(template):
    defs = template.find_resources("AWS::ECS::TaskDefinition")
    assert len(defs) == 2
    for task in defs.values():
        c = task["Properties"]["ContainerDefinitions"][0]
        env = {e["Name"]: e["Value"] for e in c["Environment"]}
        assert env["APP_ENV"] == "prod" and env["LOG_JSON"] == "true"
        assert env["MODEL"] == MODEL and env["DB_NAME"] == "assistant"
        assert {"DOCS_S3_URI", "AWS_SECRETS_ID", "DB_HOST", "DB_PORT"} <= set(env)
        assert {s["Name"] for s in c["Secrets"]} == {"DB_USER", "DB_PASSWORD"}
        assert "DATABASE_URL" not in env and "DB_PASSWORD" not in env
        assert task["Properties"]["RuntimePlatform"]["CpuArchitecture"] == "ARM64"


def task_role_statements(template: Template) -> list[dict]:
    roles = template.find_resources("AWS::IAM::Role", {"Properties": {
        "Description": Match.string_like_regexp("CreateHQ Assistant tasks")}})
    assert len(roles) == 1
    (role_id,) = roles
    policies = template.find_resources("AWS::IAM::Policy", {"Properties": {
        "Roles": [{"Ref": role_id}]}})
    return [s for p in policies.values()
            for s in p["Properties"]["PolicyDocument"]["Statement"]]


def actions(statements) -> set[str]:
    return {a for s in statements for a in
            (s["Action"] if isinstance(s["Action"], list) else [s["Action"]])}


def test_task_role_is_least_privilege(template):
    statements = task_role_statements(template)
    found = actions(statements)
    assert {a.split(":")[0] for a in found} == {"bedrock", "s3", "secretsmanager"}
    assert {"bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream",
            "s3:GetObject*", "s3:List*", "secretsmanager:GetSecretValue"} <= found
    assert not any(a.startswith("s3:Put") or a.startswith("s3:Delete") for a in found)
    assert all(s["Resource"] != "*" for s in statements)
    # both services run as this one role
    for task in template.find_resources("AWS::ECS::TaskDefinition").values():
        assert "TaskRole" in task["Properties"]["TaskRoleArn"]["Fn::GetAtt"][0]


def test_bedrock_is_scoped_to_the_configured_model():
    assert bedrock_arns("anthropic:claude-haiku-5-5") == []
    profile = bedrock_arns(MODEL)
    assert len(profile) == 2 and "inference-profile/us.anthropic.example" in profile[0]
    assert profile[1].endswith("foundation-model/anthropic.example-model-v1:0")
    (one,) = bedrock_arns("bedrock_converse:anthropic.example-model-v1:0")
    assert "inference-profile" not in one


def test_a_non_bedrock_model_gets_no_bedrock_access():
    found = actions(task_role_statements(synth(model="anthropic:claude-haiku-5-5")))
    assert not any(a.startswith("bedrock:") for a in found)


def test_api_autoscales_on_cpu_and_requests(template):
    template.has_resource_properties("AWS::ApplicationAutoScaling::ScalableTarget",
                                     {"MinCapacity": 2, "MaxCapacity": 10})
    metrics = [p["Properties"]["TargetTrackingScalingPolicyConfiguration"]
               ["PredefinedMetricSpecification"]["PredefinedMetricType"]
               for p in template.find_resources(
                   "AWS::ApplicationAutoScaling::ScalingPolicy").values()]
    assert {"ECSServiceAverageCPUUtilization", "ALBRequestCountPerTarget"} <= set(metrics)


def test_alarms_watch_5xx_and_p95_latency(template):
    template.has_resource_properties("AWS::CloudWatch::Alarm", {
        "ExtendedStatistic": "p95", "MetricName": "TargetResponseTime", "Threshold": 10})
    template.has_resource_properties("AWS::CloudWatch::Alarm", {
        "Metrics": Match.array_with([Match.object_like({"Expression": "target + lb"})])})


def test_https_and_an_open_screen_are_opt_in():
    t = synth(certificate_arn="arn:aws:acm:us-east-1:111111111111:certificate/example",
              screen_cidr="203.0.113.0/24")
    t.has_resource_properties("AWS::ElasticLoadBalancingV2::Listener",
                              {"Protocol": "HTTPS", "Port": 443})
    lbs = t.find_resources("AWS::ElasticLoadBalancingV2::LoadBalancer")
    assert {r["Properties"]["Scheme"] for r in lbs.values()} == {"internet-facing"}
    t.has_resource_properties("AWS::EC2::SecurityGroup", {"SecurityGroupIngress": [
        Match.object_like({"CidrIp": "203.0.113.0/24", "FromPort": 80})]})


def test_first_deploy_can_hold_the_api_until_the_secret_is_set():
    t = synth(start_api=False)
    counts = sorted(r["Properties"]["DesiredCount"]
                    for r in t.find_resources("AWS::ECS::Service").values())
    assert counts == [0, 1]                               # API 0, screen 1
    t.has_resource_properties("AWS::ApplicationAutoScaling::ScalableTarget",
                              {"MinCapacity": 0, "MaxCapacity": 10})


def test_services_wait_for_the_database_writer(template):
    services = template.find_resources("AWS::ECS::Service")
    for svc in services.values():
        assert any(d.startswith("Dbwriter") for d in svc["DependsOn"])
