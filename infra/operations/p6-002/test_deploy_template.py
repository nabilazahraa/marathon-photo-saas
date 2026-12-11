"""Tests of the attended HostedRuntime template update. No AWS calls: local fakes only."""

from __future__ import annotations

import json
import unittest
from typing import Any

import deploy_template as tool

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

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        params = [{"ParameterKey": k, "ParameterValue": v} for k, v in self.values.items()]
        return {"Stacks": [{"StackStatus": self.status, "Parameters": params}]}

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        body = (
            json.loads(self.request["TemplateBody"]) if "ChangeSetName" in kwargs else self.template
        )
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
        }

    def delete_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.deleted.append(ChangeSetName)

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)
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


if __name__ == "__main__":
    unittest.main()
