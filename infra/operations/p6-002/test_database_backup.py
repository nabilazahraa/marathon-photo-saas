"""P6-002 database backup tool tests. No AWS calls: local fakes only."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import database_backup as backup

DB_ARN = "arn:aws:rds:us-east-1:089296488629:db:"


def template(days: int = 1) -> dict[str, Any]:
    return {
        "Parameters": {"BootstrapVersion": {"Type": "AWS::SSM::Parameter::Value<String>"}},
        "Resources": {
            backup.LOGICAL_ID: {
                "Type": "AWS::RDS::DBInstance",
                "Properties": {
                    "DBInstanceIdentifier": backup.DATABASE,
                    "BackupRetentionPeriod": days,
                    "DeletionProtection": True,
                },
            },
            "DatabaseSubnetGroup7D60F180": {"Type": "AWS::RDS::DBSubnetGroup", "Properties": {}},
        },
    }


class FakeCf:
    def __init__(self) -> None:
        self.template = template()
        self.requests: list[dict[str, Any]] = []
        self.changes = [backup.LOGICAL_ID]
        self.detail_name = "BackupRetentionPeriod"
        self.executed: list[str] = []
        self.parameter = "x"

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        assert StackName == backup.STACK
        return {
            "Stacks": [
                {
                    "StackStatus": "UPDATE_COMPLETE",
                    "RoleARN": "arn:aws:iam::089296488629:role/cdk-hnb659fds-cfn-exec-role",
                    "Parameters": [{"ParameterKey": "BootstrapVersion", "ParameterValue": "x"}],
                }
            ]
        }

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            return {"TemplateBody": self.requests[-1]["TemplateBody"]}
        return {"TemplateBody": json.dumps(self.template)}

    def create_change_set(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {"Id": request["ChangeSetName"]}

    def describe_change_set(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "Parameters": [{"ParameterKey": "BootstrapVersion", "ParameterValue": self.parameter}],
            "Changes": [
                {
                    "ResourceChange": {
                        "LogicalResourceId": c,
                        "Action": "Modify",
                        "Replacement": "False",
                        "Details": [
                            {"Target": {"Attribute": "Properties", "Name": self.detail_name}}
                        ],
                    }
                }
                for c in self.changes
            ],
        }

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)


class FakeRds:
    def __init__(self) -> None:
        self.instances: dict[str, dict[str, Any]] = {
            backup.DATABASE: self.instance(backup.DATABASE)
        }
        self.tags: dict[str, list[dict[str, str]]] = {}
        self.restored: list[dict[str, Any]] = []
        self.deleted: list[dict[str, Any]] = []

    @staticmethod
    def instance(name: str, **changes: Any) -> dict[str, Any]:
        value = {
            "DBInstanceIdentifier": name,
            "DBInstanceArn": DB_ARN + name,
            "DBInstanceStatus": "available",
            "BackupRetentionPeriod": 1,
            "DeletionProtection": True,
            "DBInstanceClass": "db.t4g.micro",
            "DBSubnetGroup": {"DBSubnetGroupName": "marathonphotodev-subnets-v1"},
            "VpcSecurityGroups": [{"VpcSecurityGroupId": "sg-1"}],
            "DBParameterGroups": [{"DBParameterGroupName": "marathonphotodev-postgres17-v1"}],
            "EngineVersion": "17.11",
            "StorageEncrypted": True,
            "PubliclyAccessible": False,
        }
        value.update(changes)
        return value

    def describe_db_instances(self, DBInstanceIdentifier: str) -> dict[str, Any]:
        found = self.instances.get(DBInstanceIdentifier)
        return {"DBInstances": [found] if found else []}

    def restore_db_instance_to_point_in_time(self, **request: Any) -> None:
        self.restored.append(request)
        name = request["TargetDBInstanceIdentifier"]
        self.instances[name] = self.instance(
            name, DBInstanceStatus="creating", DeletionProtection=False
        )
        self.tags[DB_ARN + name] = request["Tags"]

    def list_tags_for_resource(self, ResourceName: str) -> dict[str, Any]:
        return {"TagList": self.tags.get(ResourceName, [])}

    def delete_db_instance(self, **request: Any) -> None:
        self.deleted.append(request)


class Session:
    def __init__(self) -> None:
        self.cf, self.rds = FakeCf(), FakeRds()

    def client(self, name: str, config: Any = None) -> Any:
        return {"cloudformation": self.cf, "rds": self.rds}[name]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tools = backup.ROOT / "infra/.tools"
        tools.mkdir(exist_ok=True)
        directory = Path(tempfile.mkdtemp(dir=tools))
        self.addCleanup(shutil.rmtree, directory)
        for patch in (
            mock.patch.object(backup, "RECORD", directory / "drill.json"),
            mock.patch.object(backup, "require_fresh_credentials", lambda *a: None),
            mock.patch.object(backup.time, "sleep", lambda s: None),
        ):
            patch.start()
            self.addCleanup(patch.stop)


class Retention(Base):
    def test_change_set_changes_only_the_retention(self) -> None:
        session = Session()
        result = backup.retention_changeset(session, None)
        self.assertTrue(result["onlyRetention"])
        request = session.cf.requests[-1]
        body = json.loads(request["TemplateBody"])
        self.assertEqual(body, template(3))
        self.assertEqual(
            request["Parameters"], [{"ParameterKey": "BootstrapVersion", "UsePreviousValue": True}]
        )
        self.assertEqual(
            request["RoleARN"], session.cf.describe_stacks(backup.STACK)["Stacks"][0]["RoleARN"]
        )
        self.assertEqual(session.cf.executed, [])

    def test_execute_rechecks_and_reads_back(self) -> None:
        session = Session()
        name = backup.retention_changeset(session, None)["changeSetName"]
        session.rds.instances[backup.DATABASE]["BackupRetentionPeriod"] = 3
        result = backup.retention_execute(session, None, name)
        self.assertEqual(session.cf.executed, [name])
        self.assertEqual(result["backupRetentionDays"], 3)

    def test_refusals(self) -> None:
        session = Session()
        name = backup.retention_changeset(session, None)["changeSetName"]
        session.cf.changes = [backup.LOGICAL_ID, "DatabaseSubnetGroup7D60F180"]
        with self.assertRaisesRegex(ValueError, "^change_set_not_as_expected$"):
            backup.retention_execute(session, None, name)
        session.cf.changes = [backup.LOGICAL_ID]
        session.cf.detail_name = "DeletionProtection"
        with self.assertRaisesRegex(ValueError, "^change_set_not_as_expected$"):
            backup.retention_execute(session, None, name)
        session.cf.detail_name = "BackupRetentionPeriod"
        session.cf.parameter = "changed"
        with self.assertRaisesRegex(ValueError, "^change_set_parameter_values$"):
            backup.retention_execute(session, None, name)
        session.cf.parameter = "x"
        with self.assertRaisesRegex(ValueError, "^change_set_name$"):
            backup.retention_execute(session, None, "other-name")
        session.cf.template = template(3)
        with self.assertRaisesRegex(ValueError, "^retention_not_one_day$"):
            backup.retention_changeset(session, None)
        self.assertEqual(session.cf.executed, [])

    def test_template_must_have_exactly_the_one_database(self) -> None:
        extra = template()
        extra["Resources"]["Other"] = {"Type": "AWS::RDS::DBInstance", "Properties": {}}
        with self.assertRaisesRegex(ValueError, "^database_resource_binding$"):
            backup.with_retention(extra, 7)


class Drill(Base):
    def test_start_status_delete(self) -> None:
        session = Session()
        started = backup.drill_start(session, None)
        request = session.rds.restored[-1]
        self.assertRegex(request["TargetDBInstanceIdentifier"], r"^marathonphotodev-drill-\d{12}$")
        self.assertIs(request["PubliclyAccessible"], False)
        self.assertTrue(request["UseLatestRestorableTime"])
        self.assertEqual(request["SourceDBInstanceIdentifier"], backup.DATABASE)
        self.assertEqual(backup.drill_status(session, None)["status"], "creating")
        session.rds.instances[started["target"]]["DBInstanceStatus"] = "available"
        status = backup.drill_status(session, None)
        self.assertIn("restoreMinutes", status)
        self.assertTrue(status["engineVersionMatches"])
        backup.drill_delete(session, None)
        self.assertEqual(session.rds.deleted[-1]["DBInstanceIdentifier"], started["target"])
        self.assertTrue(session.rds.deleted[-1]["SkipFinalSnapshot"])
        self.assertFalse(backup.RECORD.exists())

    def test_never_deletes_the_source_or_an_untagged_instance(self) -> None:
        session = Session()
        backup.RECORD.write_text(json.dumps({"target": backup.DATABASE}))
        with self.assertRaisesRegex(ValueError, "^drill_target_name$"):
            backup.drill_delete(session, None)
        name = backup.DRILL_PREFIX + "202612110000"
        session.rds.instances[name] = FakeRds.instance(name, DeletionProtection=False)
        backup.RECORD.write_text(json.dumps({"target": name, "startedAt": "x"}))
        with self.assertRaisesRegex(ValueError, "^drill_tags$"):
            backup.drill_delete(session, None)
        self.assertEqual(session.rds.deleted, [])

    def test_a_public_or_protected_drill_instance_is_not_deleted(self) -> None:
        for change, label in (
            ({"PubliclyAccessible": True}, "drill_public"),
            ({"DeletionProtection": True}, "drill_protected"),
        ):
            session = Session()
            target = backup.drill_start(session, None)["target"]
            session.rds.instances[target].update(change)
            with self.assertRaisesRegex(ValueError, f"^{label}$"):
                backup.drill_delete(session, None)
            self.assertEqual(session.rds.deleted, [])
            backup.RECORD.unlink()

    def test_source_must_be_available_with_backups(self) -> None:
        session = Session()
        session.rds.instances[backup.DATABASE]["BackupRetentionPeriod"] = 0
        with self.assertRaisesRegex(ValueError, "^source_has_no_backups$"):
            backup.drill_start(session, None)
        self.assertEqual(session.rds.restored, [])

    def test_one_drill_at_a_time(self) -> None:
        session = Session()
        backup.drill_start(session, None)
        with self.assertRaisesRegex(
            ValueError, "^drill_record_exists_delete_the_last_drill_first$"
        ):
            backup.drill_start(session, None)


if __name__ == "__main__":
    unittest.main()
