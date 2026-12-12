"""P6-010 release tooling tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import json
import unittest
from typing import Any

import domain_deploy as deploy
import domain_templates as templates


def load(folder: Any, name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((folder / f"{name}.release.template.json").read_bytes())
    return result


def environment(document: dict[str, Any]) -> list[Any]:
    task = document["Resources"]["ApiTask"]["Properties"]
    result: list[Any] = task["ContainerDefinitions"][0]["Environment"]
    return result


class Templates(unittest.TestCase):
    def test_committed_outputs_are_current(self) -> None:
        self.assertEqual(templates.stale(), [])

    def test_only_the_allowed_origin_changes(self) -> None:
        for name in templates.STACKS:
            before, after = load(templates.BASE, name), load(templates.OUT, name)
            self.assertEqual(before.get("Parameters"), after.get("Parameters"), name)
            if name != "HostedRuntime":
                self.assertEqual(before, after, name)
        before = environment(load(templates.BASE, "HostedRuntime"))
        after = environment(load(templates.OUT, "HostedRuntime"))
        diff = [(b, a) for b, a in zip(before, after, strict=True) if b != a]
        self.assertEqual(
            diff,
            [
                (
                    {"Name": "MARATHON_ALLOWED_ORIGIN", "Value": {"Ref": "ParticipantWebOrigin"}},
                    {"Name": "MARATHON_ALLOWED_ORIGIN", "Value": "https://fotosho.co"},
                )
            ],
        )

    def test_manifest_moves_only_the_hosted_runtime(self) -> None:
        old = json.loads((templates.BASE / "release.json").read_bytes())["stacks"]
        new = deploy.manifest()["stacks"]
        for name in templates.STACKS:
            self.assertEqual(new[name]["baseSha256"], old[name]["releaseSha256"], name)
            self.assertEqual(new[name]["id"], old[name]["id"], name)
            self.assertEqual(new[name]["roleArn"], old[name]["roleArn"], name)
        self.assertNotEqual(
            new["HostedRuntime"]["releaseSha256"], old["HostedRuntime"]["releaseSha256"]
        )
        for name in ("SecurityFoundation", "Application"):
            self.assertEqual(new[name]["releaseSha256"], old[name]["releaseSha256"], name)


class FakeCloudFormation:
    """Stacks on their P6-010 base templates; one change set with the given changes."""

    def __init__(self, changes: dict[str, tuple[str, str]], applied: bool = False) -> None:
        self.manifest = deploy.manifest()["stacks"]
        self.templates = {
            b["id"]: load(
                templates.OUT if applied or name != "HostedRuntime" else templates.BASE, name
            )
            for name, b in self.manifest.items()
        }
        self.parameters = {k: "value" for k in json.loads(deploy.template())["Parameters"]}
        self.changes = changes
        self.calls: list[str] = []

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        return {
            "Stacks": [
                {
                    "StackStatus": "UPDATE_COMPLETE",
                    "Parameters": [
                        {"ParameterKey": k, "ParameterValue": v} for k, v in self.parameters.items()
                    ],
                }
            ]
        }

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            return {"TemplateBody": deploy.template().decode()}
        return {"TemplateBody": json.dumps(self.templates[StackName])}

    def create_change_set(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("create")
        assert all(p.get("UsePreviousValue") for p in kwargs["Parameters"])
        return {"Id": "id"}

    def describe_change_set(self, StackName: str, ChangeSetName: str) -> dict[str, Any]:
        return {
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "Parameters": [
                {"ParameterKey": k, "ParameterValue": v} for k, v in self.parameters.items()
            ],
            "Changes": [
                {"ResourceChange": {"LogicalResourceId": k, "Action": a, "Replacement": r}}
                for k, (a, r) in self.changes.items()
            ],
        }

    def delete_change_set(self, **kwargs: Any) -> None:
        self.calls.append("delete")

    def execute_change_set(self, **kwargs: Any) -> None:
        self.calls.append("execute")
        hosted = self.manifest["HostedRuntime"]["id"]
        self.templates[hosted] = load(templates.OUT, "HostedRuntime")


class Deploy(unittest.TestCase):
    def test_plan_deletes_its_change_set(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        self.assertEqual(deploy.apply(cf, execute=False)["result"], "plan_ok")
        self.assertEqual(cf.calls, ["create", "delete"])

    def test_apply_runs_the_expected_change_set(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        self.assertEqual(deploy.apply(cf, execute=True)["result"], "applied")
        self.assertEqual(cf.calls, ["create", "execute"])

    def test_unexpected_change_is_refused_and_deleted(self) -> None:
        cf = FakeCloudFormation({**deploy.ALLOWED, "HttpApi": ("Modify", "False")})
        with self.assertRaises(SystemExit):
            deploy.apply(cf, execute=True)
        self.assertEqual(cf.calls, ["create", "delete"])

    def test_already_applied_does_nothing(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED, applied=True)
        self.assertEqual(deploy.apply(cf, execute=True)["result"], "already_applied")
        self.assertEqual(cf.calls, [])


if __name__ == "__main__":
    unittest.main()
