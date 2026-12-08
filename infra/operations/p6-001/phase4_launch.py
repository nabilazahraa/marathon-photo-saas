"""Launch only reviewed one-off commands on the new existing-family API revision."""

from __future__ import annotations

import ast
import base64
import hmac
import json
import lzma
import time

from phase4_contract import (
    ACCOUNT,
    DIRECTORY,
    IMAGE_URI,
    REGION,
    canonical,
    private_request,
    require,
    seal,
)

INITIALIZER = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Initializer"
CLUSTER = f"arn:aws:ecs:{REGION}:{ACCOUNT}:cluster/marathon-photo-dev"


class WithoutDocstrings(ast.NodeTransformer):
    def visit_Expr(self, node):
        return (
            None
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
            else node
        )


def command(mode, manifest_hash):
    require(mode in {"migrate", "forwarding"}, "private_mode")
    names = [
        "phase4_migration" if mode == "migrate" else "phase4_forwarding",
        "phase4_private_task",
    ]
    sources = {}
    for name in names:
        tree = WithoutDocstrings().visit(ast.parse((DIRECTORY / (name + ".py")).read_text()))
        sources[name] = ast.unparse(tree)
    packed = base64.b85encode(lzma.compress(canonical(sources), preset=9)).decode()
    loader = (
        (
            "import base64,lzma,json,types,sys,logging;logging.disable(loggin"
            "g.CRITICAL);s=json.loads(lzma.decompress(base64.b85decode("
        )
        + repr(packed)
        + (
            ")));\nfor n,v in s.items():\n m=types.ModuleType(n);m.__file__='/a"
            "pp/'+n+'.py';sys.modules[n]=m;exec(compile(v,m.__file__,'exec'),"
            "m.__dict__)\nsys.modules['phase4_private_task'].main("
        )
        + repr(manifest_hash)
        + ")"
    )
    return ["/app/.venv/bin/python", "-c", loader]


def overrides(mode, manifest_hash, sealed):
    result = {
        "taskRoleArn": INITIALIZER,
        "containerOverrides": [
            {
                "name": "api",
                "command": command(mode, manifest_hash),
                "environment": [{"name": "MARATHON_MIGRATION_SEALED", "value": sealed}],
            }
        ],
    }
    require(len(canonical(result)) <= 8192, "ecs_override_size")
    return result


def preflight_backup(read_session, config):
    client = read_session.client("rds", config=config)
    db = client.describe_db_instances(DBInstanceIdentifier="marathonphotodev-database-v1")[
        "DBInstances"
    ][0]
    require(
        db["DBInstanceStatus"] == "available"
        and db["DbiResourceId"] == "db-PGGQDMOTSYEX3J4E4QDKCEC3AA"
        and db["DeletionProtection"] is True
        and db["BackupRetentionPeriod"] >= 1
        and db["PubliclyAccessible"] is False
        and db["StorageEncrypted"] is True
        and db["EngineVersion"] == "17.11"
        and 0 <= time.time() - db["LatestRestorableTime"].timestamp() < 900,
        "backup_database_preflight",
    )
    snapshots = client.describe_db_snapshots(
        DBInstanceIdentifier=db["DBInstanceIdentifier"], SnapshotType="automated"
    )["DBSnapshots"]
    eligible = [
        s
        for s in snapshots
        if s["Status"] == "available"
        and s["DBInstanceIdentifier"] == db["DBInstanceIdentifier"]
        and s["Encrypted"] is True
        and s["KmsKeyId"] == db["KmsKeyId"]
        and 0 <= time.time() - s["SnapshotCreateTime"].timestamp() < 86400
    ]
    require(eligible, "usable_automated_backup_required")
    return max(eligible, key=lambda s: s["SnapshotCreateTime"])["DBSnapshotArn"]


def task_result(logs, stream):
    """Allow bounded log delivery lag, never a task retry after a committed run."""
    from botocore.exceptions import ClientError

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            events = logs.get_log_events(
                logGroupName="MarathonPhotoDev-HostedRuntime-v1",
                logStreamName=stream,
                startFromHead=True,
            )["events"]
        except ClientError as error:
            if error.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
            events = []
        messages = []
        for event in events:
            try:
                value = json.loads(event["message"])
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict) and "phase4PrivateCompleted" in value:
                messages.append(value)
        require(len(messages) <= 1, "private_task_readback_ambiguous")
        if messages:
            return messages[0]
        time.sleep(3)
    raise ValueError("private_task_readback_failed_inspect_without_retry")


def launch(
    session,
    read_session,
    config,
    manifest,
    manifest_hash,
    record,
    mode,
    task_definition,
    *,
    hops=None,
    receipt=None,
):
    ecs = session.client("ecs", config=config)
    task = ecs.describe_task_definition(taskDefinition=task_definition)["taskDefinition"]
    require(
        task["family"] == "marathon-photo-dev-api"
        and task["revision"] > 3
        and len(task["containerDefinitions"]) == 1
        and task["containerDefinitions"][0]["name"] == "api"
        and task["containerDefinitions"][0]["image"] == IMAGE_URI
        and task["cpu"] == "512"
        and task["memory"] == "1024"
        and task["runtimePlatform"]["cpuArchitecture"] == "ARM64",
        "operator_task_binding",
    )
    network = manifest["privateTasks"]["networkConfiguration"]
    service = ecs.describe_services(cluster=CLUSTER, services=["marathon-photo-dev-api"])[
        "services"
    ][0]
    require(
        service["networkConfiguration"] == network
        and service["desiredCount"] == 1
        and service["runningCount"] == 1,
        "existing_service_health_or_network",
    )
    backup = preflight_backup(read_session, config)
    # No processing flag, mapping or worker setting is changed. Defer rather than
    # migrate while jobs are queued/running; the owner keeps uploads quiescent.
    sqs = read_session.client("sqs", config=config)
    queue = manifest["privateTasks"]["processingQueueUrl"]
    attrs = sqs.get_queue_attributes(
        QueueUrl=queue,
        AttributeNames=[
            "ApproximateNumberOfMessages",
            "ApproximateNumberOfMessagesNotVisible",
            "ApproximateNumberOfMessagesDelayed",
        ],
    )["Attributes"]
    require(
        len(attrs) == 3 and all(int(v) == 0 for v in attrs.values()),
        "processing_window_not_quiescent",
    )
    values = {
        "inventory": manifest["privateTasks"]["releaseInventorySha256"],
        "core": manifest["privateTasks"]["reviewedCoreSha256"],
        "backup": backup,
        "quiescentAt": int(time.time()),
    }
    secrets = read_session.client("secretsmanager", config=config)
    bootstrap = json.loads(
        secrets.get_secret_value(SecretId=manifest["privateTasks"]["bootstrapSecretArn"])[
            "SecretString"
        ]
    )
    require(
        bootstrap["username"] == "marathon_bootstrap" and len(bootstrap["password"]) >= 16,
        "bootstrap_secret_binding",
    )
    sending = read_session.client("sesv2", config=config).get_configuration_set(
        ConfigurationSetName="marathon-photo-dev-login"
    )
    require(
        sending.get("SendingOptions", {}).get("SendingEnabled") is False,
        "sending_must_remain_disabled",
    )
    if mode == "forwarding":
        require(type(hops) is int and 1 <= hops <= 5, "forwarding_hops")
        locator = json.loads(
            secrets.get_secret_value(SecretId=manifest["privateTasks"]["locatorSecretArn"])[
                "SecretString"
            ]
        )["key"]
        values.update(
            hops=hops,
            rateKey=hmac.digest(
                locator.encode(), b"marathon/participant-auth/v1/rate", "sha256"
            ).hex(),
        )
    request = private_request(manifest_hash, record, mode, task_definition, **values)
    replacement = overrides(mode, manifest_hash, seal(request, bootstrap["password"]))
    result = ecs.run_task(
        cluster=CLUSTER,
        taskDefinition=task_definition,
        count=1,
        launchType="FARGATE",
        platformVersion="1.4.0",
        enableExecuteCommand=False,
        networkConfiguration=network,
        overrides=replacement,
        clientToken=request["nonce"],
        startedBy="P6Phase4" + request["nonce"][:16],
    )
    require(
        not result.get("failures") and len(result.get("tasks", [])) == 1,
        "private_task_start_failed",
    )
    arn = result["tasks"][0]["taskArn"]
    if receipt:
        receipt({"privateTaskArn": arn, "privateTaskMode": mode})
    deadline = time.monotonic() + 900
    try:
        while time.monotonic() < deadline:
            current = ecs.describe_tasks(cluster=CLUSTER, tasks=[arn])["tasks"][0]
            if current["lastStatus"] == "STOPPED":
                require(len(current["containers"]) == 1, "private_task_container_count")
                stream = "runtime/api/" + arn.rsplit("/", 1)[1]
                result = task_result(session.client("logs", config=config), stream)
                if (
                    mode == "forwarding"
                    and current["containers"][0].get("exitCode") == 1
                    and result
                    == {"phase4PrivateCompleted": False, "reason": "forwarded_source_unproven"}
                ):
                    raise ValueError("forwarded_source_unproven")
                diagnostic = result.get("diagnostic")
                if (
                    result.get("phase4PrivateCompleted") is False
                    and result.get("reason") == "server_action_probe_failed"
                ):
                    from phase4_contract import OperationFailure

                    raise OperationFailure("private.forwarding", "ServerActionProbeFailed")
                if result.get("phase4PrivateCompleted") is False and isinstance(diagnostic, dict):
                    from phase4_contract import OperationFailure

                    require(
                        set(diagnostic) == {"operation", "errorCode"}
                        and diagnostic["operation"]
                        in {
                            "private.transport",
                            "private.database",
                            "private.migrate",
                            "private.forwarding",
                        }
                        and diagnostic["errorCode"]
                        in {
                            "GuardRejected",
                            "PrivateTransportError",
                            "DatabaseError",
                            "42501",
                            "23505",
                            "40001",
                            "40P01",
                            "55P03",
                            "08006",
                            "08001",
                            "57P01",
                            "42703",
                            "42P01",
                            "ReadTimeoutError",
                            "ConnectTimeoutError",
                            "EndpointConnectionError",
                            "ParamValidationError",
                            "AccessDenied",
                            "AccessDeniedException",
                            "ExpiredToken",
                            "ExpiredTokenException",
                            "ResourceNotFoundException",
                            "ThrottlingException",
                        },
                        "private_diagnostic_shape",
                    )
                    raise OperationFailure(diagnostic["operation"], diagnostic["errorCode"])
                require(
                    current["containers"][0].get("exitCode") == 0
                    and result.get("phase4PrivateCompleted") is True
                    and all(type(v) is bool and v is True for v in result.values()),
                    "private_task_failed_inspect_without_retry",
                )
                return {
                    "mode": mode,
                    "completed": True,
                    **({"hops": hops} if mode == "forwarding" else {}),
                }
            time.sleep(5)
        raise ValueError("private_task_deadline")
    finally:
        current = ecs.describe_tasks(cluster=CLUSTER, tasks=[arn])["tasks"][0]
        if current["lastStatus"] != "STOPPED":
            ecs.stop_task(cluster=CLUSTER, task=arn, reason="P6-001 bounded operator deadline")
