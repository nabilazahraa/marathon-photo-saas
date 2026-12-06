"""Exact existing change set and SELECT-only restore task; separate owner gates."""

import argparse
import base64
import hashlib
import json
import lzma
import os
import re
import subprocess
import time
import zlib
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from execute_approved_a import (
    ACCOUNT,
    AWS,
    BOUNDARY,
    EVIDENCE,
    GROUP,
    KEY,
    PARAMETERS,
    REGION,
    SNAPSHOT,
    STACK,
    SUBNET,
    TARGET,
    Stop,
    digest,
    load,
    require,
    save,
    template,
    utc,
)

ROOT = Path(__file__).resolve().parents[2]
PACKET = ROOT / ".storage/stage3-20261206/operator-implementation"
MANIFEST = PACKET / "execution-manifest.json"
INSPECTION = ROOT / ".storage/stage3-20261206/restore-inspection-20261206T090511983648Z"
CHANGE = (
    f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:changeSet/"
    "marathon-photo-stage3-runtime-boundary-20261206/0250afc5-4638-4f3e-bf66-9143a59d96c4"
)
DEFINITION = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/marathon-photo-dev-initialize:1"
READS = {
    ("sts", "get-caller-identity"),
    ("cloudformation", "describe-change-set"),
    ("cloudformation", "get-template"),
    ("cloudformation", "describe-stacks"),
    ("iam", "get-policy"),
    ("iam", "get-policy-version"),
    ("rds", "describe-db-instances"),
    ("ecs", "describe-task-definition"),
    ("ecs", "describe-tasks"),
    ("logs", "get-log-events"),
}


class Engine:
    def __init__(self, boundary=False, restore=False):
        self.attendance = {}
        self.allowed = READS | ({("cloudformation", "execute-change-set")} if boundary else set())
        if restore:
            self.allowed |= {("ecs", "run-task"), ("secretsmanager", "get-secret-value")}

    def cli(self, service, operation, *args):
        require((service, operation) in self.allowed, "operation_not_permitted")
        require(not any(k.startswith("AWS_ENDPOINT_URL") for k in os.environ), "endpoint_override")
        result = subprocess.run(
            [
                AWS,
                service,
                operation,
                *args,
                "--profile",
                "marathon-dev",
                "--region",
                REGION,
                "--output",
                "json",
                "--no-cli-pager",
                "--cli-connect-timeout",
                "5",
                "--cli-read-timeout",
                "30",
            ],
            capture_output=True,
            text=True,
            timeout=50,
            env=dict(
                os.environ,
                AWS_MAX_ATTEMPTS="1",
                AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
            ),
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            raise Stop(
                operation.replace("-", "_") + "_" + (match[1] if match else "cli_unavailable")
            )
        return json.loads(result.stdout) if result.stdout.strip() else {}


def verify_manifest(expected):
    require(digest(MANIFEST) == expected, "manifest_hash_changed")
    manifest = load(MANIFEST)
    for name, sha in manifest["files_sha256"].items():
        path = (ROOT / name).resolve()
        require(path.is_relative_to(ROOT) and digest(path) == sha, "reviewed_source_changed")
    return manifest


def boundary_readback(engine):
    change = engine.cli(
        "cloudformation", "describe-change-set", "--change-set-name", CHANGE, "--stack-name", STACK
    )
    require(change["ChangeSetId"] == CHANGE and change["StackId"] == STACK, "exact_change_set")
    require(
        change["Status"] == "CREATE_COMPLETE"
        and change["ExecutionStatus"] in ("AVAILABLE", "EXECUTE_COMPLETE"),
        "change_set_not_ready",
    )
    changes = change["Changes"]
    require(len(changes) == 1, "boundary_diff_count")
    resource = changes[0]["ResourceChange"]
    require(
        resource["LogicalResourceId"] == "RuntimeBoundary"
        and resource["ResourceType"] == "AWS::IAM::ManagedPolicy"
        and resource["Action"] == "Modify"
        and resource["Replacement"] == "False",
        "boundary_diff",
    )
    candidate = load(BOUNDARY / "foundation-runtime-boundary.template.json")
    actual = template(
        engine.cli(
            "cloudformation",
            "get-template",
            "--stack-name",
            STACK,
            "--change-set-name",
            CHANGE,
            "--template-stage",
            "Original",
        )
    )
    require(actual == candidate, "exact_change_template")
    state = engine.cli("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"]
    require(
        len(state) == 1 and state[0]["StackId"] == STACK and not state[0].get("RoleARN"),
        "stack_binding",
    )
    stack = state[0]
    previous = load(INSPECTION / "exact-change-set.json")["Parameters"]
    params = {p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]}
    saved = {p["ParameterKey"]: p.get("ParameterValue") for p in previous}
    require(params == saved, "foundation_parameters_changed")
    current = template(
        engine.cli(
            "cloudformation", "get-template", "--stack-name", STACK, "--template-stage", "Original"
        )
    )
    done = change["ExecutionStatus"] == "EXECUTE_COMPLETE"
    expected = candidate if done else template(load(EVIDENCE / "security-foundation-template.json"))
    require(current == expected and stack["StackStatus"] == "UPDATE_COMPLETE", "foundation_state")
    policy_arn = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
    version = engine.cli("iam", "get-policy", "--policy-arn", policy_arn)["Policy"][
        "DefaultVersionId"
    ]
    policy = engine.cli(
        "iam", "get-policy-version", "--policy-arn", policy_arn, "--version-id", version
    )["PolicyVersion"]["Document"]
    old_policy = load(EVIDENCE / "runtime-boundary-document.json")["PolicyVersion"]["Document"]
    expected_policy = json.loads(json.dumps(old_policy))
    if done:
        expected_policy["Statement"].append(
            load(BOUNDARY / "boundary-manifest.json")["only_added_statement"]
        )
    require(policy == expected_policy, "installed_boundary_document")
    return done


def restore_readback(engine):
    identity = engine.cli("sts", "get-caller-identity")
    require(identity["Account"] == ACCOUNT, "account_binding")
    rows = engine.cli("rds", "describe-db-instances", "--db-instance-identifier", TARGET)[
        "DBInstances"
    ]
    require(len(rows) == 1, "restore_unique")
    db, original = rows[0], load(INSPECTION / "restore-available.private.json")
    require(
        db["DBInstanceArn"] == original["arn"]
        and db["DbiResourceId"] == original["resource_id"]
        and db["Endpoint"]["Address"] == original["endpoint"]["Address"]
        and db["Endpoint"]["Port"] == 5432
        and db["DBInstanceStatus"] == "available"
        and db["DBName"] == "marathon_photo_dev"
        and db["Engine"] == "postgres"
        and db["EngineVersion"] == "17.11"
        and db["KmsKeyId"] == KEY
        and db["StorageEncrypted"]
        and not db["PubliclyAccessible"]
        and db["DeletionProtection"]
        and not db["MultiAZ"]
        and db["DBInstanceClass"] == "db.t4g.micro"
        and db["AllocatedStorage"] == 20
        and db["StorageType"] == "gp3"
        and db["DBSubnetGroup"]["DBSubnetGroupName"] == SUBNET
        and db["DBParameterGroups"]
        == [{"DBParameterGroupName": PARAMETERS, "ParameterApplyStatus": "in-sync"}]
        and db["VpcSecurityGroups"] == [{"VpcSecurityGroupId": GROUP, "Status": "active"}],
        "restore_metadata",
    )
    submitted = load(ROOT / ".storage/stage3-20261206/approval-a/attempt/restore-submission.json")
    require(
        submitted["id"] == TARGET
        and submitted["arn"] == db["DBInstanceArn"]
        and original["snapshot"] == SNAPSHOT,
        "restore_lineage",
    )
    definition = engine.cli("ecs", "describe-task-definition", "--task-definition", DEFINITION)[
        "taskDefinition"
    ]
    saved = load(ROOT / ".storage/hosted-admin-bootstrap-20261204/initializer-task.private.json")
    for key in (
        "taskDefinitionArn",
        "taskRoleArn",
        "executionRoleArn",
        "containerDefinitions",
        "networkMode",
        "cpu",
        "memory",
        "runtimePlatform",
    ):
        require(definition.get(key) == saved.get(key), "initializer_definition_changed")
    require(
        definition["status"] == "ACTIVE" and definition["networkMode"] == "awsvpc",
        "initializer_active",
    )
    return db, definition


def transport(payload, definition, password):
    source = (ROOT / "scripts/stage3/restore_verify.py").read_bytes().decode("utf-8")
    task = (ROOT / "scripts/stage3/private_restore_task.py").read_bytes().decode("utf-8")
    payload.update(
        source_sha256=hashlib.sha256(source.encode()).hexdigest(),
        task_source_sha256=hashlib.sha256(task.encode()).hexdigest(),
    )
    aad = f"P3_RESTORE_VERIFY_V2|{ACCOUNT}|{REGION}|{TARGET}|{SNAPSHOT}".encode()
    salt, nonce = os.urandom(32), os.urandom(12)
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=aad).derive(password.encode())
    sealed = base64.b64encode(
        salt
        + nonce
        + AESGCM(key).encrypt(
            nonce, zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 9), aad
        )
    ).decode()
    encoded = base64.b85encode(
        lzma.compress(json.dumps([source, task]).encode(), preset=9 | lzma.PRESET_EXTREME)
    ).decode()
    wrapper = (
        "import base64,json,lzma;SOURCE,TASK_SOURCE=json.loads(lzma.decompress(base64.b85decode("
        + repr(encoded)
        + ")));exec(compile(SOURCE,'restore_verify.py','exec'))"
    )
    overrides = {
        "containerOverrides": [
            {
                "name": "initialize",
                "command": ["-c", wrapper],
                "environment": [{"name": "MARATHON_RESTORE_SEALED", "value": sealed}],
            }
        ]
    }
    require(len(json.dumps(overrides).encode()) <= 8192, "ecs_override_exceeds_limit")
    return overrides


def restore_execute(engine, db, definition, reference, attempt):
    require(not attempt.exists(), "previous_restore_attempt_inspect_without_retry")
    attempt.mkdir()  # Exclusive: never repeat a prior uncertain submission.
    now = int(time.time())
    scope = load(PACKET / "scope.private.json")
    payload = {
        "account": ACCOUNT,
        "region": REGION,
        "target_arn": db["DBInstanceArn"],
        "snapshot_arn": SNAPSHOT,
        "resource_id": db["DbiResourceId"],
        "endpoint": db["Endpoint"]["Address"],
        "metadata_verified_at": now,
        "expires_at": now + 1800,
        "approval_reference": reference,
        "restore_evidence_sha256": digest(INSPECTION / "restore-available.private.json"),
        "organization_id": scope["organization_id"],
        "event_id": scope["event_id"],
    }
    environment = {
        v["name"]: v["value"] for v in definition["containerDefinitions"][0]["environment"]
    }
    secret = json.loads(
        engine.cli(
            "secretsmanager",
            "get-secret-value",
            "--secret-id",
            environment["MARATHON_BOOTSTRAP_SECRET_ARN"],
        )["SecretString"]
    )
    require(
        secret["username"] == "marathon_bootstrap" and len(secret["password"]) >= 16,
        "bootstrap_secret_binding",
    )
    overrides = transport(payload, definition, secret["password"])
    token = str(uuid4())
    request = {
        "cluster": "marathon-photo-dev",
        "taskDefinition": DEFINITION,
        "launchType": "FARGATE",
        "count": 1,
        "clientToken": token,
        "enableExecuteCommand": False,
        "startedBy": "stage3-restore-verify",
        "networkConfiguration": {
            "awsvpcConfiguration": {
                "subnets": ["subnet-034ff821b07720017", "subnet-0d0d1a6adf9478a20"],
                "securityGroups": ["sg-0d63edd776e333aa7"],
                "assignPublicIp": "DISABLED",
            }
        },
        "overrides": overrides,
    }
    save(
        attempt / "intent.json",
        {
            **engine.attendance,
            "utc": utc(),
            "approval_reference": reference,
            "client_token": token,
            "manifest_sha256": digest(MANIFEST),
            "sql_writes_permitted": False,
        },
    )
    # Ciphertext only; retain for uncertain-submission inspection.
    request_path = attempt / "request.private.json"
    save(request_path, request)
    result = engine.cli("ecs", "run-task", "--cli-input-json", "file://" + str(request_path))
    require(
        not result.get("failures") and len(result.get("tasks", [])) == 1, "restore_task_submission"
    )
    arn = result["tasks"][0]["taskArn"]
    save(attempt / "submitted.json", {"utc": utc(), "task_arn": arn})
    for _ in range(120):
        tasks = engine.cli(
            "ecs", "describe-tasks", "--cluster", "marathon-photo-dev", "--tasks", arn
        )
        require(not tasks.get("failures") and len(tasks["tasks"]) == 1, "task_readback")
        current = tasks["tasks"][0]
        if current["lastStatus"] == "STOPPED":
            break
        time.sleep(10)
    else:
        raise Stop("restore_task_still_running_inspect_without_retry")
    require(
        current["taskDefinitionArn"] == DEFINITION
        and len(current["containers"]) == 1
        and current["containers"][0].get("exitCode") == 0,
        "restore_task_failed_inspect_without_retry",
    )
    log = definition["containerDefinitions"][0]["logConfiguration"]["options"]
    stream = log["awslogs-stream-prefix"] + "/initialize/" + arn.rsplit("/", 1)[1]
    accepted = {
        "restore_verified",
        "schema_0016",
        "source_roles_rls_grants_preserved",
        "runtime_logins_verified",
        "synthetic_fixtures_restored",
        "select_only_sessions",
        "source_unchanged_during_verification",
    }
    for _ in range(12):
        events = engine.cli(
            "logs",
            "get-log-events",
            "--log-group-name",
            log["awslogs-group"],
            "--log-stream-name",
            stream,
            "--start-from-head",
            "--limit",
            "100",
        )["events"]
        for event in events:
            try:
                evidence = json.loads(event["message"])
            except (ValueError, TypeError):
                continue
            authority_keys = {
                "schema_owner_migration_grant_option",
                "bootstrap_migration_grant_option",
            }
            if (
                isinstance(evidence, dict)
                and set(evidence) == accepted | authority_keys
                and all(evidence[key] is True for key in accepted)
                and all(type(evidence[key]) is bool for key in authority_keys)
            ):
                save(attempt / "verified.json", {"utc": utc(), "task_arn": arn, "checks": evidence})
                print(json.dumps(evidence), flush=True)
                return
        time.sleep(5)
    raise Stop("restore_log_evidence_pending_inspect_without_retry")


def boundary_execute(engine, reference, attempt):
    if boundary_readback(engine):
        print(json.dumps({"boundary_already_executed_verified": True}), flush=True)
        return
    require(not attempt.exists(), "previous_boundary_attempt_inspect_without_retry")
    attempt.mkdir()
    token = "stage3-boundary-" + str(uuid4())
    save(
        attempt / "intent.json",
        {
            **engine.attendance,
            "utc": utc(),
            "approval_reference": reference,
            "change_set_arn": CHANGE,
            "manifest_sha256": digest(MANIFEST),
            "client_request_token": token,
        },
    )
    engine.cli(
        "cloudformation",
        "execute-change-set",
        "--stack-name",
        STACK,
        "--change-set-name",
        CHANGE,
        "--client-request-token",
        token,
    )
    save(attempt / "submitted.json", {"utc": utc(), "change_set_arn": CHANGE})
    for _ in range(120):
        state = engine.cli("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"][0][
            "StackStatus"
        ]
        status = engine.cli(
            "cloudformation",
            "describe-change-set",
            "--stack-name",
            STACK,
            "--change-set-name",
            CHANGE,
        )["ExecutionStatus"]
        if state == "UPDATE_COMPLETE" and status == "EXECUTE_COMPLETE":
            break
        require(
            state
            in ("UPDATE_COMPLETE", "UPDATE_IN_PROGRESS", "UPDATE_COMPLETE_CLEANUP_IN_PROGRESS")
            and status in ("AVAILABLE", "EXECUTE_IN_PROGRESS", "EXECUTE_COMPLETE"),
            "boundary_update_failed_inspect",
        )
        time.sleep(10)
    else:
        raise Stop("boundary_update_pending_inspect_without_retry")
    require(boundary_readback(engine), "boundary_final_verification")
    save(
        attempt / "verified.json",
        {"utc": utc(), "boundary_verified": True, "change_set_arn": CHANGE},
    )
    print(json.dumps({"boundary_verified": True}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--approve-restore-verification", action="store_true")
    parser.add_argument("--approve-boundary-execution", action="store_true")
    parser.add_argument("--restore-approval-reference", default="")
    parser.add_argument("--boundary-approval-reference", default="")
    parser.add_argument("--operator-label", default="")
    parser.add_argument("--verifier-label", default="")
    args = parser.parse_args()
    verify_manifest(args.manifest_sha256)
    for approved, reference in (
        (args.approve_restore_verification, args.restore_approval_reference),
        (args.approve_boundary_execution, args.boundary_approval_reference),
    ):
        if approved:
            require(
                bool(re.fullmatch(r"[A-Za-z0-9_.:/-]{8,160}", reference))
                and not reference.startswith("PENDING"),
                "owner_approval_reference_required",
            )
    engine = Engine(args.approve_boundary_execution, args.approve_restore_verification)
    if args.approve_boundary_execution or args.approve_restore_verification:
        labels = [args.operator_label, args.verifier_label]
        require(
            all(re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", label) for label in labels)
            and labels[0].casefold() != labels[1].casefold(),
            "distinct_attended_labels_required",
        )
        engine.attendance = {
            "operator_label": labels[0],
            "verifier_label": labels[1],
            "operator_arn": engine.cli("sts", "get-caller-identity")["Arn"],
        }
    db, definition = restore_readback(engine)
    boundary_readback(engine)
    print(
        json.dumps(
            {
                "existing_restore_metadata_verified": True,
                "exact_change_set_verified": True,
                "initializer_unchanged": True,
                "sql_verification_executed": False,
            }
        ),
        flush=True,
    )
    if args.approve_restore_verification:
        restore_execute(
            engine, db, definition, args.restore_approval_reference, PACKET / "restore-attempt"
        )
    if args.approve_boundary_execution:
        boundary_execute(engine, args.boundary_approval_reference, PACKET / "boundary-attempt")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(
            json.dumps(
                {
                    "stage3_stopped": True,
                    "label": str(error)
                    if isinstance(error, Stop)
                    else "local_or_transport_failure_inspect",
                    "inspect_without_blind_retry": True,
                }
            ),
            flush=True,
        )
        raise SystemExit(1) from None
