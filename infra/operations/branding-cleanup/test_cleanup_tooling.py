"""Branding cleanup release tooling tests. No AWS or network calls: local fakes only."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any
from unittest import mock

import cleanup_deploy as deploy
import cleanup_templates as templates

REFERENCE = "BRANDING-CLEANUP-20261214-TEST"
BRANDING_ARN = "arn:aws:s3:::marathonphotodev-originals*/branding/*"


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


def boundary_statements(template: dict[str, Any]) -> list[dict[str, Any]]:
    return templates.statements(template["Resources"]["RuntimeBoundary"])


class Templates(unittest.TestCase):
    def test_committed_outputs_are_current(self) -> None:
        self.assertEqual(templates.stale(), [])

    def test_only_the_branding_actions_change(self) -> None:
        for name, resources in templates.DELTAS.items():
            before, after = base(name), committed(name)
            changed = {
                k for k in after["Resources"] if before["Resources"].get(k) != after["Resources"][k]
            }
            self.assertEqual(changed, resources, name)
            self.assertEqual(before.get("Parameters"), after.get("Parameters"), name)
        self.assertEqual(base("HostedRuntime"), committed("HostedRuntime"))
        # Every other boundary and API statement is unchanged.
        for name, key in (
            ("SecurityFoundation", "RuntimeBoundary"),
            ("Application", templates.API_POLICY),
        ):
            others = [
                [
                    s
                    for s in templates.statements(t["Resources"][key])
                    if s.get("Sid") != templates.SID
                ]
                for t in (base(name), committed(name))
            ]
            self.assertEqual(others[0], others[1], name)

    def test_grants_stay_on_branding_only(self) -> None:
        ceiling = [
            s
            for s in boundary_statements(committed("SecurityFoundation"))
            if s.get("Sid") == templates.SID
        ]
        self.assertEqual(len(ceiling), 1)
        self.assertEqual(ceiling[0]["Action"], ["s3:*Object"])
        self.assertEqual(ceiling[0]["Effect"], "Allow")
        self.assertEqual(ceiling[0]["Resource"], templates.BOUNDARY_RESOURCE)
        before = [
            s
            for s in boundary_statements(base("SecurityFoundation"))
            if s.get("Sid") == templates.SID
        ]
        self.assertEqual(ceiling[0]["Condition"], before[0]["Condition"])
        policy = committed("Application")["Resources"][templates.API_POLICY]
        api = [s for s in templates.statements(policy) if s.get("Sid") == templates.SID]
        self.assertEqual(
            api,
            [
                {
                    "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
                    "Effect": "Allow",
                    "Resource": templates.API_RESOURCE,
                    "Sid": templates.SID,
                }
            ],
        )
        # No other statement in either document allows a wildcard object action or deletes.
        for statement in [
            *boundary_statements(committed("SecurityFoundation")),
            *templates.statements(policy),
        ]:
            if statement.get("Sid") == templates.SID:
                continue
            self.assertNotIn("s3:*Object", json.dumps(statement))
        # The API's originals/* read deny is kept.
        denies = [s for s in templates.statements(policy) if s["Effect"] == "Deny"]
        self.assertTrue(any("/originals/*" in json.dumps(s["Resource"]) for s in denies))

    def test_manifest_moves_from_p6_010(self) -> None:
        previous = json.loads((templates.BASE / "release.json").read_bytes())
        release = deploy.manifest()
        for name in templates.STACKS:
            old, new = previous["stacks"][name], release["stacks"][name]
            self.assertEqual(new["baseSha256"], old["releaseSha256"], name)
            body, _ = deploy.release_template(name)
            self.assertEqual(new["releaseSha256"], deploy.sha(body), name)
            for key in ("id", "roleArn"):
                self.assertEqual(new[key], old[key], name)
        hosted = release["stacks"]["HostedRuntime"]
        self.assertEqual(hosted["baseSha256"], hosted["releaseSha256"])
        self.assertEqual(
            hosted["supersededSha256"], [previous["stacks"]["HostedRuntime"]["baseSha256"]]
        )
        self.assertEqual(release["operation"], templates.OPERATION)

    def test_the_boundary_gets_shorter(self) -> None:
        self.assertLess(deploy.boundary_growth(base("SecurityFoundation")), 0)

    def test_a_changed_base_or_extra_change_is_refused(self) -> None:
        bases = {name: base(name) for name in templates.STACKS}
        outputs = templates.prepare(bases)
        tampered = copy.deepcopy(outputs)
        tampered["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "resources_added:Application"):
            templates.verify(bases, tampered)
        tampered = copy.deepcopy(outputs)
        templates.branding(tampered["Application"]["Resources"][templates.API_POLICY], "t")[
            "Resource"
        ] = "*"
        with self.assertRaisesRegex(ValueError, "statement_changed:Application"):
            templates.verify(bases, tampered)
        with self.assertRaisesRegex(ValueError, "boundary_branding_shape"):
            templates.prepare(outputs)
        with mock.patch.object(templates, "sha256", lambda value: "0" * 64):
            with self.assertRaisesRegex(ValueError, "base_hash_mismatch"):
                templates.load_bases()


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
        self.requests: list[dict[str, Any]] = []
        self.change_entries: dict[str, tuple[str, str]] = {}
        self.change_template: dict[str, Any] | None = None
        self.executed: list[str] = []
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


class FakeIam:
    def __init__(self, released: bool, versions: int = 3) -> None:
        actions = templates.BOUNDARY_ACTIONS if released else templates.BASE_ACTIONS
        self.document = {
            "Version": "2012-10-17",
            "Statement": [
                {"Sid": "Other", "Effect": "Allow", "Action": "s3:X", "Resource": "*"},
                {
                    "Sid": templates.SID,
                    "Effect": "Allow",
                    "Action": list(actions),
                    "Resource": BRANDING_ARN,
                },
            ],
        }
        self.versions = versions

    def release(self) -> None:
        self.document["Statement"][-1]["Action"] = list(templates.BOUNDARY_ACTIONS)

    def list_policy_versions(self, PolicyArn: str) -> dict[str, Any]:
        return {
            "Versions": [
                {"VersionId": f"v{i}", "IsDefaultVersion": i == self.versions}
                for i in range(1, self.versions + 1)
            ]
        }

    def get_policy_version(self, PolicyArn: str, VersionId: str) -> dict[str, Any]:
        return {"PolicyVersion": {"Document": self.document}}


class Session:
    def __init__(self, states: dict[str, str], iam: FakeIam | None = None) -> None:
        self.cf = FakeCloudFormation(states)
        self.iam = iam or FakeIam(states["SecurityFoundation"] == "release")

    def client(self, service: str, config: Any = None) -> Any:
        return {"cloudformation": self.cf, "iam": self.iam}[service]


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


BASE_STATES = {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "release"}


@mock.patch.object(deploy, "change_set_changes", changes)
@mock.patch.object(deploy, "require_fresh_credentials", lambda *a: None)
@mock.patch.object(deploy, "credential_seconds", lambda: 3600.0)
class Steps(unittest.TestCase):
    def test_preflight_on_the_base_reports_quota_and_next_step(self) -> None:
        result = deploy.preflight(Session(BASE_STATES), None)
        self.assertEqual(result["stacks"], BASE_STATES)
        self.assertEqual(result["next"], "changeset SecurityFoundation")
        boundary = result["runtimeBoundary"]
        self.assertLess(boundary["charactersAfterRelease"], boundary["characters"])

    def test_hosted_runtime_before_the_domain_switch_is_refused(self) -> None:
        """The deploy pipeline refuses HostedRuntime on the P6-009 template once it checks this
        release, so every step refuses it too: do the P6-010 switch first."""
        session = Session(BASE_STATES)
        session.cf.templates["HostedRuntime"] = json.loads(
            (
                templates.HERE.parent / "p6-009/release/HostedRuntime.release.template.json"
            ).read_bytes()
        )
        with self.assertRaisesRegex(ValueError, "^hosted_runtime_switch_first$"):
            deploy.preflight(session, None)
        with self.assertRaisesRegex(ValueError, "^hosted_runtime_switch_first$"):
            deploy.changeset(session, None, "SecurityFoundation", REFERENCE)
        self.assertEqual(session.cf.requests, [])

    def test_preflight_refusals(self) -> None:
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_version_limit$"):
            deploy.preflight(Session(BASE_STATES, FakeIam(False, versions=5)), None)
        with self.assertRaisesRegex(ValueError, "^release_order$"):
            deploy.preflight(Session({**BASE_STATES, "Application": "release"}), None)
        session = Session(BASE_STATES)
        session.cf.templates["Application"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaisesRegex(ValueError, "^stack_template_drift$"):
            deploy.preflight(session, None)
        session = Session(BASE_STATES)
        session.cf.stack_roles["Application"] = "arn:aws:iam::089296488629:role/other"
        with self.assertRaisesRegex(ValueError, "^stack_execution_role_changed$"):
            deploy.preflight(session, None)
        session = Session(BASE_STATES)
        session.cf.status["HostedRuntime"] = "UPDATE_ROLLBACK_COMPLETE"
        with self.assertRaisesRegex(ValueError, "^stack_not_stable$"):
            deploy.preflight(session, None)
        with mock.patch.object(deploy, "MANAGED_POLICY_LIMIT", 100):
            with self.assertRaisesRegex(ValueError, "^runtime_boundary_quota$"):
                deploy.preflight(Session(BASE_STATES), None)
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_base$"):
            deploy.preflight(Session(BASE_STATES, FakeIam(True)), None)
        released = {**BASE_STATES, "SecurityFoundation": "release"}
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_release$"):
            deploy.preflight(Session(released, FakeIam(False)), None)

    def test_a_wider_or_different_boundary_statement_is_refused(self) -> None:
        for change in ({"Resource": "*"}, {"Action": ["s3:*"]}, {"Effect": "Deny"}):
            iam = FakeIam(True)
            iam.document["Statement"][-1].update(change)
            with self.assertRaisesRegex(ValueError, "^runtime_boundary_branding_statement$"):
                deploy.boundary_has_cleanup(iam.document)
        iam = FakeIam(True)
        iam.document["Statement"][-1]["Action"] = "s3:*Object"  # IAM may store one as a string
        self.assertTrue(deploy.boundary_has_cleanup(iam.document))
        iam.document["Statement"].append(dict(iam.document["Statement"][-1]))
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_branding_statements$"):
            deploy.boundary_has_cleanup(iam.document)

    def test_both_steps_in_order_keep_every_parameter(self) -> None:
        session = Session(BASE_STATES)
        with self.assertRaisesRegex(ValueError, "^earlier_step_first$"):
            deploy.changeset(session, None, "Application", REFERENCE)
        for step in deploy.ORDER:
            planned = deploy.changeset(session, None, step, REFERENCE)
            self.assertEqual((planned["unexpected"], planned["missing"]), ([], []))
            request = session.cf.requests[-1]
            self.assertTrue(all(p["UsePreviousValue"] for p in request["Parameters"]))
            self.assertEqual(request.get("RoleARN"), deploy.manifest()["stacks"][step]["roleArn"])
            self.assertEqual(request["Capabilities"], ["CAPABILITY_NAMED_IAM"])
            self.assertEqual(request["Description"], REFERENCE)
            if step == "SecurityFoundation":
                session.iam.release()
            done = deploy.execute(session, None, step, planned["changeSetName"], REFERENCE)
            self.assertEqual(done["status"], "UPDATE_COMPLETE")
        self.assertEqual(
            deploy.stack_states(session.cf),
            {"SecurityFoundation": "release", "Application": "release", "HostedRuntime": "release"},
        )
        with self.assertRaisesRegex(ValueError, "^step_already_released$"):
            deploy.changeset(session, None, "Application", REFERENCE)

    def test_unexpected_changes_reference_or_name_block_execution(self) -> None:
        session = Session(BASE_STATES)
        planned = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)
        session.cf.change_entries["DownloadRole"] = ("Modify", "True")
        with self.assertRaisesRegex(ValueError, "^change_set_not_as_expected$"):
            deploy.execute(session, None, "SecurityFoundation", planned["changeSetName"], REFERENCE)
        del session.cf.change_entries["DownloadRole"]
        with self.assertRaisesRegex(ValueError, "^change_set_reference$"):
            deploy.execute(
                session,
                None,
                "SecurityFoundation",
                planned["changeSetName"],
                "BRANDING-CLEANUP-OTHER-REF",
            )
        with self.assertRaisesRegex(ValueError, "^change_set_name_binding$"):
            deploy.execute(
                session, None, "SecurityFoundation", "branding-cleanup-application-0", REFERENCE
            )
        self.assertEqual(session.cf.executed, [])

    def test_execute_rechecks_template_and_parameters(self) -> None:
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

    def test_wait_reads_back_template_and_boundary(self) -> None:
        session = Session(BASE_STATES)
        name = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)["changeSetName"]
        with self.assertRaisesRegex(ValueError, "^runtime_boundary_readback$"):
            deploy.execute(session, None, "SecurityFoundation", name, REFERENCE)
        session = Session(BASE_STATES)
        name = deploy.changeset(session, None, "SecurityFoundation", REFERENCE)["changeSetName"]
        session.cf.after_execute = base("SecurityFoundation")
        with self.assertRaisesRegex(ValueError, "^release_template_readback$"):
            deploy.execute(session, None, "SecurityFoundation", name, REFERENCE)
        session = Session({**BASE_STATES, "SecurityFoundation": "release"})
        session.cf.status["SecurityFoundation"] = "UPDATE_ROLLBACK_COMPLETE"
        with self.assertRaisesRegex(ValueError, "^stack_update_failed_inspect_without_retry$"):
            deploy.wait_for_stack(session, None, "SecurityFoundation")

    def test_reference_format(self) -> None:
        self.assertIsNotNone(deploy.REFERENCE.fullmatch(REFERENCE))
        for bad in ("P6-009-20261212-TEST", "BRANDING-CLEANUP-short", REFERENCE + "\n"):
            self.assertIsNone(deploy.REFERENCE.fullmatch(bad), bad)


if __name__ == "__main__":
    unittest.main()
