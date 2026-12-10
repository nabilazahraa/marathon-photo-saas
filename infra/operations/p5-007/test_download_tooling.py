"""P5-007 release tooling tests. No AWS calls: every client is a local fake."""

from __future__ import annotations

import copy
import io
import json
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import download_artifacts
import download_deploy as deploy
import download_templates as templates

ROOT = Path(__file__).resolve().parents[3]
P6_MANIFEST = ROOT / "infra/operations/p6-001/release/release.json"
SUBS = {"AWS::Partition": "aws", "AWS::AccountId": deploy.ACCOUNT, "AWS::Region": "us-east-1"}
REFERENCE = "P5-007-DOWNLOAD-ROLE-20261211"
DIGEST = "sha256:" + "a" * 64
CONFIG = "sha256:" + "b" * 64
ORIGINALS_BUCKET = "arn:aws:s3:::marathonphotodev-originals-synthetic"


def resolve(value: Any, sender: str, recipient: str) -> Any:
    """Resolve the intrinsics used in the policies, as IAM stores them."""
    if isinstance(value, dict):
        if isinstance(value.get("Fn::Sub"), str):
            return re.sub(r"\$\{([^}]+)\}", lambda m: SUBS[m.group(1)], value["Fn::Sub"])
        if "Ref" in value:
            names = {
                "SenderAddress": sender,
                "SandboxRecipientAddress": recipient,
                "RuntimeBoundary": f"arn:aws:iam::{SUBS['AWS::AccountId']}:policy/marathon-photo"
                "/dev/RuntimeBoundary",
            }
            return SUBS.get(value["Ref"]) or names[value["Ref"]]
        if "Fn::Join" in value:
            separator, parts = value["Fn::Join"]
            return separator.join(resolve(p, sender, recipient) for p in parts)
        if "Fn::If" in value:
            return resolve(value["Fn::If"][1], sender, recipient)
        if value.get("Fn::ImportValue") == "MarathonPhotoDev:Storage:v1:OriginalsBucketArn":
            return ORIGINALS_BUCKET
        return {k: resolve(v, sender, recipient) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, sender, recipient) for v in value]
    return value


def boundary(name: str, document: dict[str, Any] | None = None) -> dict[str, Any]:
    if document is None:
        document = json.loads(templates.output_path("SecurityFoundation").read_bytes())
    result: dict[str, Any] = document["Resources"]["RuntimeBoundary"]["Properties"][
        "PolicyDocument"
    ]
    return result


class Templates(unittest.TestCase):
    def test_committed_templates_and_manifest_are_current(self) -> None:
        files = templates.build()
        manifest = deploy.manifest()
        p6 = json.loads(P6_MANIFEST.read_bytes())
        for name, data in files.items():
            self.assertEqual(templates.output_path(name).read_bytes(), data)
            binding = manifest["stacks"][name]
            self.assertEqual(binding["releaseSha256"], templates.sha256(data))
            # The base is exactly the P6-001 release the stack runs, with the same identity.
            self.assertEqual(binding["baseSha256"], p6["stacks"][name]["releaseSha256"])
            self.assertEqual(binding["id"], p6["stacks"][name]["id"])
            self.assertEqual(binding["roleArn"], p6["stacks"][name]["roleArn"])
        self.assertEqual(manifest["order"], deploy.ORDER)
        self.assertEqual(manifest["api"]["currentTaskDefinition"], templates.CURRENT_API_TASK)

    def test_verify_refuses_any_other_change(self) -> None:
        bases = templates.load_bases()
        outputs = templates.prepare(bases)
        templates.verify(bases, outputs)
        for mutate in (
            lambda o: o["Application"]["Resources"]["UploadRole66CFAE20"].update(X=1),
            lambda o: o["SecurityFoundation"]["Parameters"].update(Extra={"Type": "String"}),
            lambda o: o["HostedRuntime"]["Parameters"]["FaceProvider"].update(Default="x"),
            lambda o: o["SecurityFoundation"]["Resources"].update(
                Other=copy.deepcopy(templates.DOWNLOAD_ROLE)
            ),
            lambda o: o["Application"].update(Outputs={}),
        ):
            changed = copy.deepcopy(outputs)
            mutate(changed)
            with self.assertRaises(AssertionError):
                templates.verify(bases, changed)

    def test_execution_and_deployment_ceilings_are_unchanged(self) -> None:
        bases = templates.load_bases()
        release = json.loads(templates.output_path("SecurityFoundation").read_bytes())
        for name, resource in bases["SecurityFoundation"]["Resources"].items():
            if name != "RuntimeBoundary":
                self.assertEqual(release["Resources"][name], resource, name)

    def test_boundary_growth_matches_the_template_and_fits_the_quota(self) -> None:
        bases = templates.load_bases()
        for length in (20, 40, 60):
            sender, recipient = "s" * length + "@example.invalid", "r" * length + "@x.invalid"
            before = deploy.boundary_characters(
                resolve(boundary("", bases["SecurityFoundation"]), sender, recipient)
            )
            after = deploy.boundary_characters(resolve(boundary(""), sender, recipient))
            self.assertEqual(after - before, deploy.boundary_growth())
            self.assertLessEqual(after, deploy.MANAGED_POLICY_LIMIT)

    def test_download_role_and_assumption_are_exact(self) -> None:
        foundation = json.loads(templates.output_path("SecurityFoundation").read_bytes())
        role = resolve(foundation["Resources"]["DownloadRole"]["Properties"], "s", "r")
        self.assertEqual(
            f"arn:aws:iam::{deploy.ACCOUNT}:role{role['Path']}{role['RoleName']}",
            f"arn:aws:iam::{deploy.ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Download",
        )
        self.assertEqual(
            role["AssumeRolePolicyDocument"]["Statement"],
            [
                {
                    "Effect": "Allow",
                    "Principal": {
                        "AWS": f"arn:aws:iam::{deploy.ACCOUNT}:role/marathon-photo/dev/"
                        "MarathonPhotoDev-DemoApi"
                    },
                    "Action": "sts:AssumeRole",
                }
            ],
        )
        (policy,) = role["Policies"]
        (grant,) = policy["PolicyDocument"]["Statement"]
        self.assertEqual((grant["Effect"], grant["Action"]), ("Allow", "s3:GetObject"))
        self.assertEqual(grant["Resource"], ORIGINALS_BUCKET + "/originals/*")
        self.assertEqual(set(grant), {"Sid", "Effect", "Action", "Resource"})
        assumption = [
            s for s in boundary("")["Statement"] if s.get("Sid") == templates.ASSUMPTION_SID
        ]
        self.assertEqual(
            resolve(assumption, "s", "r")[0]["Resource"],
            [
                f"arn:aws:iam::{deploy.ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Upload",
                f"arn:aws:iam::{deploy.ACCOUNT}:role/marathon-photo/dev/MarathonPhotoDev-Download",
            ],
        )

    def test_no_address_or_digest_committed(self) -> None:
        for name in deploy.ORDER:
            text = templates.output_path(name).read_text()
            text = re.sub(r'"AllowedPattern":"(?:[^"\\]|\\.)*"', "", text)
            self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", text, re.I), name)
            self.assertIsNone(re.search(r"sha256:[0-9a-f]{64}", text), name)

    def test_artifact_pins_come_from_the_manifest(self) -> None:
        source = download_artifacts.source()
        self.assertEqual(source, deploy.manifest()["source"])
        self.assertRegex(source["commit"], r"^[0-9a-f]{40}$")
        self.assertRegex(source["sourceArchiveSha256"], r"^[0-9a-f]{64}$")


class Record(unittest.TestCase):
    def setUp(self) -> None:
        tools = ROOT / "infra/.tools"
        tools.mkdir(exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(dir=tools))
        self.addCleanup(shutil.rmtree, self.directory)

    def write(self, **changes: Any) -> Path:
        record = {
            "reference": REFERENCE,
            "imageDigest": DIGEST,
            "imageConfigDigest": CONFIG,
            "sourceArchiveSha256": deploy.manifest()["source"]["sourceArchiveSha256"],
        }
        record.update(changes)
        path = self.directory / "record.json"
        path.write_text(json.dumps(record))
        return path

    def test_valid_record(self) -> None:
        self.assertEqual(deploy.load_record(self.write())["reference"], REFERENCE)

    def test_invalid_records(self) -> None:
        for changes, label in (
            ({"reference": "P6-001-DOWNLOAD-ROLE"}, "approval_reference"),
            ({"imageDigest": "sha256:abc"}, "record_digest"),
            ({"sourceArchiveSha256": "0" * 64}, "record_source_archive"),
            ({"extra": "x"}, "record_fields"),
        ):
            with self.assertRaisesRegex(ValueError, label):
                deploy.load_record(self.write(**changes))

    def test_record_outside_private_tools_refused(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            path = Path(other) / "record.json"
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "private_record_path"):
                deploy.load_record(path)


class FakeCloudFormation:
    def __init__(self, states: dict[str, str], activate: str = "true") -> None:
        manifest = deploy.manifest()
        self.by_id = {b["id"]: n for n, b in manifest["stacks"].items()}
        self.templates = {}
        for name, state in states.items():
            if state == "release":
                self.templates[name] = json.loads(templates.output_path(name).read_bytes())
            else:
                self.templates[name] = templates.load_bases()[name]
        self.activate = activate
        self.created: list[dict[str, Any]] = []
        self.changes: list[dict[str, Any]] = []
        self.status = "UPDATE_COMPLETE"
        self.executed: list[str] = []

    def parameters(self, name: str) -> list[dict[str, Any]]:
        values = []
        for key, definition in self.templates[name]["Parameters"].items():
            value = "****" if definition.get("NoEcho") else "previous-" + key
            if key == "Phase4ActivateApi":
                value = self.activate
            values.append({"ParameterKey": key, "ParameterValue": value})
        return values

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        name = self.by_id[StackName]
        binding = deploy.manifest()["stacks"][name]
        stack = {"StackStatus": self.status, "Parameters": self.parameters(name)}
        if binding["roleArn"]:
            stack["RoleARN"] = binding["roleArn"]
        return {"Stacks": [stack]}

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            return {"TemplateBody": self.created[-1]["TemplateBody"]}
        return {"TemplateBody": json.dumps(self.templates[self.by_id[StackName]])}

    def create_change_set(self, **request: Any) -> dict[str, Any]:
        self.created.append(request)
        return {"Id": request["ChangeSetName"]}

    def describe_change_set(self, **kwargs: Any) -> dict[str, Any]:
        request = self.created[-1]
        parameters = []
        previous = {
            p["ParameterKey"]: p["ParameterValue"]
            for p in self.parameters(self.by_id[request["StackName"]])
        }
        for p in request["Parameters"]:
            key = p["ParameterKey"]
            parameters.append(
                {"ParameterKey": key, "ParameterValue": p.get("ParameterValue", previous.get(key))}
            )
        return {
            "Status": "CREATE_COMPLETE",
            "ExecutionStatus": "AVAILABLE",
            "Description": request["Description"],
            "Parameters": parameters,
            "Changes": self.changes,
        }

    def execute_change_set(self, **kwargs: Any) -> None:
        self.executed.append(kwargs["ChangeSetName"])


def changes(entries: dict[str, tuple[str, str]]) -> list[dict[str, Any]]:
    return [
        {"ResourceChange": {"LogicalResourceId": k, "Action": a, "Replacement": r}}
        for k, (a, r) in entries.items()
    ]


class FakeSession:
    def __init__(self, cf: FakeCloudFormation, published: bool = True) -> None:
        self.cf = cf
        self.published = published

    def client(self, name: str, config: Any = None) -> Any:
        if name == "cloudformation":
            return self.cf
        if name == "ecr":
            images = [{"imageId": {"imageDigest": DIGEST}}] if self.published else []
            return mock.Mock(batch_get_image=mock.Mock(return_value={"images": images}))
        raise AssertionError(name)


RECORD = {
    "reference": REFERENCE,
    "imageDigest": DIGEST,
    "imageConfigDigest": CONFIG,
    "sourceArchiveSha256": "0" * 64,
}


class Steps(unittest.TestCase):
    def test_classify(self) -> None:
        expected = deploy.STEPS["SecurityFoundation"]
        self.assertEqual(deploy.classify(dict(expected), "SecurityFoundation")["unexpected"], [])
        extra = {**expected, "ExecutionBoundary": ("Modify", "False")}
        self.assertEqual(
            deploy.classify(extra, "SecurityFoundation")["unexpected"], ["ExecutionBoundary"]
        )
        replaced = {**expected, "RuntimeBoundary": ("Modify", "True")}
        self.assertEqual(
            deploy.classify(replaced, "SecurityFoundation")["unexpected"], ["RuntimeBoundary"]
        )
        self.assertEqual(deploy.classify({}, "HostedRuntime")["missing"], ["ApiService", "ApiTask"])

    def test_stack_order_is_enforced(self) -> None:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "base", "Application": "release", "HostedRuntime": "base"}
        )
        with self.assertRaisesRegex(ValueError, "release_order"):
            deploy.stack_states(cf)
        cf.templates["Application"]["Resources"]["X"] = {}
        with self.assertRaisesRegex(ValueError, "stack_template_drift"):
            deploy.stack_states(cf)

    def test_steps_run_in_order_and_once(self) -> None:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "base"}
        )
        session = FakeSession(cf)
        with self.assertRaisesRegex(ValueError, "earlier_step_first"):
            deploy.changeset(session, None, "Application", RECORD)
        cf.templates["SecurityFoundation"] = json.loads(
            templates.output_path("SecurityFoundation").read_bytes()
        )
        with self.assertRaisesRegex(ValueError, "step_already_released"):
            deploy.changeset(session, None, "SecurityFoundation", RECORD)

    def test_runtime_needs_published_image_and_active_api(self) -> None:
        states = {"SecurityFoundation": "release", "Application": "release"}
        cf = FakeCloudFormation({**states, "HostedRuntime": "base"})
        with self.assertRaisesRegex(ValueError, "publish_api_first"):
            deploy.changeset(FakeSession(cf, published=False), None, "HostedRuntime", RECORD)
        cf = FakeCloudFormation({**states, "HostedRuntime": "base"}, activate="false")
        with self.assertRaisesRegex(ValueError, "api_not_active"):
            deploy.changeset(FakeSession(cf), None, "HostedRuntime", RECORD)

    def test_runtime_change_set_sets_only_image_and_rollback_revision(self) -> None:
        states = {"SecurityFoundation": "release", "Application": "release"}
        cf = FakeCloudFormation({**states, "HostedRuntime": "base"})
        cf.changes = changes(deploy.STEPS["HostedRuntime"])
        result = deploy.changeset(FakeSession(cf), None, "HostedRuntime", RECORD)
        request = cf.created[-1]
        self.assertEqual(
            request["RoleARN"], deploy.manifest()["stacks"]["HostedRuntime"]["roleArn"]
        )
        self.assertEqual(request["Description"], REFERENCE)
        self.assertEqual(
            templates.sha256(request["TemplateBody"].encode()),
            deploy.manifest()["stacks"]["HostedRuntime"]["releaseSha256"],
        )
        set_values = {
            p["ParameterKey"]: p["ParameterValue"]
            for p in request["Parameters"]
            if "ParameterValue" in p
        }
        self.assertEqual(
            set_values,
            {
                "Phase4ApiImageDigest": DIGEST,
                "Phase4PreviousApiTaskArn": templates.CURRENT_API_TASK,
                "Phase4ActivateApi": "true",
            },
        )
        self.assertTrue(
            all(
                p.get("UsePreviousValue")
                for p in request["Parameters"]
                if "ParameterValue" not in p
            )
        )
        self.assertEqual((result["unexpected"], result["missing"]), ([], []))
        self.assertRegex(result["nextIfReviewed"], r"^execute HostedRuntime p5-007-hostedruntime-")
        self.assertNotIn("****", json.dumps(result))

    def test_foundation_change_set_keeps_every_parameter(self) -> None:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "base"}
        )
        cf.changes = changes(deploy.STEPS["SecurityFoundation"])
        result = deploy.changeset(FakeSession(cf), None, "SecurityFoundation", RECORD)
        request = cf.created[-1]
        self.assertNotIn("RoleARN", request)
        self.assertTrue(all(p.get("UsePreviousValue") for p in request["Parameters"]))
        # NoEcho values never appear in the output.
        self.assertNotIn("SenderAddress", result["parameters"])
        self.assertNotIn("SandboxRecipientAddress", result["parameters"])

    def test_unexpected_change_blocks_execution(self) -> None:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "base"}
        )
        cf.changes = changes(
            {**deploy.STEPS["SecurityFoundation"], "ExecutionBoundary": ("Modify", "False")}
        )
        session = FakeSession(cf)
        result = deploy.changeset(session, None, "SecurityFoundation", RECORD)
        self.assertEqual(result["unexpected"], ["ExecutionBoundary"])
        self.assertIsNone(result["nextIfReviewed"])
        with (
            mock.patch.object(deploy, "require_fresh_credentials"),
            self.assertRaisesRegex(ValueError, "change_set_not_as_expected"),
        ):
            deploy.execute(session, None, "SecurityFoundation", result["changeSetName"], RECORD)
        self.assertEqual(cf.executed, [])

    def test_execute_rechecks_name_and_values(self) -> None:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "release", "Application": "base", "HostedRuntime": "base"}
        )
        cf.changes = changes(deploy.STEPS["Application"])
        session = FakeSession(cf)
        result = deploy.changeset(session, None, "Application", RECORD)
        with self.assertRaisesRegex(ValueError, "change_set_name_binding"):
            deploy.execute(session, None, "HostedRuntime", result["changeSetName"], RECORD)
        cf.created[-1]["Parameters"][0] = {
            "ParameterKey": cf.created[-1]["Parameters"][0]["ParameterKey"],
            "ParameterValue": "changed",
        }
        with (
            mock.patch.object(deploy, "require_fresh_credentials"),
            self.assertRaisesRegex(ValueError, "change_set_parameter_value"),
        ):
            deploy.execute(session, None, "Application", result["changeSetName"], RECORD)
        self.assertEqual(cf.executed, [])


class Preflight(unittest.TestCase):
    def session(self, document: dict[str, Any], versions: int, role: bool) -> Any:
        cf = FakeCloudFormation(
            {"SecurityFoundation": "base", "Application": "base", "HostedRuntime": "base"}
        )
        listed = [
            {"VersionId": f"v{i}", "IsDefaultVersion": i == versions}
            for i in range(1, versions + 1)
        ]
        error = Exception("absent")
        error.response = {"Error": {"Code": "NoSuchEntity"}}  # type: ignore[attr-defined]
        iam = mock.Mock(
            list_policy_versions=mock.Mock(return_value={"Versions": listed}),
            get_policy_version=mock.Mock(return_value={"PolicyVersion": {"Document": document}}),
            get_role=mock.Mock(
                return_value={
                    "Role": {
                        "Path": templates.ROLE_PATH,
                        "PermissionsBoundary": {"PermissionsBoundaryArn": deploy.RUNTIME_BOUNDARY},
                    }
                }
            )
            if role
            else mock.Mock(side_effect=error),
        )
        api = deploy.manifest()["api"]
        ecs = mock.Mock(
            describe_services=mock.Mock(
                return_value={
                    "services": [
                        {
                            "taskDefinition": api["currentTaskDefinition"],
                            "desiredCount": 1,
                            "runningCount": 1,
                            "deployments": [{"rolloutState": "COMPLETED"}],
                        }
                    ]
                }
            )
        )
        clients = {"cloudformation": cf, "iam": iam, "ecs": ecs}
        return mock.Mock(client=lambda name, config=None: clients[name])

    def live_boundary(self, padding: int = 0) -> dict[str, Any]:
        document = resolve(
            boundary("", templates.load_bases()["SecurityFoundation"]), "s@x.invalid", ""
        )
        document["Statement"].append({"Sid": "P" * max(padding, 1)})
        return document

    def test_preflight_passes_on_base(self) -> None:
        result = deploy.preflight(self.session(self.live_boundary(), 2, role=False), None)
        self.assertEqual(set(result["stacks"].values()), {"base"})
        self.assertLessEqual(result["runtimeBoundary"]["charactersAfterRelease"], 6144)

    def test_preflight_refuses_quota_versions_and_existing_role(self) -> None:
        size = deploy.boundary_characters(self.live_boundary())
        crowded = self.live_boundary(6144 - size)
        with self.assertRaisesRegex(ValueError, "runtime_boundary_quota"):
            deploy.preflight(self.session(crowded, 2, role=False), None)
        with self.assertRaisesRegex(ValueError, "runtime_boundary_version_limit"):
            deploy.preflight(self.session(self.live_boundary(), 5, role=False), None)
        with self.assertRaisesRegex(ValueError, "download_role_already_exists"):
            deploy.preflight(self.session(self.live_boundary(), 2, role=True), None)


class Output(unittest.TestCase):
    def test_failures_print_only_labels(self) -> None:
        buffer = io.StringIO()
        with (
            mock.patch.object(deploy, "main", side_effect=ValueError("api_not_active")),
            redirect_stdout(buffer),
            self.assertRaises(SystemExit),
        ):
            deploy.safe_main()
        self.assertEqual(json.loads(buffer.getvalue())["label"], "api_not_active")
        buffer = io.StringIO()
        with (
            mock.patch.object(deploy, "main", side_effect=ValueError("secret value s@x.invalid")),
            redirect_stdout(buffer),
            self.assertRaises(SystemExit),
        ):
            deploy.safe_main()
        self.assertNotIn("invalid", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
