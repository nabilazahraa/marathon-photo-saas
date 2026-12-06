"""Two approved Stage 3 A submissions; never execute a change set or database SQL."""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PACKET = ROOT / ".storage/stage3-20261206/approval-a"
BOUNDARY = ROOT / ".storage/stage3-20261206/runtime-boundary-v2"
EVIDENCE = ROOT / ".storage/stage3-20261206/preflight-20261206"
ACCOUNT, REGION = "089296488629", "us-east-1"
AWS = r"E:\marathon\aws.exe"
APPROVAL = "P3-STAGE3-A-OWNER-20261206"
BOUNDARY_SHA = "dc7905a1b8fba4f053237dca6a407a5090c226c65251f6fc0325edbc5b7b52c8"
STACK = (
    "arn:aws:cloudformation:us-east-1:089296488629:stack/"
    "MarathonPhotoDevSecurityFoundation/994c1860-e735-11f1-a5d6-0affe74ca1b1"
)
CHANGE = "marathon-photo-stage3-runtime-boundary-20261206"
SOURCE = "marathonphotodev-database-v1"
TARGET = "marathonphotodev-restore-20261206"
SNAPSHOT = (
    "arn:aws:rds:us-east-1:089296488629:snapshot:rds:marathonphotodev-database-v1-2026-12-06-07-08"
)
KEY = "arn:aws:kms:us-east-1:089296488629:key/e133fd5b-ac79-481c-9388-fd26f31aae72"
SUBNET, GROUP, PARAMETERS = (
    "marathonphotodev-subnets-v1",
    "sg-06289334fd0b60523",
    "marathonphotodev-postgres17-v1",
)
READS = {
    ("sts", "get-caller-identity"),
    ("cloudformation", "describe-stacks"),
    ("cloudformation", "get-template"),
    ("cloudformation", "describe-change-set"),
    ("iam", "get-policy"),
    ("iam", "get-policy-version"),
    ("rds", "describe-db-instances"),
    ("rds", "describe-db-snapshots"),
}
WRITES = {("cloudformation", "create-change-set"), ("rds", "restore-db-instance-from-db-snapshot")}


class Stop(RuntimeError):
    pass


def require(condition: bool, label: str) -> None:
    if not condition:
        raise Stop(label)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value) -> None:
    # All evidence names are new; never truncate an earlier attempt or receipt.
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2) + "\n")


def utc() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def template(value):
    body = value["TemplateBody"]
    return json.loads(body) if isinstance(body, str) else body


class Engine:
    def __init__(self, submit: bool):
        self.submit = submit

    def cli(self, service: str, operation: str, *args: str, missing: str | None = None):
        pair = service, operation
        require(pair in READS or (self.submit and pair in WRITES), "operation_not_permitted")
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
            env=dict(
                os.environ,
                AWS_MAX_ATTEMPTS="1",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
                AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true",
            ),
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            code = match.group(1) if match else "cli_or_session_unavailable"
            if missing and code == missing and pair in READS:
                return None
            # No provider prose, SQL, environment or credentials enter output/audit.
            raise Stop(operation.replace("-", "_") + "_" + code)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def verify_boundary(self) -> None:
        state = self.cli("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"]
        require(len(state) == 1 and state[0]["StackId"] == STACK, "stack_identity_changed")
        require(state[0]["StackStatus"] == "UPDATE_COMPLETE", "foundation_not_idle")
        require(not state[0].get("RoleARN"), "foundation_role_changed")
        live = template(
            self.cli(
                "cloudformation",
                "get-template",
                "--stack-name",
                STACK,
                "--template-stage",
                "Original",
            )
        )
        require(
            live == template(load(EVIDENCE / "security-foundation-template.json")),
            "foundation_template_changed",
        )
        current_parameters = {
            p["ParameterKey"]: p["ParameterValue"] for p in state[0]["Parameters"]
        }
        saved_parameters = {
            p["ParameterKey"]: p["ParameterValue"]
            for p in load(EVIDENCE / "security-foundation-state.json")["Parameters"]
        }
        require(current_parameters == saved_parameters, "foundation_parameters_changed")
        arn = f"arn:aws:iam::{ACCOUNT}:policy/marathon-photo/dev/RuntimeBoundary"
        version = self.cli("iam", "get-policy", "--policy-arn", arn)["Policy"]["DefaultVersionId"]
        require(version == "v2", "runtime_boundary_version_changed")
        policy = self.cli("iam", "get-policy-version", "--policy-arn", arn, "--version-id", version)
        require(
            policy["PolicyVersion"]["Document"]
            == load(EVIDENCE / "runtime-boundary-document.json")["PolicyVersion"]["Document"],
            "runtime_boundary_document_changed",
        )

    def verify_restore_input(self) -> None:
        source = self.cli("rds", "describe-db-instances", "--db-instance-identifier", SOURCE)[
            "DBInstances"
        ]
        require(len(source) == 1, "source_database_unavailable")
        db = source[0]
        require(
            db["DBInstanceArn"] == f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{SOURCE}"
            and db["DBInstanceStatus"] == "available"
            and db["Engine"] == "postgres"
            and db["EngineVersion"] == "17.11"
            and db["StorageEncrypted"]
            and db["KmsKeyId"] == KEY
            and not db["PubliclyAccessible"]
            and db["DeletionProtection"]
            and db["DBName"] == "marathon_photo_dev",
            "source_database_binding_changed",
        )
        snapshots = self.cli("rds", "describe-db-snapshots", "--db-snapshot-identifier", SNAPSHOT)[
            "DBSnapshots"
        ]
        require(len(snapshots) == 1, "approved_snapshot_unavailable")
        snapshot = snapshots[0]
        require(
            snapshot["DBSnapshotArn"] == SNAPSHOT
            and snapshot["DBInstanceIdentifier"] == SOURCE
            and snapshot["Status"] == "available"
            and snapshot["Encrypted"]
            and snapshot["KmsKeyId"] == KEY
            and snapshot["Engine"] == "postgres"
            and snapshot["EngineVersion"] == "17.11"
            and snapshot["AllocatedStorage"] == 20,
            "snapshot_binding_changed",
        )
        absent = self.cli(
            "rds",
            "describe-db-instances",
            "--db-instance-identifier",
            TARGET,
            missing="DBInstanceNotFound",
        )
        require(absent is None, "restore_target_exists_inspect_without_retry")

    def preflight(self):
        identity = self.cli("sts", "get-caller-identity")
        require(
            identity["Account"] == ACCOUNT and identity["Arn"].startswith("arn:aws:"),
            "account_unverified",
        )
        self.verify_boundary()
        self.verify_restore_input()
        existing = self.cli(
            "cloudformation",
            "describe-change-set",
            "--stack-name",
            STACK,
            "--change-set-name",
            CHANGE,
            missing="ChangeSetNotFound",
        )
        require(existing is None, "change_set_exists_inspect_without_retry")
        return identity["Arn"]

    def create_boundary(self, attempt: Path, operator: str):
        self.verify_boundary()
        save(
            attempt / "boundary-intent.json",
            {
                "utc": utc(),
                "approval": APPROVAL,
                "operator_arn": operator,
                "stack": STACK,
                "change_set_name": CHANGE,
                "boundary_manifest_sha256": BOUNDARY_SHA,
                "scope": "CREATE_ONLY_EXECUTION_NOT_APPROVED",
            },
        )
        result = self.cli(
            "cloudformation",
            "create-change-set",
            "--stack-name",
            STACK,
            "--change-set-name",
            CHANGE,
            "--change-set-type",
            "UPDATE",
            "--template-body",
            "file://" + str(BOUNDARY / "foundation-runtime-boundary.template.json"),
            "--parameters",
            "file://" + str(BOUNDARY / "foundation-use-previous-parameters.json"),
            "--capabilities",
            "CAPABILITY_NAMED_IAM",
            "--client-token",
            str(uuid4()),
            "--description",
            "P3-021 RuntimeBoundary VariantDeletes only; no execution approval",
        )
        arn = result["Id"]
        require(
            arn.startswith(f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:changeSet/{CHANGE}/")
            and result["StackId"] == STACK,
            "change_set_response_binding_failed",
        )
        save(attempt / "boundary-submission.json", {"utc": utc(), "arn": arn, "stack": STACK})
        change = None
        for _ in range(120):
            change = self.cli(
                "cloudformation",
                "describe-change-set",
                "--stack-name",
                STACK,
                "--change-set-name",
                arn,
            )
            if change["Status"] == "CREATE_COMPLETE":
                break
            require(
                change["Status"] in {"CREATE_PENDING", "CREATE_IN_PROGRESS"},
                "change_set_creation_failed_inspect",
            )
            time.sleep(5)
        require(
            change is not None
            and change["Status"] == "CREATE_COMPLETE"
            and change["ExecutionStatus"] == "AVAILABLE",
            "change_set_not_ready_inspect",
        )
        modifications = change.get("Changes", [])
        require(len(modifications) == 1, "unexpected_change_set_resource_count")
        resource = modifications[0]["ResourceChange"]
        require(
            resource["LogicalResourceId"] == "RuntimeBoundary"
            and resource["ResourceType"] == "AWS::IAM::ManagedPolicy"
            and resource["Action"] == "Modify"
            and resource["Replacement"] == "False",
            "change_set_scope_mismatch",
        )
        exact = template(
            self.cli(
                "cloudformation",
                "get-template",
                "--stack-name",
                STACK,
                "--change-set-name",
                arn,
                "--template-stage",
                "Original",
            )
        )
        require(
            exact == load(BOUNDARY / "foundation-runtime-boundary.template.json"),
            "change_set_template_mismatch",
        )
        # Creation never changes the installed policy; prove it still matches v2.
        self.verify_boundary()
        save(
            attempt / "boundary-ready.json",
            {
                "utc": utc(),
                "arn": arn,
                "status": "CREATE_COMPLETE",
                "execution_status": "AVAILABLE",
                "only_runtime_boundary_modify_no_replacement": True,
                "exact_template_verified": True,
                "executed": False,
            },
        )
        return arn

    def restore(self, attempt: Path, operator: str):
        self.verify_restore_input()
        save(
            attempt / "restore-intent.json",
            {
                "utc": utc(),
                "approval": APPROVAL,
                "operator_arn": operator,
                "snapshot": SNAPSHOT,
                "target": TARGET,
                "class": "db.t4g.micro",
                "storage_gib": 20,
                "subnet_group": SUBNET,
                "security_group": GROUP,
                "parameter_group": PARAMETERS,
                "public": False,
                "deletion_protection": True,
            },
        )
        result = self.cli(
            "rds",
            "restore-db-instance-from-db-snapshot",
            "--db-instance-identifier",
            TARGET,
            "--db-snapshot-identifier",
            SNAPSHOT,
            "--db-instance-class",
            "db.t4g.micro",
            "--db-subnet-group-name",
            SUBNET,
            "--vpc-security-group-ids",
            GROUP,
            "--db-parameter-group-name",
            PARAMETERS,
            "--storage-type",
            "gp3",
            "--no-multi-az",
            "--no-publicly-accessible",
            "--deletion-protection",
            "--tags",
            "Key=project,Value=marathon-photo",
            "Key=env,Value=dev",
            "Key=purpose,Value=stage3-restore-drill",
        )["DBInstance"]
        require(
            result["DBInstanceIdentifier"] == TARGET
            and result["DBInstanceArn"] == f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{TARGET}",
            "restore_response_binding_failed",
        )
        save(
            attempt / "restore-submission.json",
            {"utc": utc(), "id": TARGET, "arn": result["DBInstanceArn"]},
        )
        db = None
        for _ in range(240):
            db = self.cli("rds", "describe-db-instances", "--db-instance-identifier", TARGET)[
                "DBInstances"
            ][0]
            if db["DBInstanceStatus"] == "available":
                break
            require(
                db["DBInstanceStatus"]
                in {
                    "creating",
                    "backing-up",
                    "modifying",
                    "storage-optimization",
                    "configuring-enhanced-monitoring",
                },
                "restore_nontransient_state_inspect",
            )
            time.sleep(10)
        require(
            db is not None and db["DBInstanceStatus"] == "available",
            "restore_wait_incomplete_inspect",
        )
        require(
            db["DBInstanceIdentifier"] == TARGET
            and db["DBInstanceArn"] == f"arn:aws:rds:{REGION}:{ACCOUNT}:db:{TARGET}"
            and db["Engine"] == "postgres"
            and db["EngineVersion"] == "17.11"
            and db["DBInstanceClass"] == "db.t4g.micro"
            and db["StorageType"] == "gp3"
            and db["AllocatedStorage"] == 20
            and db["StorageEncrypted"]
            and db["KmsKeyId"] == KEY
            and not db["PubliclyAccessible"]
            and not db["MultiAZ"]
            and db["DeletionProtection"]
            and db["DBSubnetGroup"]["DBSubnetGroupName"] == SUBNET
            and {s["VpcSecurityGroupId"] for s in db["VpcSecurityGroups"]} == {GROUP}
            and {p["DBParameterGroupName"] for p in db["DBParameterGroups"]} == {PARAMETERS},
            "restore_configuration_mismatch",
        )
        save(
            attempt / "restore-available.private.json",
            {
                "utc": utc(),
                "id": TARGET,
                "arn": db["DBInstanceArn"],
                "resource_id": db["DbiResourceId"],
                "endpoint": db["Endpoint"],
                "snapshot": SNAPSHOT,
                "key": KEY,
                "engine_version": db["EngineVersion"],
                "network_private_encrypted_protected": True,
                "parameter_groups": db["DBParameterGroups"],
                "database_name": db.get("DBName"),
                "sql_verified": False,
                "cleanup_authorized": False,
            },
        )
        # No ECS launch or SQL performed. Metadata evidence is input to a later verified payload.
        return TARGET


def verify_local(manifest_sha256: str):
    path = PACKET / "execution-manifest.json"
    require(digest(path) == manifest_sha256, "execution_manifest_changed")
    manifest = load(path)
    require(
        manifest["approval_reference"] == APPROVAL
        and manifest["approved_boundary_manifest_sha256"] == BOUNDARY_SHA,
        "approval_binding_mismatch",
    )
    require(
        digest(BOUNDARY / "boundary-manifest.json") == BOUNDARY_SHA,
        "approved_boundary_manifest_changed",
    )
    for name, expected in manifest["files_sha256"].items():
        target = (ROOT / name).resolve()
        require(
            target.is_relative_to(ROOT) and digest(target) == expected, "execution_source_changed"
        )
    for name, expected in load(BOUNDARY / "boundary-manifest.json")["files_sha256"].items():
        target = (BOUNDARY / name).resolve()
        require(
            target.is_relative_to(BOUNDARY) and digest(target) == expected,
            "boundary_artifact_changed",
        )
    require(
        (BOUNDARY / "foundation-runtime-boundary.template.json").stat().st_size <= 51_200,
        "template_size_changed",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--submit-approved-operations", action="store_true")
    parser.add_argument("--operator-label")
    parser.add_argument("--verifier-label")
    parser.add_argument("--local-check-only", action="store_true")
    args = parser.parse_args()
    attempt = PACKET / "attempt"
    try:
        verify_local(args.manifest_sha256)
        require(
            not any(k.startswith("AWS_ENDPOINT_URL") and v for k, v in os.environ.items()),
            "endpoint_override_rejected",
        )
        require(not (args.local_check_only and args.submit_approved_operations), "conflicting_mode")
        if args.local_check_only:
            print(json.dumps({"local_packet_verified": True, "aws_mutations": False}))
            return 0
        engine = Engine(args.submit_approved_operations)
        if args.submit_approved_operations:
            labels = [args.operator_label or "", args.verifier_label or ""]
            require(
                all(re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", x) for x in labels)
                and labels[0].casefold() != labels[1].casefold(),
                "distinct_attended_labels_required",
            )
            require(not attempt.exists(), "previous_attempt_recorded_inspect_without_retry")
        operator = engine.preflight()
        if not args.submit_approved_operations:
            print(json.dumps({"fresh_preflight": "PASS", "aws_mutations": False}))
            return 0
        attempt.mkdir()  # Atomic exclusive attempt claim before either submission.
        save(
            attempt / "approval-intent.json",
            {
                "utc": utc(),
                "approval": APPROVAL,
                "execution_manifest_sha256": args.manifest_sha256,
                "boundary_manifest_sha256": BOUNDARY_SHA,
                "operator_arn": operator,
                "operator_label": args.operator_label,
                "verifier_label": args.verifier_label,
                "scope": [
                    "create_boundary_change_set_only",
                    "restore_exact_snapshot_to_new_private_target",
                ],
            },
        )
        arn = engine.create_boundary(attempt, operator)
        print(
            json.dumps({"boundary_change_set_created_not_executed": True, "arn": arn}), flush=True
        )
        target = engine.restore(attempt, operator)
        completion = {
            "utc": utc(),
            "approved_operations_submitted_and_read_back": True,
            "boundary_change_set_arn": arn,
            "boundary_executed": False,
            "restore_id": target,
            "restore_available": True,
            "sql_verified": False,
            "migration_executed": False,
            "processing_activated": False,
            "restore_cleanup_requires_separate_approval": True,
        }
        save(attempt / "completion.json", completion)
        print(json.dumps(completion))
        return 0
    except Exception as error:
        label = str(error) if isinstance(error, Stop) else type(error).__name__
        report = {"stage3_a_stopped": True, "label": label, "inspect_without_blind_retry": True}
        if attempt.exists():
            save(attempt / ("stopped-" + uuid4().hex + ".json"), {"utc": utc(), **report})
        print(json.dumps(report))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
