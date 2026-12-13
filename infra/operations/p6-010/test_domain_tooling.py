"""P6-010 release tooling tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

import domain_deploy as deploy
import domain_templates as templates

deploy.POLL = 0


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

    def test_both_hosted_runtime_templates_verify(self) -> None:
        self.assertNotEqual(deploy.template(), deploy.template(deploy.PREVIOUS))


HOSTED = deploy.manifest()["stacks"]["HostedRuntime"]["id"]
TASK = "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:9"
STORAGE_PARAMETERS = {"ApprovedDevAccount": "089296488629", "UploadOrigin": "http://localhost:3000"}


CORS = {
    "Evaluation": "Static",
    "ChangeSource": "ParameterReference",
    "CausingEntity": "UploadOrigin",
    "Target": {"Attribute": "Properties", "Name": "CorsConfiguration"},
}
ARN = {
    "Evaluation": "Dynamic",
    "ChangeSource": "ResourceAttribute",
    "CausingEntity": "Originals63BA965B.Arn",
    "Target": {"Attribute": "Properties", "Name": "PolicyDocument"},
}


class FakeCloudFormation:
    """Release stacks plus Storage; one change set at a time with the given changes."""

    def __init__(self, changes: dict[str, tuple[str, str]], hosted: str = "base") -> None:
        self.manifest = deploy.manifest()["stacks"]
        self.templates: dict[str, Any] = {
            b["id"]: load(templates.OUT, name) for name, b in self.manifest.items()
        }
        if hosted == "base":
            self.templates[HOSTED] = load(templates.BASE, "HostedRuntime")
        self.templates[deploy.STORAGE_STACK] = {
            "Parameters": {k: {"Type": "String"} for k in STORAGE_PARAMETERS},
            "Resources": {},
        }
        self.parameters: dict[str, dict[str, str]] = {
            b["id"]: {k: "value" for k in json.loads(deploy.template())["Parameters"]}
            for b in self.manifest.values()
        }
        self.parameters[deploy.STORAGE_STACK] = dict(STORAGE_PARAMETERS)
        self.status = {k: "UPDATE_COMPLETE" for k in self.parameters}
        self.updated = {k: "t0" for k in self.parameters}
        self.changes = changes
        self.change_status = "CREATE_COMPLETE"
        self.change_template: Any = None
        self.change_parameters: dict[str, str] | None = None
        self.after_status = "UPDATE_COMPLETE"
        self.after_template: Any = None
        self.request: dict[str, Any] = {}
        self.calls: list[str] = []
        self.delete_fails = False
        self.next_token: str | None = None
        self.details: dict[str, list[dict[str, Any]]] = {
            deploy.STORAGE_BUCKET: [CORS],
            deploy.STORAGE_POLICY: [ARN],
        }

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        return {
            "Stacks": [
                {
                    "StackStatus": self.status[StackName],
                    "LastUpdatedTime": self.updated[StackName],
                    "Parameters": [
                        {"ParameterKey": k, "ParameterValue": v}
                        for k, v in self.parameters[StackName].items()
                    ],
                }
            ]
        }

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            proposed = self.change_template or json.loads(self.request["TemplateBody"])
            return {"TemplateBody": json.dumps(proposed)}
        return {"TemplateBody": json.dumps(self.templates[StackName])}

    def create_change_set(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append("create")
        self.request = kwargs
        return {"Id": "id"}

    def describe_change_set(self, StackName: str, ChangeSetName: str) -> dict[str, Any]:
        values = dict(self.parameters[StackName])
        for p in self.request["Parameters"]:
            if "ParameterValue" in p:
                values[p["ParameterKey"]] = p["ParameterValue"]
        if self.change_parameters is not None:
            values = self.change_parameters
        paging = {"NextToken": self.next_token} if self.next_token else {}
        return {
            **paging,
            "Status": self.change_status,
            "ExecutionStatus": "AVAILABLE",
            "Parameters": [{"ParameterKey": k, "ParameterValue": v} for k, v in values.items()],
            "Changes": [
                {
                    "ResourceChange": {
                        "LogicalResourceId": k,
                        "Action": a,
                        "Replacement": r,
                        "Details": self.details.get(k, []),
                    }
                }
                for k, (a, r) in self.changes.items()
            ],
        }

    def delete_change_set(self, **kwargs: Any) -> None:
        self.calls.append("delete")
        if self.delete_fails:
            raise RuntimeError("throttled")

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.calls.append("execute")
        self.updated[StackName] = "t1"
        self.status[StackName] = self.after_status
        if StackName == deploy.STORAGE_STACK:
            self.parameters[StackName][deploy.UPLOAD_ORIGIN] = deploy.PUBLIC_WEB_ORIGIN
        elif self.after_status == "UPDATE_COMPLETE":
            self.templates[StackName] = self.after_template or json.loads(
                self.request["TemplateBody"]
            )

    def describe_stack_resource(self, **kwargs: Any) -> dict[str, Any]:
        return {"StackResourceDetail": {"PhysicalResourceId": TASK}}


class FakeEcs:
    def __init__(self) -> None:
        self.task = TASK

    def describe_services(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "services": [
                {
                    "taskDefinition": self.task,
                    "deployments": [{"rolloutState": "COMPLETED"}],
                }
            ]
        }


class Session:
    def __init__(self, cf: FakeCloudFormation) -> None:
        self.cf, self.ecs = cf, FakeEcs()

    def client(self, name: str) -> Any:
        return {"cloudformation": self.cf, "ecs": self.ecs}[name]


class Runtime(unittest.TestCase):
    def refused(self, session: Session, label: str, action: str = "apply") -> None:
        with self.assertRaises(deploy.Refused) as caught:
            deploy.ACTIONS[action](session)
        self.assertEqual(str(caught.exception), "refused: " + label)

    def test_plan_deletes_its_change_set(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        self.assertEqual(deploy.ACTIONS["plan"](Session(cf))["result"], "plan_ok")
        self.assertEqual(cf.calls, ["create", "delete"])
        self.assertTrue(all(p["UsePreviousValue"] for p in cf.request["Parameters"]))

    def test_apply_runs_the_expected_change_set(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        result = deploy.ACTIONS["apply"](Session(cf))
        self.assertEqual((result["result"], result["apiTask"]), ("applied", TASK))
        self.assertEqual(cf.calls, ["create", "execute"])
        self.assertEqual(cf.request["TemplateBody"], deploy.template().decode())
        self.assertEqual(deploy.ACTIONS["apply"](Session(cf))["result"], "already_applied")

    def test_rollback_sends_the_previous_template(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED, hosted="release")
        self.assertEqual(deploy.ACTIONS["rollback"](Session(cf))["result"], "applied")
        self.assertEqual(cf.request["TemplateBody"], deploy.template(deploy.PREVIOUS).decode())
        self.assertEqual(deploy.state(cf), "base")
        again = deploy.ACTIONS["rollback"](Session(cf))
        self.assertEqual(again["result"], "already_rolled_back")

    def test_refusals_delete_the_change_set(self) -> None:
        cases: list[tuple[str, Any]] = [
            (
                "change_set_not_as_expected",
                lambda cf: cf.changes.update(HttpApi=("Modify", "False")),
            ),
            ("change_set_not_as_expected", lambda cf: cf.changes.pop("ApiService")),
            ("change_set_failed", lambda cf: setattr(cf, "change_status", "FAILED")),
            (
                "change_set_template",
                lambda cf: setattr(cf, "change_template", load(templates.BASE, "HostedRuntime")),
            ),
            ("change_set_parameters", lambda cf: setattr(cf, "change_parameters", {})),
            (
                "parameter_value:Phase4ActivateApi",
                lambda cf: setattr(
                    cf,
                    "change_parameters",
                    {**cf.parameters[HOSTED], "Phase4ActivateApi": "false"},
                ),
            ),
        ]
        for label, mutate in cases:
            for action in ("plan", "apply"):
                cf = FakeCloudFormation(dict(deploy.ALLOWED))
                mutate(cf)
                self.refused(Session(cf), label, action)
                self.assertEqual(cf.calls, ["create", "delete"], (label, action))

    def test_a_failing_delete_keeps_the_refusal(self) -> None:
        cf = FakeCloudFormation({**deploy.ALLOWED, "HttpApi": ("Modify", "False")})
        cf.delete_fails = True
        self.refused(Session(cf), "change_set_not_as_expected")

    def test_stacks_must_be_stable_and_on_their_templates(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        cf.status[HOSTED] = "UPDATE_IN_PROGRESS"
        self.refused(Session(cf), "stack_not_stable:hostedruntime")
        cf = FakeCloudFormation(deploy.ALLOWED)
        application = deploy.manifest()["stacks"]["Application"]["id"]
        cf.templates[application] = copy.deepcopy(cf.templates[application])
        cf.templates[application]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        self.refused(Session(cf), "template:application")
        cf = FakeCloudFormation(deploy.ALLOWED)
        cf.templates[HOSTED]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        self.refused(Session(cf), "template:hostedruntime")
        cf = FakeCloudFormation(deploy.ALLOWED)
        cf.parameters[HOSTED]["Extra"] = "x"
        self.refused(Session(cf), "parameters")
        self.assertEqual(cf.calls, [])

    def test_a_failed_update_is_reported(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        cf.after_status = "UPDATE_ROLLBACK_COMPLETE"
        self.refused(Session(cf), "stack_status:UPDATE_ROLLBACK_COMPLETE")
        self.assertEqual(cf.calls, ["create", "execute"])

    def test_the_template_is_read_back(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        cf.after_template = load(templates.BASE, "HostedRuntime")
        self.refused(Session(cf), "template_readback")

    def test_the_service_must_finish_on_the_new_task(self) -> None:
        cf = FakeCloudFormation(deploy.ALLOWED)
        session = Session(cf)
        session.ecs.task = TASK.replace(":9", ":8")
        deploy.SERVICE_WAIT, saved = 0, deploy.SERVICE_WAIT
        try:
            self.refused(session, "service_rollout")
        finally:
            deploy.SERVICE_WAIT = saved


class UploadOrigin(unittest.TestCase):
    def test_plan_and_apply_change_only_the_parameter(self) -> None:
        cf = FakeCloudFormation(deploy.STORAGE_ALLOWED)
        self.assertEqual(deploy.ACTIONS["upload-origin-plan"](Session(cf))["result"], "plan_ok")
        self.assertEqual(cf.calls, ["create", "delete"])
        self.assertTrue(cf.request["UsePreviousTemplate"])
        sent = {p["ParameterKey"]: p for p in cf.request["Parameters"]}
        self.assertEqual(sent["UploadOrigin"]["ParameterValue"], "https://fotosho.co")
        self.assertTrue(sent["ApprovedDevAccount"]["UsePreviousValue"])
        self.assertEqual(deploy.ACTIONS["upload-origin"](Session(cf))["result"], "applied")
        again = deploy.ACTIONS["upload-origin"](Session(cf))
        self.assertEqual(again["result"], "already_applied")

    def test_any_other_change_is_refused(self) -> None:
        for changes in (
            {**deploy.STORAGE_ALLOWED, "Previews": ("Modify", "False")},
            {"Originals63BA965B": ("Modify", "True")},
            {deploy.STORAGE_POLICY: ("Modify", "False")},
        ):
            cf = FakeCloudFormation(changes)
            with self.assertRaises(deploy.Refused) as raised:
                deploy.ACTIONS["upload-origin"](Session(cf))
            self.assertEqual(str(raised.exception), "refused: change_set_not_as_expected")
            self.assertEqual(cf.calls, ["create", "delete"])

    def test_a_paged_change_list_is_refused(self) -> None:
        cf = FakeCloudFormation({deploy.STORAGE_BUCKET: ("Modify", "False")})
        cf.next_token = "more"
        with self.assertRaises(deploy.Refused) as raised:
            deploy.ACTIONS["upload-origin"](Session(cf))
        self.assertEqual(str(raised.exception), "refused: change_set_paged")
        self.assertEqual(cf.calls, ["create", "delete"])

    def test_the_policy_may_only_re_read_the_bucket_arn(self) -> None:
        bucket_only = {deploy.STORAGE_BUCKET: deploy.STORAGE_ALLOWED[deploy.STORAGE_BUCKET]}
        cf = FakeCloudFormation(bucket_only)
        self.assertEqual(deploy.ACTIONS["upload-origin-plan"](Session(cf))["result"], "plan_ok")
        for name, details, label in (
            (
                deploy.STORAGE_POLICY,
                [dict(ARN, Evaluation="Static")],
                "policy_change_not_dynamic_arn",
            ),
            (deploy.STORAGE_POLICY, [ARN, CORS], "policy_change_not_dynamic_arn"),
            (
                deploy.STORAGE_POLICY,
                [dict(ARN, CausingEntity="Previews1A2B3C4D.Arn")],
                "policy_change_not_dynamic_arn",
            ),
            (
                deploy.STORAGE_POLICY,
                [dict(ARN, ChangeSource="ParameterReference")],
                "policy_change_not_dynamic_arn",
            ),
            (
                deploy.STORAGE_POLICY,
                [dict(ARN, Target={"Attribute": "Tags", "Name": "PolicyDocument"})],
                "policy_change_not_dynamic_arn",
            ),
            (
                deploy.STORAGE_BUCKET,
                [CORS, dict(CORS, Target={"Name": "BucketName"})],
                "bucket_change_not_cors",
            ),
            (
                deploy.STORAGE_BUCKET,
                [dict(CORS, Target={"Attribute": "Tags", "Name": "CorsConfiguration"})],
                "bucket_change_not_cors",
            ),
            (deploy.STORAGE_BUCKET, [], "bucket_change_not_cors"),
        ):
            cf = FakeCloudFormation(deploy.STORAGE_ALLOWED)
            cf.details[name] = details
            with self.assertRaises(deploy.Refused) as raised:
                deploy.ACTIONS["upload-origin"](Session(cf))
            self.assertEqual(str(raised.exception), "refused: " + label)
            self.assertEqual(cf.calls, ["create", "delete"])


if __name__ == "__main__":
    unittest.main()
