"""P6-009 release tooling tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any
from unittest import mock

import staff_deploy as deploy
import staff_templates as templates

REFERENCE = "P6-009-20261212-TEST"
ISSUER = f"https://cognito-idp.us-east-1.amazonaws.com/{templates.USER_POOL_ID}"
POOL_ARN = f"arn:aws:cognito-idp:us-east-1:{deploy.ACCOUNT}:userpool/{templates.USER_POOL_ID}"


def committed(name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(
        (templates.OUT / f"{name}.release.template.json").read_bytes()
    )
    return result


def base(name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(
        (templates.BASE / f"{name}.release.template.json").read_bytes()
    )
    return result


class Templates(unittest.TestCase):
    def test_committed_outputs_are_current(self) -> None:
        self.assertEqual(templates.stale(), [])

    def test_only_the_listed_resources_change(self) -> None:
        for name, resources in templates.DELTAS.items():
            before, after = base(name), committed(name)
            changed = {
                k for k in after["Resources"] if before["Resources"].get(k) != after["Resources"][k]
            }
            self.assertEqual(changed, resources, name)
            self.assertEqual(before.get("Parameters"), after.get("Parameters"), name)

    def test_boundary_and_api_grant_only_the_two_actions_on_the_one_pool(self) -> None:
        boundary = committed("SecurityFoundation")["Resources"]["RuntimeBoundary"]
        added = [
            s
            for s in boundary["Properties"]["PolicyDocument"]["Statement"]
            if "cognito-idp" in json.dumps(s)
        ]
        self.assertEqual(added, [templates.BOUNDARY_STATEMENT])
        policy = committed("Application")["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"]
        granted = [
            s
            for s in policy["Properties"]["PolicyDocument"]["Statement"]
            if "cognito-idp" in json.dumps(s)
        ]
        self.assertEqual(granted, [templates.API_STATEMENT])
        for statement in (*added, *granted):
            self.assertEqual(statement["Effect"], "Allow")
            self.assertEqual(
                statement["Action"], ["cognito-idp:AdminGetUser", "cognito-idp:AdminCreateUser"]
            )
            self.assertNotIn("*", json.dumps(statement["Resource"]))

    def test_manifest_moves_each_stack_from_p6_002_to_p6_009(self) -> None:
        previous = json.loads((templates.LIVE / "release.json").read_bytes())
        release = deploy.manifest()
        for name in templates.STACKS:
            self.assertEqual(
                release["stacks"][name]["baseSha256"], previous["stacks"][name]["releaseSha256"]
            )
            body, _ = deploy.release_template(name)
            self.assertEqual(release["stacks"][name]["releaseSha256"], deploy.sha(body))
            self.assertEqual(
                release["stacks"][name]["supersededSha256"], templates.SUPERSEDED[name]
            )
            for key in ("id", "roleArn"):
                self.assertEqual(release["stacks"][name][key], previous["stacks"][name][key])

    def test_the_merged_read_statement_allows_exactly_the_two_it_replaces(self) -> None:
        def reads(template: dict[str, Any]) -> list[dict[str, Any]]:
            boundary = template["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]
            return [s for s in boundary["Statement"] if s["Action"] == ["s3:GetObject"]]

        before = {s["Sid"]: s for s in reads(base("SecurityFoundation"))}
        after = reads(committed("SecurityFoundation"))
        self.assertEqual(set(before), {"OriginalReads", "VariantReads"})
        self.assertEqual([s["Sid"] for s in after], ["ObjectReads"])
        resources = [before["OriginalReads"]["Resource"], *before["VariantReads"]["Resource"]]
        self.assertEqual(after[0]["Resource"], resources)
        self.assertEqual(after[0]["Condition"], before["OriginalReads"]["Condition"])
        self.assertEqual(after[0]["Effect"], "Allow")

        # Every other boundary statement is unchanged apart from the new StaffProvisioning.
        def others(template: dict[str, Any]) -> list[dict[str, Any]]:
            boundary = template["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]
            return [
                s
                for s in boundary["Statement"]
                if s.get("Sid")
                not in {"OriginalReads", "VariantReads", "ObjectReads", templates.SID}
            ]

        self.assertEqual(
            others(base("SecurityFoundation")), others(committed("SecurityFoundation"))
        )

    def test_the_release_fits_the_boundary_quota_from_the_live_template(self) -> None:
        live = json.loads(
            (templates.LIVE / "SecurityFoundation.release.template.json").read_bytes()
        )
        # Live RuntimeBoundary measured 12 Dec 2026: 5,680 characters (v10).
        self.assertLessEqual(5680 + deploy.boundary_growth(live), deploy.MANAGED_POLICY_LIMIT)

    def test_a_changed_base_is_refused(self) -> None:
        bases = {name: base(name) for name in templates.STACKS}
        outputs = templates.prepare(bases)
        outputs["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "resources_changed:Application"):
            templates.verify(bases, outputs)
        again = copy.deepcopy(templates.prepare(bases))
        with self.assertRaisesRegex(ValueError, "boundary_already_cognito"):
            templates.prepare(again)


class FakeCloudFormation:
    def __init__(self, states: dict[str, str]) -> None:
        self.manifest = deploy.manifest()
        self.ids = {b["id"]: name for name, b in self.manifest["stacks"].items()}
        self.templates = {
            name: committed(name) if state == "release" else base(name)
            for name, state in states.items()
        }
        self.parameters = {
            name: {key: "value-" + key for key in t.get("Parameters", {})}
            for name, t in self.templates.items()
        }
        self.parameters["HostedRuntime"]["CognitoIssuer"] = ISSUER
        self.requests: list[dict[str, Any]] = []
        self.change_entries: dict[str, tuple[str, str]] = {}
        self.change_template: dict[str, Any] | None = None
        self.executed: list[str] = []
        self.role_after_execute: str | None = None
        self.status: dict[str, str] = {}
        self.stack_roles: dict[str, str] = {}
        self.change_parameters: dict[str, str] | None = None
        self.after_execute: dict[str, Any] | None = None

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        name = self.ids[StackName]
        return {
            "Stacks": [
                {
                    "StackStatus": self.status.get(name, "UPDATE_COMPLETE"),
                    "RoleARN": self.stack_roles.get(name, self.manifest["stacks"][name]["roleArn"]),
                    "Parameters": [
                        {"ParameterKey": k, "ParameterValue": v}
                        for k, v in self.parameters[name].items()
                    ],
                }
            ]
        }

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            return {"TemplateBody": json.dumps(self.change_template)}
        return {"TemplateBody": json.dumps(self.templates[self.ids[StackName]])}

    def create_change_set(self, **request: Any) -> dict[str, str]:
        self.requests.append(request)
        name = self.ids[request["StackName"]]
        self.change_template = json.loads(request["TemplateBody"])
        self.change_entries = dict(deploy.STEPS[name])
        return {"Id": request["ChangeSetName"]}

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)
        assert self.change_template is not None
        self.templates[self.ids[StackName]] = self.after_execute or self.change_template
        if self.role_after_execute:
            self.stack_roles[self.ids[StackName]] = self.role_after_execute


class FakeIam:
    def __init__(self, released: bool, versions: int = 3) -> None:
        statements: list[dict[str, Any]] = [{"Sid": "Other", "Effect": "Allow", "Action": "s3:X"}]
        if released:
            statements.append({**templates.BOUNDARY_STATEMENT, "Resource": POOL_ARN})
        self.document = {"Version": "2012-10-17", "Statement": statements}
        self.versions = versions

    def list_policy_versions(self, PolicyArn: str) -> dict[str, Any]:
        return {
            "Versions": [
                {"VersionId": f"v{i}", "IsDefaultVersion": i == self.versions}
                for i in range(1, self.versions + 1)
            ]
        }

    def get_policy_version(self, PolicyArn: str, VersionId: str) -> dict[str, Any]:
        return {"PolicyVersion": {"Document": self.document}}


class FakeCognito:
    def describe_user_pool(self, UserPoolId: str) -> dict[str, Any]:
        assert UserPoolId == templates.USER_POOL_ID
        return {
            "UserPool": {
                "AdminCreateUserConfig": {
                    "AllowAdminCreateUserOnly": True,
                    "UnusedAccountValidityDays": 7,
                },
                "EmailConfiguration": {"EmailSendingAccount": "COGNITO_DEFAULT"},
                "UsernameAttributes": ["email"],
            }
        }


class Session:
    def __init__(self, states: dict[str, str], iam: FakeIam | None = None) -> None:
        self.cf = FakeCloudFormation(states)
        self.iam = iam or FakeIam(states["SecurityFoundation"] == "release")

    def client(self, service: str, config: Any = None) -> Any:
        return {"cloudformation": self.cf, "iam": self.iam, "cognito-idp": FakeCognito()}[service]


def changes(cf: FakeCloudFormation, stack: str, change: str) -> tuple[Any, Any, Any]:
    status = {
        "Status": "CREATE_COMPLETE",
        "ExecutionStatus": "AVAILABLE",
        "Description": cf.requests[-1]["Description"],
        "Parameters": [
            {"ParameterKey": k, "ParameterValue": v}
            for k, v in (
                cf.change_parameters
                if cf.change_parameters is not None
                else cf.parameters[cf.ids[stack]]
            ).items()
        ],
    }
    return status, cf.change_entries, None


BASE_STATES = {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "base"}


@mock.patch.object(deploy, "change_set_changes", changes)
@mock.patch.object(deploy, "require_fresh_credentials", lambda *a: None)
@mock.patch.object(deploy, "credential_seconds", lambda: 3600.0)
class Steps(unittest.TestCase):
    def test_preflight_on_the_base_reports_quota_and_next_step(self) -> None:
        result = deploy.preflight(Session(BASE_STATES), None)
        self.assertEqual(result["stacks"], BASE_STATES)
        self.assertEqual(result["next"], "changeset SecurityFoundation")
        self.assertGreater(result["runtimeBoundary"]["charactersAfterRelease"], 0)
        self.assertEqual(result["userPool"]["emailSendingAccount"], "COGNITO_DEFAULT")

    def test_preflight_accepts_the_live_p6_002_templates_as_the_base(self) -> None:
        session = Session(BASE_STATES)
        for name in ("SecurityFoundation", "Application", "HostedRuntime"):
            session.cf.templates[name] = json.loads(
                (templates.LIVE / f"{name}.release.template.json").read_bytes()
            )
        session.cf.parameters["HostedRuntime"]["CognitoIssuer"] = ISSUER
        result = deploy.preflight(session, None)
        self.assertEqual(result["stacks"], BASE_STATES)
        live = session.cf.templates["SecurityFoundation"]
        self.assertEqual(
            result["runtimeBoundary"]["charactersAfterRelease"],
            result["runtimeBoundary"]["characters"] + deploy.boundary_growth(live),
        )

    def test_preflight_refuses_a_full_version_list(self) -> None:
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_version_limit$"):
            deploy.preflight(Session(BASE_STATES, FakeIam(False, versions=5)), None)

    def test_out_of_order_or_drifted_stacks_are_refused(self) -> None:
        states = {**BASE_STATES, "Application": "release"}
        with self.assertRaisesRegex(ValueError, "^release_order$"):
            deploy.preflight(Session(states), None)
        session = Session(BASE_STATES)
        session.cf.templates["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^stack_template_drift$"):
            deploy.preflight(session, None)

    def test_both_steps_in_order_keep_every_parameter(self) -> None:
        session = Session(BASE_STATES)
        with self.assertRaisesRegex(ValueError, "^earlier_step_first$"):
            deploy.changeset(session, None, "Application", REFERENCE)
        for step in deploy.ORDER:
            planned = deploy.changeset(session, None, step, REFERENCE)
            self.assertEqual(planned["unexpected"], [])
            self.assertEqual(planned["missing"], [])
            request = session.cf.requests[-1]
            self.assertTrue(all(p["UsePreviousValue"] for p in request["Parameters"]))
            self.assertEqual(request.get("RoleARN"), deploy.manifest()["stacks"][step]["roleArn"])
            if step == "SecurityFoundation":
                session.iam.document["Statement"].append(
                    {**templates.BOUNDARY_STATEMENT, "Resource": POOL_ARN}
                )
            done = deploy.execute(session, None, step, planned["changeSetName"], REFERENCE)
            self.assertEqual(done["status"], "UPDATE_COMPLETE")
        states = deploy.stack_states(session.cf)
        self.assertEqual(states["HostedRuntime"], "base")  # the pipeline moves it
        with self.assertRaisesRegex(ValueError, "^step_already_released$"):
            deploy.changeset(session, None, "Application", REFERENCE)

    def test_unexpected_changes_or_reference_block_execution(self) -> None:
        session = Session(BASE_STATES)
        planned = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)
        session.cf.change_entries["DownloadRole"] = ("Modify", "True")
        with self.assertRaisesRegex(ValueError, "^change_set_not_as_expected$"):
            deploy.execute(session, None, "SecurityFoundation", planned["changeSetName"], REFERENCE)
        del session.cf.change_entries["DownloadRole"]
        with self.assertRaisesRegex(ValueError, "^change_set_reference$"):
            deploy.execute(
                session, None, "SecurityFoundation", planned["changeSetName"], "P6-009-OTHER-REF"
            )
        with self.assertRaisesRegex(ValueError, "^change_set_name_binding$"):
            deploy.execute(session, None, "SecurityFoundation", "p6-009-application-0", REFERENCE)
        self.assertEqual(session.cf.executed, [])

    def test_preflight_refuses_quota_role_and_boundary_mismatches(self) -> None:
        with mock.patch.object(deploy, "MANAGED_POLICY_LIMIT", 100):
            with self.assertRaisesRegex(ValueError, "^runtime_boundary_quota$"):
                deploy.preflight(Session(BASE_STATES), None)
        session = Session(BASE_STATES)
        session.cf.stack_roles["Application"] = "arn:aws:iam::089296488629:role/other"
        with self.assertRaisesRegex(ValueError, "^stack_execution_role_changed$"):
            deploy.preflight(session, None)
        session = Session(BASE_STATES)
        session.cf.status["HostedRuntime"] = "UPDATE_ROLLBACK_COMPLETE"
        with self.assertRaisesRegex(ValueError, "^stack_not_stable$"):
            deploy.preflight(session, None)
        session = Session(BASE_STATES)
        session.cf.parameters["HostedRuntime"]["CognitoIssuer"] = ISSUER[:-1] + "x"
        with self.assertRaisesRegex(ValueError, "^issuer_pool_mismatch$"):
            deploy.preflight(session, None)
        # Base stacks with the statement already in the boundary, or released without it.
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_base$"):
            deploy.preflight(Session(BASE_STATES, FakeIam(True)), None)
        released = {**BASE_STATES, "SecurityFoundation": "release"}
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_release$"):
            deploy.preflight(Session(released, FakeIam(False)), None)

    def test_the_request_lists_exactly_the_template_parameters(self) -> None:
        for step in deploy.ORDER:
            ready = {"SecurityFoundation": "release"} if step == "Application" else {}
            session = Session({**BASE_STATES, **ready})
            deploy.changeset(session, None, step, REFERENCE)
            request = session.cf.requests[-1]
            _, template = deploy.release_template(step)
            self.assertEqual(
                [p["ParameterKey"] for p in request["Parameters"]],
                sorted(template.get("Parameters", {})),
            )
            self.assertEqual(request["Capabilities"], ["CAPABILITY_NAMED_IAM"])
            self.assertEqual(request["Description"], REFERENCE)
        session = Session(BASE_STATES)
        session.cf.parameters["SecurityFoundation"]["Extra"] = "x"
        with self.assertRaisesRegex(ValueError, "^parameter_set_changed$"):
            deploy.changeset(session, None, "SecurityFoundation", REFERENCE)

    def test_execute_rechecks_template_parameters_and_readiness(self) -> None:
        # Application: the stack with parameters (the NoEcho sender and recipient included).
        def planned() -> tuple[Session, str]:
            session = Session({**BASE_STATES, "SecurityFoundation": "release"})
            return session, deploy.changeset(session, None, "Application", REFERENCE)[
                "changeSetName"
            ]

        session, name = planned()
        session.cf.change_template = {"Resources": {}}
        with self.assertRaisesRegex(ValueError, "^change_set_template$"):
            deploy.execute(session, None, "Application", name, REFERENCE)
        session, name = planned()
        values = dict(session.cf.parameters["Application"])
        plain = next(
            k
            for k, d in deploy.release_template("Application")[1]["Parameters"].items()
            if not d.get("NoEcho")
        )
        session.cf.change_parameters = {**values, plain: "changed"}
        with self.assertRaisesRegex(ValueError, "^change_set_parameter_value$"):
            deploy.execute(session, None, "Application", name, REFERENCE)
        session, name = planned()
        session.cf.change_parameters = {k: v for k, v in values.items() if k != plain}
        with self.assertRaisesRegex(ValueError, "^change_set_parameters$"):
            deploy.execute(session, None, "Application", name, REFERENCE)
        session, name = planned()
        session.cf.templates["SecurityFoundation"] = base("SecurityFoundation")
        with self.assertRaisesRegex(ValueError, "^earlier_step_first$"):
            deploy.execute(session, None, "Application", name, REFERENCE)
        self.assertEqual(session.cf.executed, [])

    def test_wait_reads_back_status_template_and_boundary(self) -> None:
        session = Session(BASE_STATES)
        name = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)["changeSetName"]
        # The boundary did not gain the statement (IAM read-back).
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_readback$"):
            deploy.execute(session, None, "SecurityFoundation", name, REFERENCE)
        session = Session(BASE_STATES)
        name = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)["changeSetName"]
        session.cf.after_execute = base("SecurityFoundation")
        with self.assertRaisesRegex(ValueError, "^release_template_readback$"):
            deploy.execute(session, None, "SecurityFoundation", name, REFERENCE)
        # A stack left under another execution role (DescribeChangeSet does not report one).
        session = Session({**BASE_STATES, "SecurityFoundation": "release"})
        name = deploy.changeset(session, None, "Application", REFERENCE)["changeSetName"]
        session.cf.role_after_execute = "arn:aws:iam::089296488629:role/other"
        with self.assertRaisesRegex(ValueError, "^stack_role_readback$"):
            deploy.execute(session, None, "Application", name, REFERENCE)
        session = Session({**BASE_STATES, "SecurityFoundation": "release"})
        session.cf.status["SecurityFoundation"] = "UPDATE_ROLLBACK_COMPLETE"
        with self.assertRaisesRegex(ValueError, "^stack_update_failed_inspect_without_retry$"):
            deploy.wait_for_stack(session, None, "SecurityFoundation")

    def test_a_wider_boundary_statement_is_refused(self) -> None:
        iam = FakeIam(True)
        iam.document["Statement"][-1]["Resource"] = "*"
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_cognito_statement$"):
            deploy.boundary_has_staff(iam.document)

    def test_reference_format(self) -> None:
        self.assertIsNotNone(deploy.REFERENCE.fullmatch(REFERENCE))
        for bad in ("P5-007-20261212-TEST", "P6-009-short", "P6-009-20261212-TEST\n"):
            self.assertIsNone(deploy.REFERENCE.fullmatch(bad), bad)


if __name__ == "__main__":
    unittest.main()
