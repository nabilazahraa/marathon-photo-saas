"""Tests of the attended HostedRuntime template update. No AWS calls: local fakes only."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import deploy_template as tool
import pipeline_templates

OLD = json.loads(
    (tool.HERE.parent / "p5-007/release/HostedRuntime.release.template.json").read_bytes()
)
NEW = json.loads((tool.HERE / "release/HostedRuntime.release.template.json").read_bytes())


class Cf:
    def __init__(self) -> None:
        self.template = OLD
        self.values = {
            k: ("****" if v.get("NoEcho") else "v-" + k) for k, v in OLD["Parameters"].items()
        }
        self.changes: list[dict[str, Any]] = []
        self.proposed_override: dict[str, str] = {}
        self.request: dict[str, Any] = {}
        self.deleted: list[str] = []
        self.executed: list[str] = []
        self.status = "UPDATE_COMPLETE"
        self.after_status = "UPDATE_COMPLETE"
        self.change_set_override: dict[str, Any] = {}
        self.change_set_template: Any = None

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        params = [{"ParameterKey": k, "ParameterValue": v} for k, v in self.values.items()]
        return {"Stacks": [{"StackStatus": self.status, "Parameters": params}]}

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            body = self.change_set_template or json.loads(self.request["TemplateBody"])
        else:
            body = self.template
        return {"TemplateBody": json.dumps(body)}

    def create_change_set(self, **request: Any) -> dict[str, Any]:
        self.request = request
        return {"Id": request["ChangeSetName"]}

    def describe_change_set(self, **kwargs: Any) -> dict[str, Any]:
        values = {**self.values, **self.proposed_override}
        return {
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in values.items()],
            "Changes": self.changes,
            "RoleARN": self.request.get("RoleARN"),
            "Description": self.request.get("Description"),
            **self.change_set_override,
        }

    def delete_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.deleted.append(ChangeSetName)

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)
        self.status = self.after_status
        if self.after_status == "UPDATE_COMPLETE":
            self.template = json.loads(self.request["TemplateBody"])


class Session:
    def __init__(self) -> None:
        self.cf = Cf()

    def client(self, name: str, config: Any = None) -> Any:
        assert name == "cloudformation"
        return self.cf


class TemplateUpdate(unittest.TestCase):
    def test_only_the_parameter_definition_changes(self) -> None:
        self.assertEqual(
            {k for k in OLD["Parameters"] if OLD["Parameters"][k] != NEW["Parameters"][k]},
            {"Phase4PreviousApiTaskArn"},
        )
        self.assertEqual(
            {k: v for k, v in OLD.items() if k != "Parameters"},
            {k: v for k, v in NEW.items() if k != "Parameters"},
        )
        import re

        pattern = NEW["Parameters"]["Phase4PreviousApiTaskArn"]["AllowedPattern"]
        for arn in (
            "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:8",
            "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:5",
        ):
            self.assertRegex(arn, pattern)
        for arn in (
            "arn:aws:ecs:us-east-1:089296488629:task-definition/other:8",
            "arn:aws:ecs:us-east-1:111111111111:task-definition/marathon-photo-dev-api:8",
        ):
            self.assertIsNone(re.fullmatch(pattern, arn))

    def test_changeset_then_execute(self) -> None:
        session = Session()
        result = tool.changeset(session, None, "P6-002-TEMPLATE-20261211")
        self.assertEqual(result["resourceChanges"], 0)
        request = session.cf.request
        self.assertTrue(all(p["UsePreviousValue"] for p in request["Parameters"]))
        self.assertEqual(json.loads(request["TemplateBody"]), NEW)
        self.assertTrue(request["RoleARN"].endswith("MarathonPhotoDev-HostedExecution"))
        self.assertEqual(tool.execute(session, None, result["changeSet"])["updated"], True)
        self.assertEqual(session.cf.template, NEW)

    def test_refusals_delete_the_change_set(self) -> None:
        for change, label in (
            (
                lambda cf: setattr(
                    cf,
                    "changes",
                    [
                        {
                            "ResourceChange": {
                                "LogicalResourceId": "ApiTask",
                                "Action": "Modify",
                                "Replacement": "True",
                            }
                        }
                    ],
                ),
                "change_set_has_resource_changes",
            ),
            (
                lambda cf: cf.proposed_override.update({"Phase4ActivateApi": "false"}),
                "parameter_value",
            ),
            (lambda cf: cf.proposed_override.update({"Extra": "x"}), "parameter_keys"),
            (lambda cf: setattr(cf, "change_set_template", OLD), "template"),
            (
                lambda cf: cf.change_set_override.update({"RoleARN": "arn:aws:iam::1:role/x"}),
                "change_set_role",
            ),
            (
                lambda cf: cf.change_set_override.update({"Description": "x"}),
                "change_set_reference",
            ),
            (lambda cf: cf.change_set_override.update({"Status": "FAILED"}), "change_set_failed"),
        ):
            session = Session()
            change(session.cf)
            with self.assertRaisesRegex(ValueError, f"^{label}$"):
                tool.changeset(session, None, "P6-002-TEMPLATE-20261211")
            self.assertEqual(len(session.cf.deleted), 1)
            self.assertEqual(session.cf.executed, [])

    def test_preconditions(self) -> None:
        session = Session()
        session.cf.template = NEW
        with self.assertRaisesRegex(ValueError, "^live_template_not_p5_007$"):
            tool.changeset(session, None, "P6-002-TEMPLATE-20261211")
        with self.assertRaisesRegex(ValueError, "^approval_reference$"):
            tool.changeset(Session(), None, "nope")
        with self.assertRaisesRegex(ValueError, "^change_set_name$"):
            tool.execute(Session(), None, "deploy-api-12345678")
        session = Session()
        session.cf.status = "UPDATE_IN_PROGRESS"
        with self.assertRaisesRegex(ValueError, "^stack_state$"):
            tool.changeset(session, None, "P6-002-TEMPLATE-20261211")
        self.assertEqual(session.cf.request, {})

    def test_execute_rechecks_and_reads_back(self) -> None:
        session = Session()
        name = tool.changeset(session, None, "P6-002-TEMPLATE-20261211")["changeSet"]
        session.cf.template = NEW  # someone updated the stack meanwhile
        with self.assertRaisesRegex(ValueError, "^live_template_not_p5_007$"):
            tool.execute(session, None, name)
        session.cf.template = OLD
        session.cf.change_set_template = OLD
        with self.assertRaisesRegex(ValueError, "^template$"):
            tool.execute(session, None, name)
        self.assertEqual(session.cf.executed, [])
        session.cf.change_set_template = None
        session.cf.after_status = "UPDATE_ROLLBACK_COMPLETE"
        with self.assertRaisesRegex(ValueError, "^stack_update_failed$"):
            tool.execute(session, None, name)

    def test_local_release_files_are_bound(self) -> None:
        with mock.patch.object(pipeline_templates, "stale", lambda: ["HostedRuntime"]):
            with self.assertRaisesRegex(ValueError, "^release_templates_stale$"):
                tool.changeset(Session(), None, "P6-002-TEMPLATE-20261211")
        with tempfile.TemporaryDirectory() as temp:
            here = Path(temp)
            shutil.copytree(tool.HERE / "release", here / "release")
            manifest = json.loads((here / "release/release.json").read_bytes())
            changed = json.loads(json.dumps(manifest))
            changed["stacks"]["HostedRuntime"]["baseSha256"] = "0" * 64
            (here / "release/release.json").write_text(json.dumps(changed))
            with mock.patch.object(tool, "NEW", here / "release/release.json"):
                with self.assertRaisesRegex(ValueError, "^manifest$"):
                    tool.changeset(Session(), None, "P6-002-TEMPLATE-20261211")
            (here / "release/HostedRuntime.release.template.json").write_text("{}")
            with mock.patch.object(tool, "HERE", here):
                with self.assertRaisesRegex(ValueError, "^template_file$"):
                    tool.changeset(Session(), None, "P6-002-TEMPLATE-20261211")


class Builder(unittest.TestCase):
    def base_copy(self, temp: str) -> Path:
        base = Path(temp) / "base"
        shutil.copytree(pipeline_templates.BASE, base)
        return base

    def test_base_templates_are_hash_bound(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = self.base_copy(temp)
            path = base / "Application.release.template.json"
            document = json.loads(path.read_bytes())
            document["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
            path.write_text(json.dumps(document))
            with mock.patch.object(pipeline_templates, "BASE", base):
                with self.assertRaisesRegex(ValueError, "^base_hash_mismatch:Application$"):
                    pipeline_templates.build()

    def test_base_parameter_must_be_the_reviewed_one(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = self.base_copy(temp)
            path = base / "HostedRuntime.release.template.json"
            document = json.loads(path.read_bytes())
            document["Parameters"]["Phase4PreviousApiTaskArn"]["AllowedValues"] = ["x"]
            path.write_text(json.dumps(document))
            manifest = json.loads((base / "release.json").read_bytes())
            manifest["stacks"]["HostedRuntime"]["releaseSha256"] = pipeline_templates.sha256(
                pipeline_templates.canonical(document)
            )
            (base / "release.json").write_text(json.dumps(manifest))
            with mock.patch.object(pipeline_templates, "BASE", base):
                with self.assertRaisesRegex(ValueError, "^base_parameter$"):
                    pipeline_templates.build()


if __name__ == "__main__":
    unittest.main()
