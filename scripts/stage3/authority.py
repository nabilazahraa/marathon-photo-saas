"""One separately approved SELECT-only capability task on the existing restore."""

import argparse
import json
import re
import time
from pathlib import Path

import prepare_authority_probe as packet
from runtime import ACCOUNT, Aws, Stop, approval, read, require, sha, verified_files, write_new

READS = {
    ("sts", "get-caller-identity"),
    ("rds", "describe-db-instances"),
    ("ecs", "describe-task-definition"),
    ("ecs", "describe-tasks"),
    ("logs", "get-log-events"),
}
TASK_ROLE = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Initializer"
EXEC_ROLE = f"arn:aws:iam::{ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-TaskExecution"
IMAGE = (
    f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/marathon-photo-dev-api@sha256:"
    "5d20630a866ef62b42d4482efe26c964ed81c6dc26005208e3abe628c0d4311f"
)


def inspect(client):
    actor = client.identity()
    definition = client.call("ecs", "describe-task-definition", "--task-definition", packet.TASK)[
        "taskDefinition"
    ]
    require(
        definition["taskDefinitionArn"] == packet.TASK
        and definition["status"] == "ACTIVE"
        and definition["taskRoleArn"] == TASK_ROLE
        and definition["executionRoleArn"] == EXEC_ROLE
        and definition["networkMode"] == "awsvpc"
        and definition["cpu"] == "512"
        and definition["memory"] == "1024"
        and definition["runtimePlatform"]
        == {"cpuArchitecture": "ARM64", "operatingSystemFamily": "LINUX"},
        "initializer_binding",
    )
    containers = definition["containerDefinitions"]
    require(
        len(containers) == 1
        and containers[0]["name"] == "initialize"
        and containers[0]["image"] == IMAGE
        and containers[0]["entryPoint"] == ["/app/.venv/bin/python"],
        "initializer_container_binding",
    )
    env = {item["name"]: item["value"] for item in containers[0]["environment"]}
    require(
        env["MARATHON_DB_HOST"]
        == "marathonphotodev-database-v1.cuzqu6ogwmuq.us-east-1.rds.amazonaws.com"
        and env["MARATHON_DB_SSLROOTCERT"] == "/app/certs/global-bundle.pem",
        "initializer_environment",
    )
    values = client.call(
        "rds", "describe-db-instances", "--db-instance-identifier", packet.probe_module().TARGET
    )["DBInstances"]
    require(len(values) == 1, "restore_unique")
    return actor, definition, env, values[0]


def run(args):
    manifest = args.manifest.resolve()
    require(sha(manifest) == args.manifest_sha256, "manifest_hash")
    verified_files(read(manifest), Path(__file__).resolve().parents[2])
    require(
        sha(args.receipt) == read(manifest)["restore_verified_receipt_sha256"],
        "restore_receipt_changed",
    )
    writes = {("ecs", "run-task"), ("secretsmanager", "get-secret-value")} if args.submit else set()
    if args.submit:
        require(time.time() <= read(manifest)["expires_at"], "approval_packet_expired")
        approval(args.approval_reference, args.operator_label, args.verifier_label)
        require(not args.attempt.exists(), "previous_probe_attempt_inspect_without_retry")
    client = Aws(args.profile, args.aws_exe, READS | writes)
    actor, definition, env, metadata = inspect(client)
    if args.inspect_submission:
        require(
            read(args.attempt / "intent.json")["manifest_sha256"] == args.manifest_sha256,
            "attempt_manifest_changed",
        )
        collect(client, definition, read(args.attempt / "submitted.json")["task_arn"], args.attempt)
        return
    payload = packet.build_payload(
        metadata,
        args.receipt.read_bytes(),
        bootstrap_arn=env["MARATHON_BOOTSTRAP_SECRET_ARN"],
        approval_reference=args.approval_reference if args.submit else "READONLY-PREPARATION",
        operator_arn=actor,
    )
    if not args.submit:
        print(json.dumps({"authority_probe_preflight_verified": True, "task_submitted": False}))
        return
    args.attempt.mkdir(parents=True)
    token = "authority-" + args.manifest_sha256[:48]
    write_new(
        args.attempt / "intent.json",
        {
            "owner_approval_reference": args.approval_reference,
            "operator_label": args.operator_label,
            "verifier_label": args.verifier_label,
            "operator_arn": actor,
            "manifest_sha256": args.manifest_sha256,
            "client_token": token,
        },
    )
    secret = json.loads(
        client.call(
            "secretsmanager",
            "get-secret-value",
            "--secret-id",
            env["MARATHON_BOOTSTRAP_SECRET_ARN"],
        )["SecretString"]
    )
    require(
        secret.get("username") == "marathon_bootstrap"
        and isinstance(secret.get("password"), str)
        and len(secret["password"]) >= 16,
        "bootstrap_secret_binding",
    )
    overrides = packet.build_overrides(payload, secret["password"])
    request = {
        "cluster": "marathon-photo-dev",
        "taskDefinition": packet.TASK,
        "launchType": "FARGATE",
        "count": 1,
        "clientToken": token,
        "enableExecuteCommand": False,
        "startedBy": "stage3-readonly-authority",
        "networkConfiguration": packet.NETWORK,
        "overrides": overrides,
    }
    request_path = args.attempt / "request.private.json"
    write_new(request_path, request)
    result = client.call(
        "ecs", "run-task", "--cli-input-json", "file://" + str(request_path.resolve())
    )
    require(
        not result.get("failures") and len(result.get("tasks", [])) == 1,
        "probe_submission_inspect_without_retry",
    )
    arn = result["tasks"][0]["taskArn"]
    write_new(args.attempt / "submitted.json", {"task_arn": arn})
    collect(client, definition, arn, args.attempt)


def collect(client, definition, arn, attempt):
    require(
        bool(
            re.fullmatch(
                r"arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/[a-f0-9]{32}", arn
            )
        ),
        "submitted_task_binding",
    )
    for _ in range(120):
        state = client.call(
            "ecs", "describe-tasks", "--cluster", "marathon-photo-dev", "--tasks", arn
        )
        require(not state.get("failures") and len(state["tasks"]) == 1, "probe_readback")
        task = state["tasks"][0]
        if task["lastStatus"] == "STOPPED":
            break
        time.sleep(10)
    else:
        raise Stop("probe_running_inspect_without_retry")
    require(
        task["taskDefinitionArn"] == packet.TASK
        and len(task["containers"]) == 1
        and task["containers"][0].get("exitCode") == 0,
        "probe_failed_inspect_without_retry",
    )
    options = definition["containerDefinitions"][0]["logConfiguration"]["options"]
    keys = {
        "authority_probe_verified",
        "select_only_session",
        "schema_0016",
        "exact_function_owner_and_acl",
        "existing_definer_zero_memberships",
        "master_rds_superuser",
        "master_admin_function_owner",
        "master_set_function_owner",
        "master_inherits_function_owner",
        "master_member_function_owner",
        "master_function_grant_option",
        "schema_owner_function_grant_option",
        "master_createrole",
        "master_createdb",
    }
    essentials = {
        "authority_probe_verified",
        "select_only_session",
        "schema_0016",
        "exact_function_owner_and_acl",
        "existing_definer_zero_memberships",
        "master_createrole",
    }
    for _ in range(12):
        events = client.call(
            "logs",
            "get-log-events",
            "--log-group-name",
            options["awslogs-group"],
            "--log-stream-name",
            options["awslogs-stream-prefix"] + "/initialize/" + arn.rsplit("/", 1)[1],
            "--start-from-head",
            "--limit",
            "100",
        )["events"]
        for event in events:
            try:
                value = json.loads(event["message"])
            except (ValueError, TypeError):
                continue
            if (
                isinstance(value, dict)
                and set(value) == keys
                and all(type(v) is bool for v in value.values())
                and all(value[k] for k in essentials)
            ):
                receipt = {"task_arn": arn, "checks": value}
                if (attempt / "verified.json").exists():
                    require(
                        read(attempt / "verified.json") == receipt, "existing_probe_receipt_changed"
                    )
                else:
                    write_new(attempt / "verified.json", receipt)
                print(json.dumps(value))
                return
        time.sleep(5)
    raise Stop("probe_log_receipt_pending_inspect_without_retry")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--manifest-sha256", required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--aws-exe")
    p.add_argument("--attempt", type=Path, required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true")
    mode.add_argument("--inspect-submission", action="store_true")
    p.add_argument("--approval-reference", default="")
    p.add_argument("--operator-label", default="")
    p.add_argument("--verifier-label", default="")
    args = p.parse_args()
    try:
        run(args)
    except Exception as error:
        print(
            json.dumps(
                {
                    "authority_probe_stopped": True,
                    "label": str(error)
                    if isinstance(error, Stop)
                    else "local_or_transport_failure_inspect",
                    "inspect_without_blind_retry": True,
                }
            )
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
