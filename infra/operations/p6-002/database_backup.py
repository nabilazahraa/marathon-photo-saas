"""P6-002 attended restore drill on the hosted development stack.

Automated backups stay at 1 day (owner decision, nabilazahraa, 11 Dec 2026). Run with your own
identity (marathon-dev profile, exported), only under the drill's recorded production_aws
decision (docs/runbooks/operations.md):

    eval "$(aws configure export-credentials --profile marathon-dev --format env)"
    python database_backup.py drill-start                    (restore to a new temporary instance)
    python database_backup.py drill-status                   (repeat until available; timed)
    python database_backup.py drill-delete                   (delete the temporary instance)

The drill restores the latest restorable time into a new private instance
named marathonphotodev-drill-<time>, in the same subnets and security group, never public,
and records its timing in infra/.tools/p6-002-drill.json (not committed). Only an instance
this tool created (name prefix and tags) can be deleted by it.

Output is JSON with fixed labels and resource names only; never endpoints, secrets or values.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(1, str(HERE.parent / "p6-001"))

from release_deploy import aws, require_fresh_credentials  # noqa: E402

DATABASE = "marathonphotodev-database-v1"
DRILL_PREFIX = "marathonphotodev-drill-"
DRILL = re.compile(DRILL_PREFIX + r"[0-9]{12}")
DRILL_TAGS = [{"Key": "task", "Value": "P6-002"}, {"Key": "purpose", "Value": "restore-drill"}]
RECORD = ROOT / "infra/.tools/p6-002-drill.json"


def require(value: object, label: str) -> None:
    if not value:
        raise ValueError(label)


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
    for name in ("drill-start", "drill-status", "drill-delete"):
        sub.add_parser(name)
    args = parser.parse_args()
    session, config = aws()
    actions = {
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
