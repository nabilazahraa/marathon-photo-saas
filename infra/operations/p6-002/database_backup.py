"""P6-002 attended database backup steps on the hosted development stack.

Run with your own identity (marathon-dev profile, exported), each step only under its recorded
production_aws decision (docs/runbooks/operations.md):

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python database_backup.py retention-changeset           (read + one change set; no change)
    python database_backup.py retention-execute NAME        (the change: 1 -> 3 days)
    python database_backup.py drill-start                    (restore to a new temporary instance)
    python database_backup.py drill-status                   (repeat until available; timed)
    python database_backup.py drill-delete                   (delete the temporary instance)

The retention change set reuses the Database stack's live template with exactly one property
changed (BackupRetentionPeriod 1 -> 3 on the database) and every parameter unchanged; it may
change nothing else. The drill restores the latest restorable time into a new private instance
named marathonphotodev-drill-<time>, in the same subnets and security group, never public,
and records its timing in infra/.tools/p6-002-drill.json (not committed). Only an instance
this tool created (name prefix and tags) can be deleted by it.

Output is JSON with fixed labels and resource names only; never endpoints, secrets or values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(1, str(HERE.parent / "p6-001"))

from release_deploy import aws, change_set_changes, require_fresh_credentials  # noqa: E402

STACK = "MarathonPhotoDevDatabase"
DATABASE = "marathonphotodev-database-v1"
LOGICAL_ID = "DatabaseB269D8BB"
BEFORE, AFTER = 1, 3
CHANGE_SET = re.compile(r"p6-002-retention-[0-9a-f]{8}")
DRILL_PREFIX = "marathonphotodev-drill-"
DRILL = re.compile(DRILL_PREFIX + r"[0-9]{12}")
DRILL_TAGS = [{"Key": "task", "Value": "P6-002"}, {"Key": "purpose", "Value": "restore-drill"}]
RECORD = ROOT / "infra/.tools/p6-002-drill.json"
MAX_TEMPLATE_BODY = 51_200


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


# --- retention -------------------------------------------------------------------------------


def stack(cf: Any) -> dict[str, Any]:
    found: dict[str, Any] = cf.describe_stacks(StackName=STACK)["Stacks"][0]
    require(found["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}, "stack_not_stable")
    return found


def live_template(cf: Any, change_set: str | None = None) -> dict[str, Any]:
    kwargs = {"StackName": STACK, "TemplateStage": "Original"}
    if change_set:
        kwargs = {"StackName": STACK, "ChangeSetName": change_set}
    body = cf.get_template(**kwargs)["TemplateBody"]
    result: dict[str, Any] = json.loads(body) if isinstance(body, str) else body
    require(isinstance(result, dict), "template_not_json")
    return result


def with_retention(template: dict[str, Any], days: int) -> dict[str, Any]:
    """The template with the database's retention set to `days`; nothing else differs."""
    databases = [
        key
        for key, value in template.get("Resources", {}).items()
        if value.get("Type") == "AWS::RDS::DBInstance"
    ]
    require(databases == [LOGICAL_ID], "database_resource_binding")
    result: dict[str, Any] = json.loads(canonical(template))
    properties = result["Resources"][LOGICAL_ID]["Properties"]
    require(properties.get("DBInstanceIdentifier") == DATABASE, "database_identifier")
    properties["BackupRetentionPeriod"] = days
    return result


def retention_changeset(session: Any, config: Any) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    current = stack(cf)
    template = live_template(cf)
    properties = template["Resources"][LOGICAL_ID]["Properties"]
    require(properties.get("BackupRetentionPeriod") == BEFORE, "retention_not_one_day")
    require(properties.get("DeletionProtection") is True, "deletion_protection")
    body = canonical(with_retention(template, AFTER))
    require(len(body) <= MAX_TEMPLATE_BODY, "template_too_large")
    name = f"p6-002-retention-{secrets.token_hex(4)}"
    request: dict[str, Any] = {
        "StackName": STACK,
        "ChangeSetName": name,
        "ChangeSetType": "UPDATE",
        "TemplateBody": body.decode(),
        "Parameters": [
            {"ParameterKey": p["ParameterKey"], "UsePreviousValue": True}
            for p in current.get("Parameters", [])
        ],
        "Capabilities": ["CAPABILITY_NAMED_IAM"],
        "Description": "P6-002 database backup retention 1 -> 3 days",
    }
    if current.get("RoleARN"):
        request["RoleARN"] = current["RoleARN"]
    created = cf.create_change_set(**request)
    deadline = time.monotonic() + 180
    while True:
        change, changes, details = change_set_changes(cf, STACK, created["Id"])
        if change["Status"] not in {"CREATE_PENDING", "CREATE_IN_PROGRESS"}:
            break
        require(time.monotonic() < deadline, "change_set_deadline")
        time.sleep(3)
    require(change["Status"] == "CREATE_COMPLETE", "change_set_failed_inspect_in_console")
    clean = only_retention(changes, details)
    return {
        "changeSetName": name,
        "changes": {k: {"action": a, "replacement": r} for k, (a, r) in sorted(changes.items())},
        "onlyRetention": clean,
        "nextIfReviewed": f"retention-execute {name}" if clean else None,
    }


def only_retention(changes: dict[str, tuple[str, str]], details: dict[str, list[Any]]) -> bool:
    """Exactly one in-place change of the database, and only its backup retention."""
    if changes != {LOGICAL_ID: ("Modify", "False")}:
        return False
    targets = details.get(LOGICAL_ID) or []
    return bool(targets) and all(
        d.get("Target", {}).get("Attribute") == "Properties"
        and d.get("Target", {}).get("Name") == "BackupRetentionPeriod"
        for d in targets
    )


def retention_execute(session: Any, config: Any, name: str) -> dict[str, Any]:
    require(CHANGE_SET.fullmatch(name), "change_set_name")
    require_fresh_credentials()
    cf = session.client("cloudformation", config=config)
    current = stack(cf)
    template = live_template(cf)
    require(
        template["Resources"][LOGICAL_ID]["Properties"].get("BackupRetentionPeriod") == BEFORE,
        "retention_not_one_day",
    )
    change, changes, details = change_set_changes(cf, STACK, name)
    require(
        change["Status"] == "CREATE_COMPLETE" and change["ExecutionStatus"] == "AVAILABLE",
        "change_set_not_executable",
    )
    require(only_retention(changes, details), "change_set_not_as_expected")
    require(
        sha(live_template(cf, name)) == sha(with_retention(template, AFTER)), "change_set_template"
    )
    previous = {p["ParameterKey"]: p.get("ParameterValue") for p in current.get("Parameters", [])}
    proposed = {p["ParameterKey"]: p.get("ParameterValue") for p in change.get("Parameters", [])}
    require(set(proposed) == set(previous), "change_set_parameters")
    require(proposed == previous, "change_set_parameter_values")
    cf.execute_change_set(StackName=STACK, ChangeSetName=name)
    return retention_wait(session, config)


def retention_wait(session: Any, config: Any) -> dict[str, Any]:
    cf = session.client("cloudformation", config=config)
    deadline = time.monotonic() + 1800
    while True:
        status = cf.describe_stacks(StackName=STACK)["Stacks"][0]["StackStatus"]
        if not status.endswith("_IN_PROGRESS"):
            break
        require(time.monotonic() < deadline, "still_in_progress_run_again")
        time.sleep(15)
    require(status == "UPDATE_COMPLETE", "stack_update_failed_inspect_without_retry")
    db = database(session, config, DATABASE)
    require(db["BackupRetentionPeriod"] == AFTER, "retention_readback")
    require(db["DeletionProtection"] is True, "deletion_protection_readback")
    return {"status": status, "backupRetentionDays": db["BackupRetentionPeriod"]}


# --- restore drill -----------------------------------------------------------------------------


def database(session: Any, config: Any, identifier: str) -> dict[str, Any]:
    rds = session.client("rds", config=config)
    found = rds.describe_db_instances(DBInstanceIdentifier=identifier)["DBInstances"]
    require(len(found) == 1, "database_not_found")
    result: dict[str, Any] = found[0]
    return result


def now() -> datetime:
    return datetime.now(UTC)


def drill_start(session: Any, config: Any) -> dict[str, Any]:
    require_fresh_credentials()
    require(not RECORD.exists(), "drill_record_exists_delete_the_last_drill_first")
    source = database(session, config, DATABASE)
    require(source["DBInstanceStatus"] == "available", "source_not_available")
    require(source["BackupRetentionPeriod"] >= 1, "source_has_no_backups")
    started = now()
    target = DRILL_PREFIX + started.strftime("%Y%m%d%H%M")
    groups = [g["VpcSecurityGroupId"] for g in source["VpcSecurityGroups"]]
    parameter_groups = [g["DBParameterGroupName"] for g in source["DBParameterGroups"]]
    require(len(groups) == 1 and len(parameter_groups) == 1, "source_network_binding")
    rds = session.client("rds", config=config)
    rds.restore_db_instance_to_point_in_time(
        SourceDBInstanceIdentifier=DATABASE,
        TargetDBInstanceIdentifier=target,
        UseLatestRestorableTime=True,
        DBInstanceClass=source["DBInstanceClass"],
        DBSubnetGroupName=source["DBSubnetGroup"]["DBSubnetGroupName"],
        VpcSecurityGroupIds=groups,
        DBParameterGroupName=parameter_groups[0],
        PubliclyAccessible=False,
        MultiAZ=False,
        DeletionProtection=False,
        AutoMinorVersionUpgrade=False,
        CopyTagsToSnapshot=False,
        Tags=DRILL_TAGS,
    )
    record = {
        "target": target,
        "startedAt": started.isoformat(),
        "latestRestorableTime": str(source.get("LatestRestorableTime")),
    }
    RECORD.parent.mkdir(exist_ok=True)
    RECORD.write_text(json.dumps(record, indent=1) + "\n")
    return {"drillStarted": True, **record}


def load_drill() -> dict[str, Any]:
    require(RECORD.exists(), "no_drill_record")
    record: dict[str, Any] = json.loads(RECORD.read_text())
    require(DRILL.fullmatch(str(record.get("target"))), "drill_target_name")
    return record


def drill_status(session: Any, config: Any) -> dict[str, Any]:
    record = load_drill()
    db = database(session, config, record["target"])
    require_drill(session, config, db)
    status = db["DBInstanceStatus"]
    result: dict[str, Any] = {"target": record["target"], "status": status}
    if status == "available":
        if "availableAt" not in record:
            record["availableAt"] = now().isoformat()
            RECORD.write_text(json.dumps(record, indent=1) + "\n")
        started = datetime.fromisoformat(record["startedAt"])
        available = datetime.fromisoformat(record["availableAt"])
        source = database(session, config, DATABASE)
        result.update(
            restoreMinutes=round((available - started).total_seconds() / 60, 1),
            engineVersionMatches=db["EngineVersion"] == source["EngineVersion"],
            storageEncrypted=db["StorageEncrypted"],
            publiclyAccessible=db["PubliclyAccessible"],
            nextIfRecorded="drill-delete",
        )
    return result


def require_drill(session: Any, config: Any, db: dict[str, Any]) -> None:
    """Only an instance this tool created: drill name, drill tags, never the source."""
    require(DRILL.fullmatch(db["DBInstanceIdentifier"]), "not_a_drill_instance")
    require(db["DBInstanceIdentifier"] != DATABASE, "never_the_source")
    rds = session.client("rds", config=config)
    tags = rds.list_tags_for_resource(ResourceName=db["DBInstanceArn"])["TagList"]
    require(all(tag in tags for tag in DRILL_TAGS), "drill_tags")
    require(db["PubliclyAccessible"] is False, "drill_public")


def drill_delete(session: Any, config: Any) -> dict[str, Any]:
    record = load_drill()
    db = database(session, config, record["target"])
    require_drill(session, config, db)
    require(db.get("DeletionProtection") is False, "drill_protected")
    rds = session.client("rds", config=config)
    rds.delete_db_instance(
        DBInstanceIdentifier=record["target"],
        SkipFinalSnapshot=True,
        DeleteAutomatedBackups=True,
    )
    RECORD.rename(RECORD.with_name(f"p6-002-drill-{record['target'][-12:]}-deleted.json"))
    return {"target": record["target"], "deleteRequested": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("retention-changeset")
    sub.add_parser("retention-execute").add_argument("name")
    sub.add_parser("retention-wait")
    for name in ("drill-start", "drill-status", "drill-delete"):
        sub.add_parser(name)
    args = parser.parse_args()
    session, config = aws()
    actions = {
        "retention-changeset": lambda: retention_changeset(session, config),
        "retention-execute": lambda: retention_execute(session, config, args.name),
        "retention-wait": lambda: retention_wait(session, config),
        "drill-start": lambda: drill_start(session, config),
        "drill-status": lambda: drill_status(session, config),
        "drill-delete": lambda: drill_delete(session, config),
    }
    print(json.dumps(actions[args.action](), indent=1, sort_keys=True, default=str))


def safe_main() -> None:
    """Print only a fixed label or AWS error code; never request values or messages."""
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:
        response = getattr(error, "response", None)
        code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
        text = str(error)
        label = (
            text
            if isinstance(error, ValueError) and re.fullmatch(r"[a-z0-9_]+", text)
            else type(error).__name__
        )
        shown = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9]{1,80}", code) else None
        print(json.dumps({"completed": False, "label": label, "awsErrorCode": shown}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    safe_main()
