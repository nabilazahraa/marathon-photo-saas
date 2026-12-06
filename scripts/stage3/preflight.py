"""Focused Stage 3 AWS metadata inventory. No mutation or secret/item/object reads."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT = "089296488629"
REGION = "us-east-1"
ALLOWED = {
    ("sts", "get-caller-identity"),
    ("cloudformation", "describe-stacks"),
    ("cloudformation", "get-template"),
    ("ecs", "describe-services"),
    ("ecs", "describe-task-definition"),
    ("lambda", "get-function-configuration"),
    ("lambda", "get-function-concurrency"),
    ("lambda", "list-event-source-mappings"),
    ("events", "describe-rule"),
    ("events", "list-targets-by-rule"),
    ("iam", "get-policy"),
    ("iam", "get-policy-version"),
    ("rds", "describe-db-instances"),
    ("rds", "describe-db-snapshots"),
    ("service-quotas", "list-service-quotas"),
    ("sqs", "get-queue-attributes"),
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--aws-exe", default=r"E:\marathon\aws.exe")
    p.add_argument("--profile", default="marathon-dev")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / ".storage") or out.exists():
        raise SystemExit("new_workspace_storage_output_required")
    if any(k.startswith("AWS_ENDPOINT_URL") and v for k, v in os.environ.items()):
        raise SystemExit("endpoint_override_rejected")
    out.mkdir(parents=True)
    failures = []

    def call(label: str, service: str, operation: str, *params: str):
        if (service, operation) not in ALLOWED:
            raise ValueError("read_only_allowlist_required")
        result = subprocess.run(
            [
                args.aws_exe,
                service,
                operation,
                *params,
                "--profile",
                args.profile,
                "--region",
                REGION,
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "20",
            ],
            capture_output=True,
            text=True,
            env=dict(os.environ, AWS_MAX_ATTEMPTS="1", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off"),
        )
        if result.returncode:
            code = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            failures.append(
                {"label": label, "code": code.group(1) if code else "cli_or_session_unavailable"}
            )
            return None
        value = json.loads(result.stdout) if result.stdout.strip() else {}
        (out / (label + ".json")).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        return value

    identity = call("identity", "sts", "get-caller-identity", "--query", "{Account:Account}")
    if identity != {"Account": ACCOUNT}:
        print(
            json.dumps(
                {
                    "preflight_stopped": True,
                    "label": "session_or_account_unverified",
                    "failures": failures,
                }
            )
        )
        return 1
    for stack in [
        "MarathonPhotoDevDatabase",
        "MarathonPhotoDevProcessing",
        "MarathonPhotoDevHostedRuntime",
        "MarathonPhotoDevSecurityFoundation",
    ]:
        label = "security-foundation" if stack.endswith("SecurityFoundation") else stack
        call(
            label + "-state",
            "cloudformation",
            "describe-stacks",
            "--stack-name",
            stack,
            "--query",
            "Stacks[0].{StackId:StackId,Status:StackStatus,RoleARN:RoleARN,Parameters:Parameters,Outputs:Outputs}",
        )
        call(
            label + "-template",
            "cloudformation",
            "get-template",
            "--stack-name",
            stack,
            "--template-stage",
            "Original",
        )
    services = call(
        "api-service",
        "ecs",
        "describe-services",
        "--cluster",
        "marathon-photo-dev",
        "--services",
        "marathon-photo-dev-api",
        "--query",
        "{Services:services[].{Name:serviceName,TaskDefinition:taskDefinition,Desired:desiredCount,Running:runningCount,Status:status,Network:networkConfiguration,Deployments:deployments[].{Status:status,Rollout:rolloutState,TaskDefinition:taskDefinition}},Failures:failures[].reason}",
    )
    if services:
        for service in services.get("Services", []):
            call(
                "api-task",
                "ecs",
                "describe-task-definition",
                "--task-definition",
                service["TaskDefinition"],
                "--query",
                "taskDefinition.{Arn:taskDefinitionArn,TaskRole:taskRoleArn,ExecutionRole:executionRoleArn,Runtime:runtimePlatform,Containers:containerDefinitions[].{Name:name,Image:image,EnvironmentKeys:environment[].name}}",
            )
    call(
        "initializer-task",
        "ecs",
        "describe-task-definition",
        "--task-definition",
        "marathon-photo-dev-initialize",
        "--query",
        "taskDefinition.{Arn:taskDefinitionArn,TaskRole:taskRoleArn,ExecutionRole:executionRoleArn,Runtime:runtimePlatform,Containers:containerDefinitions[].{Name:name,Image:image,Command:command,EnvironmentKeys:environment[].name}}",
    )
    for suffix in ("worker", "upload-cleanup"):
        function = "marathon-photo-dev-" + suffix
        call(
            suffix + "-configuration",
            "lambda",
            "get-function-configuration",
            "--function-name",
            function,
            "--query",
            "{Arn:FunctionArn,Runtime:Runtime,Handler:Handler,Architectures:Architectures,CodeSha256:CodeSha256,Size:CodeSize,Memory:MemorySize,Timeout:Timeout,Role:Role,State:State,LastUpdateStatus:LastUpdateStatus,Vpc:VpcConfig,Logging:LoggingConfig,EnvironmentKeys:keys(Environment.Variables)}",
        )
        call(
            suffix + "-concurrency",
            "lambda",
            "get-function-concurrency",
            "--function-name",
            function,
        )
    call(
        "worker-mappings",
        "lambda",
        "list-event-source-mappings",
        "--function-name",
        "marathon-photo-dev-worker",
        "--query",
        "EventSourceMappings[].{UUID:UUID,State:State,EventSourceArn:EventSourceArn,BatchSize:BatchSize,FunctionResponseTypes:FunctionResponseTypes,ScalingConfig:ScalingConfig}",
    )
    call("cleanup-rule", "events", "describe-rule", "--name", "marathon-photo-dev-upload-cleanup")
    call(
        "cleanup-targets",
        "events",
        "list-targets-by-rule",
        "--rule",
        "marathon-photo-dev-upload-cleanup",
    )
    arn = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
    policy = call("runtime-boundary", "iam", "get-policy", "--policy-arn", arn)
    if policy:
        call(
            "runtime-boundary-document",
            "iam",
            "get-policy-version",
            "--policy-arn",
            arn,
            "--version-id",
            policy["Policy"]["DefaultVersionId"],
        )
    call(
        "database",
        "rds",
        "describe-db-instances",
        "--db-instance-identifier",
        "marathonphotodev-database-v1",
        "--query",
        "DBInstances[0].{Id:DBInstanceIdentifier,Arn:DBInstanceArn,Status:DBInstanceStatus,Engine:Engine,Version:EngineVersion,Class:DBInstanceClass,Name:DBName,Encrypted:StorageEncrypted,Key:KmsKeyId,Public:PubliclyAccessible,DeletionProtection:DeletionProtection,BackupDays:BackupRetentionPeriod,LatestRestorableTime:LatestRestorableTime,EarliestRestorableTime:EarliestRestorableTime,SubnetGroup:DBSubnetGroup.DBSubnetGroupName,SecurityGroups:VpcSecurityGroups,ParameterGroups:DBParameterGroups,Storage:AllocatedStorage}",
    )
    call(
        "snapshots",
        "rds",
        "describe-db-snapshots",
        "--db-instance-identifier",
        "marathonphotodev-database-v1",
        "--query",
        "DBSnapshots[].{Id:DBSnapshotIdentifier,Arn:DBSnapshotArn,Status:Status,Type:SnapshotType,Created:SnapshotCreateTime,Encrypted:Encrypted,Key:KmsKeyId,Version:EngineVersion,Size:AllocatedStorage}",
    )
    call(
        "rekognition-quotas",
        "service-quotas",
        "list-service-quotas",
        "--service-code",
        "rekognition",
        "--query",
        "Quotas[?contains(QuotaName, 'DetectText')]."
        "{Name:QuotaName,Value:Value,Code:QuotaCode,Unit:Unit}",
    )
    call(
        "processing-queue-attributes",
        "sqs",
        "get-queue-attributes",
        "--queue-url",
        "https://sqs.us-east-1.amazonaws.com/089296488629/marathon-photo-dev-processing",
        "--attribute-names",
        "QueueArn",
        "MessageRetentionPeriod",
        "ApproximateNumberOfMessages",
        "ApproximateNumberOfMessagesNotVisible",
        "ApproximateNumberOfMessagesDelayed",
        "RedrivePolicy",
    )
    report = {
        "utc": dt.datetime.now(dt.UTC).isoformat(),
        "account": ACCOUNT,
        "region": REGION,
        "aws_mutations": False,
        "sensitive_payload_reads": False,
        "failures": failures,
        "decision": "COLLECTED" if not failures else "INCOMPLETE",
    }
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
