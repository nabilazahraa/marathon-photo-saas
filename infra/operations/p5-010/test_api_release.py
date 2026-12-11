"""P5-010 release tooling tests. No AWS calls: every client is a local fake."""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import api_artifacts
import api_release as release

ROOT = Path(__file__).resolve().parents[3]
BASE = release.base_manifest()
TEMPLATES = ROOT / "infra/operations/p5-007/release"
REFERENCE = "P5-010-DOWNLOAD-FILENAME-20261211"
P4009 = "P4-009-ROSTER-EDITING-20261211"
SOURCE = "c" * 40
ARCHIVE_SHA = "d" * 64
OLD = "sha256:" + "1" * 64
NEW = "sha256:" + "2" * 64
CONFIG = "sha256:" + "3" * 64


def record(**changes: str) -> dict[str, str]:
    value = {
        "reference": REFERENCE,
        "sourceSha": SOURCE,
        "sourceArchiveSha256": ARCHIVE_SHA,
        "imageDigest": NEW,
        "imageConfigDigest": CONFIG,
        "previousImageDigest": OLD,
    }
    value.update(changes)
    return value


class Record(unittest.TestCase):
    def setUp(self) -> None:
        tools = ROOT / "infra/.tools"
        tools.mkdir(exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(dir=tools))
        self.addCleanup(shutil.rmtree, self.directory)

    def write(self, **changes: Any) -> Path:
        value: dict[str, Any] = record()
        value.update(changes)
        path = self.directory / "record.json"
        path.write_text(json.dumps(value))
        return path

    def test_valid_record(self) -> None:
        self.assertEqual(release.load_record(self.write()), record())

    def test_invalid_records(self) -> None:
        for changes, label in (
            ({"reference": "P5-007-DOWNLOAD-FILENAME"}, "approval_reference"),
            ({"sourceSha": "c" * 39}, "record_source_sha"),
            ({"sourceArchiveSha256": "D" * 64}, "record_source_archive"),
            ({"imageDigest": "sha256:abc"}, "record_digest"),
            ({"previousImageDigest": NEW}, "record_same_image"),
            ({"imageDigest": 5}, "record_values_must_be_strings"),
            ({"extra": "x"}, "record_fields"),
        ):
            with self.assertRaisesRegex(ValueError, label):
                release.load_record(self.write(**changes))

    def test_record_outside_private_tools_refused(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            path = Path(other) / "record.json"
            path.write_text(json.dumps(record()))
            with self.assertRaisesRegex(ValueError, "private_record_path"):
                release.load_record(path)


class Artifacts(unittest.TestCase):
    def sealed(self, **changes: Any) -> dict[str, Any]:
        value = {
            "schema": api_artifacts.SCHEMA,
            "sourceSha": SOURCE,
            "sourceArchiveSha256": ARCHIVE_SHA,
            "imageManifestDigest": NEW,
            "imageConfigDigest": CONFIG,
        }
        value.update(changes)
        return value

    def test_seal_binds_the_given_commit_and_its_archive(self) -> None:
        seen: dict[str, str] = {}

        def fake_seal(archive: Path, source_archive: Path) -> dict[str, Any]:
            seen.update(
                sha=api_artifacts.oci.SOURCE_SHA, archive=api_artifacts.oci.SOURCE_ARCHIVE_SHA256
            )
            return {"sourceSha": api_artifacts.oci.SOURCE_SHA}

        with (
            mock.patch.object(api_artifacts.oci, "seal_api", fake_seal),
            mock.patch.object(api_artifacts.oci, "file_sha256", return_value=ARCHIVE_SHA),
        ):
            result = api_artifacts.seal(Path("a"), Path("s"), SOURCE)
        self.assertEqual(seen, {"sha": SOURCE, "archive": ARCHIVE_SHA})
        self.assertEqual(result["schema"], api_artifacts.SCHEMA)
        with self.assertRaisesRegex(ValueError, "source_sha"):
            api_artifacts.seal(Path("a"), Path("s"), "C" * 40)

    def verify(self, manifest: dict[str, Any], local: str = ARCHIVE_SHA, resealed: Any = None):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        (directory / api_artifacts.MANIFEST).write_text(json.dumps(manifest))
        with (
            mock.patch.object(api_artifacts, "local_source_archive_sha256", return_value=local),
            mock.patch.object(api_artifacts, "seal", return_value=resealed or self.sealed()),
        ):
            return api_artifacts.verify(directory, SOURCE)

    def test_verify_binds_manifest_commit_local_archive_and_bytes(self) -> None:
        self.assertEqual(self.verify(self.sealed()), self.sealed())
        for kwargs, label in (
            ({"manifest": self.sealed(schema="other")}, "api_manifest_schema"),
            ({"manifest": self.sealed(sourceSha="e" * 40)}, "api_source_sha"),
            ({"manifest": self.sealed(), "local": "f" * 64}, "api_source_archive_binding"),
            (
                {"manifest": self.sealed(), "resealed": self.sealed(imageManifestDigest=OLD)},
                "api_manifest_binding",
            ),
        ):
            with self.assertRaisesRegex(ValueError, label):
                self.verify(**kwargs)


def template(name: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((TEMPLATES / f"{name}.release.template.json").read_bytes())
    return result


class FakeCloudFormation:
    def __init__(self, image: str = OLD) -> None:
        self.templates = {name: template(name) for name in BASE["stacks"]}
        self.ids = {binding["id"]: name for name, binding in BASE["stacks"].items()}
        self.definitions = self.templates["HostedRuntime"]["Parameters"]
        self.values = {
            key: ("****" if spec.get("NoEcho") else f"value-{key}")
            for key, spec in self.definitions.items()
        }
        self.values.update(Phase4ApiImageDigest=image, Phase4ActivateApi="true")
        self.status = "UPDATE_COMPLETE"
        self.requests: list[dict[str, Any]] = []
        # Literal, so a change to the tool's EXPECTED_CHANGES fails the tests.
        self.change_entries = {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")}
        self.change_status = "CREATE_COMPLETE"
        self.execution_status = "AVAILABLE"
        self.change_description: str | None = None
        self.change_drop_parameter: str | None = None
        self.change_template: dict[str, Any] | None = None
        self.change_parameter_override: dict[str, str] = {}
        self.executed: list[str] = []
        self.on_execute: Any = None

    def describe_stacks(self, StackName: str) -> dict[str, Any]:
        name = self.ids[StackName]
        stack: dict[str, Any] = {"StackStatus": self.status}
        if name == "HostedRuntime":
            stack["Parameters"] = [
                {"ParameterKey": k, "ParameterValue": v} for k, v in self.values.items()
            ]
        return {"Stacks": [stack]}

    def get_template(self, StackName: str, **kwargs: Any) -> dict[str, Any]:
        if "ChangeSetName" in kwargs:
            body = self.change_template or self.templates["HostedRuntime"]
        else:
            body = self.templates[self.ids[StackName]]
        return {"TemplateBody": json.dumps(body)}

    def create_change_set(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {"Id": request["ChangeSetName"]}

    def describe_change_set(self, **kwargs: Any) -> dict[str, Any]:
        request = self.requests[-1]
        parameters = []
        for item in request["Parameters"]:
            key = item["ParameterKey"]
            if key == self.change_drop_parameter:
                continue
            value = self.values[key] if item.get("UsePreviousValue") else item["ParameterValue"]
            value = self.change_parameter_override.get(key, value)
            parameters.append({"ParameterKey": key, "ParameterValue": value})
        return {
            "Status": self.change_status,
            "ExecutionStatus": self.execution_status,
            "Description": self.change_description or request["Description"],
            "Parameters": parameters,
            "Changes": [
                {
                    "ResourceChange": {
                        "LogicalResourceId": k,
                        "Action": a,
                        "Replacement": r,
                    }
                }
                for k, (a, r) in self.change_entries.items()
            ],
        }

    def execute_change_set(self, StackName: str, ChangeSetName: str) -> None:
        self.executed.append(ChangeSetName)
        request = self.requests[-1]
        for item in request["Parameters"]:
            if not item.get("UsePreviousValue"):
                self.values[item["ParameterKey"]] = item["ParameterValue"]
        if self.on_execute:
            self.on_execute(self.values["Phase4ApiImageDigest"])


class FakeEcs:
    def __init__(self, image: str) -> None:
        self.image = image
        self.revision = 6
        self.running = 1
        self.deployments = [{"rolloutState": "COMPLETED"}]
        self.environment = ["MARATHON_DOWNLOAD_ROLE_ARN", "MARATHON_UPLOAD_ROLE_ARN"]

    def move_to(self, image: str) -> None:
        self.image, self.revision = image, self.revision + 1

    def describe_services(self, cluster: str, services: list[str]) -> dict[str, Any]:
        assert cluster == BASE["api"]["cluster"] and services == [BASE["api"]["service"]]
        family = BASE["api"]["currentTaskDefinition"].rsplit(":", 1)[0]
        return {
            "services": [
                {
                    "taskDefinition": f"{family}:{self.revision}",
                    "desiredCount": 1,
                    "runningCount": self.running,
                    "deployments": self.deployments,
                }
            ]
        }

    def describe_task_definition(self, taskDefinition: str) -> dict[str, Any]:
        return {
            "taskDefinition": {
                "containerDefinitions": [
                    {
                        "image": "089296488629.dkr.ecr.us-east-1.amazonaws.com/x@" + self.image,
                        "environment": [{"name": n, "value": "v"} for n in self.environment],
                    }
                ]
            }
        }


class FakeEcr:
    def __init__(self) -> None:
        self.tags: dict[str, str] = {}
        self.digests = {OLD}
        self.digest_answer: str | None = None  # Answer lookups by digest with this digest.
        self.mutability = "IMMUTABLE"
        self.present: dict[str, int] = {}  # digest -> size already in the registry
        self.blobs: dict[str, bytes] = {}
        self.parts: dict[str, bytearray] = {}
        self.ack_shift = 0
        self.complete_digest: str | None = None
        self.put_digest: str | None = None
        self.put: list[dict[str, Any]] = []

    def batch_get_image(self, imageIds: list[dict[str, str]], **kwargs: Any) -> dict[str, Any]:
        (wanted,) = imageIds
        if "imageTag" in wanted:
            digest = self.tags.get(wanted["imageTag"])
        else:
            digest = wanted["imageDigest"] if wanted["imageDigest"] in self.digests else None
            if digest and self.digest_answer:
                digest = self.digest_answer
        return {"images": [{"imageId": {"imageDigest": digest}}] if digest else []}

    def describe_repositories(self, **kwargs: Any) -> dict[str, Any]:
        return {"repositories": [{"imageTagMutability": self.mutability}]}

    def batch_check_layer_availability(self, layerDigests: list[str], **kwargs: Any) -> Any:
        rows = [
            {"layerDigest": d, "layerAvailability": "AVAILABLE", "layerSize": self.present[d]}
            if d in self.present
            else {"layerDigest": d, "layerAvailability": "UNAVAILABLE"}
            for d in layerDigests
        ]
        return {"layers": rows, "failures": []}

    def initiate_layer_upload(self, **kwargs: Any) -> dict[str, Any]:
        upload = f"u{len(self.parts)}"
        self.parts[upload] = bytearray()
        return {"uploadId": upload, "partSize": 5}

    def upload_layer_part(self, uploadId: str, layerPartBlob: bytes, **kwargs: Any) -> Any:
        self.parts[uploadId] += layerPartBlob
        return {"lastByteReceived": len(self.parts[uploadId]) - 1 + self.ack_shift}

    def complete_layer_upload(self, uploadId: str, layerDigests: list[str], **kwargs: Any) -> Any:
        self.blobs[layerDigests[0]] = bytes(self.parts[uploadId])
        return {"layerDigest": self.complete_digest or layerDigests[0]}

    def put_image(self, imageDigest: str, **kwargs: Any) -> dict[str, Any]:
        self.put.append({"imageDigest": imageDigest, **kwargs})
        return {"image": {"imageId": {"imageDigest": self.put_digest or imageDigest}}}


class FakeSession:
    def __init__(self, image: str = OLD) -> None:
        self.cf = FakeCloudFormation(image)
        self.ecs = FakeEcs(image)
        self.ecr = FakeEcr()
        self.cf.on_execute = self.ecs.move_to

    def client(self, name: str, config: Any = None) -> Any:
        return {"cloudformation": self.cf, "ecs": self.ecs, "ecr": self.ecr}[name]


def fresh() -> Any:
    return mock.patch.object(release, "require_fresh_credentials", lambda *a: None)


class Steps(unittest.TestCase):
    def published(self) -> FakeSession:
        session = FakeSession()
        session.ecr.tags[release.tag(record())] = NEW
        session.ecr.digests.add(NEW)
        return session

    def test_preflight_reports_the_current_image(self) -> None:
        result = release.preflight(FakeSession(), None)
        self.assertEqual(result["currentImageDigest"], OLD)
        self.assertEqual(result["apiService"]["taskDefinition"], "marathon-photo-dev-api:6")

    def test_preflight_refuses_moved_infrastructure_or_an_unsteady_api(self) -> None:
        for mutate, label in (
            (lambda s: s.cf.templates["Application"].update(X=1), "base_template_application"),
            (lambda s: s.cf.values.update(Phase4ActivateApi="false"), "api_not_active"),
            (lambda s: setattr(s.cf, "status", "UPDATE_ROLLBACK_COMPLETE"), "stack_not_stable"),
            (lambda s: setattr(s.ecs, "image", NEW), "api_image_not_as_expected"),
            (lambda s: setattr(s.ecs, "running", 0), "api_not_steady"),
            (lambda s: s.ecs.deployments.append({}), "api_rolling_out"),
            (lambda s: s.ecs.environment.remove("MARATHON_DOWNLOAD_ROLE_ARN"), "download_env"),
        ):
            session = FakeSession()
            mutate(session)
            with self.assertRaisesRegex(ValueError, label):
                release.preflight(session, None)

    def test_change_set_keeps_the_template_and_sets_only_the_image(self) -> None:
        session = self.published()
        result = release.changeset(session, None, record(), rollback=False)
        (request,) = session.cf.requests
        self.assertTrue(request["UsePreviousTemplate"])
        self.assertNotIn("TemplateBody", request)
        self.assertEqual(request["RoleARN"], BASE["stacks"]["HostedRuntime"]["roleArn"])
        self.assertEqual(request["Description"], REFERENCE)
        explicit = [p for p in request["Parameters"] if not p.get("UsePreviousValue")]
        self.assertEqual(
            explicit, [{"ParameterKey": "Phase4ApiImageDigest", "ParameterValue": NEW}]
        )
        self.assertEqual(
            {p["ParameterKey"] for p in request["Parameters"]}, set(session.cf.definitions)
        )
        self.assertEqual(result["unexpected"], [])
        self.assertEqual(result["missing"], [])
        self.assertRegex(result["nextIfReviewed"], r"^execute p5-010-api-[0-9a-f]{8}$")

    def test_change_set_needs_the_published_image_and_the_previous_image_live(self) -> None:
        with self.assertRaisesRegex(ValueError, "publish_api_first"):
            release.changeset(FakeSession(), None, record(), rollback=False)
        session = self.published()
        session.ecr.tags[release.tag(record())] = OLD
        with self.assertRaisesRegex(ValueError, "tag_conflict"):
            release.changeset(session, None, record(), rollback=False)
        session = self.published()
        with self.assertRaisesRegex(ValueError, "api_not_on_source"):
            release.changeset(session, None, record(previousImageDigest=CONFIG), rollback=False)

    def test_unexpected_change_is_reported_and_blocks_execution(self) -> None:
        session = self.published()
        session.cf.change_entries["DemoApiRole"] = ("Modify", "False")
        result = release.changeset(session, None, record(), rollback=False)
        self.assertEqual(result["unexpected"], ["DemoApiRole"])
        self.assertIsNone(result["nextIfReviewed"])
        with fresh(), self.assertRaisesRegex(ValueError, "change_set_not_as_expected"):
            release.execute(session, None, result["changeSetName"], record(), rollback=False)

    def test_release_then_rollback(self) -> None:
        session = self.published()
        name = release.changeset(session, None, record(), rollback=False)["changeSetName"]
        with fresh():
            done = release.execute(session, None, name, record(), rollback=False)
        self.assertEqual(done["imageDigest"], NEW)
        self.assertEqual(done["apiService"]["taskDefinition"], "marathon-photo-dev-api:7")
        self.assertEqual(session.cf.values["Phase4ApiImageDigest"], NEW)
        # Running the release again is refused: the API is no longer on the previous image.
        with self.assertRaisesRegex(ValueError, "api_not_on_source"):
            release.changeset(session, None, record(), rollback=False)
        back = release.changeset(session, None, record(), rollback=True)
        self.assertRegex(back["changeSetName"], r"^p5-010-rollback-[0-9a-f]{8}$")
        explicit = [p for p in session.cf.requests[-1]["Parameters"] if "ParameterValue" in p]
        self.assertEqual(
            explicit, [{"ParameterKey": "Phase4ApiImageDigest", "ParameterValue": OLD}]
        )
        with fresh():
            undone = release.execute(session, None, back["changeSetName"], record(), rollback=True)
        self.assertEqual(undone["imageDigest"], OLD)
        self.assertEqual(session.ecs.image, OLD)

    def test_p4_009_release_names_its_tag_and_change_sets(self) -> None:
        """P4-009 is released with this tool; its names never pass as P5-010's or back."""
        p4009 = record(reference=P4009)
        session = self.published()
        session.ecr.tags[release.tag(p4009)] = session.ecr.tags.pop(release.tag(record()))
        result = release.changeset(session, None, p4009, rollback=False)
        self.assertRegex(result["nextIfReviewed"], r"^execute p4-009-api-[0-9a-f]{8}$")
        self.assertEqual(session.cf.requests[-1]["Description"], P4009)
        name = result["changeSetName"]
        with fresh(), self.assertRaisesRegex(ValueError, "change_set_name_binding"):
            release.execute(session, None, "p5-010-api-" + name[-8:], p4009, rollback=False)
        with fresh(), self.assertRaisesRegex(ValueError, "change_set_name_binding"):
            release.execute(session, None, name, record(), rollback=False)
        self.assertEqual(session.cf.executed, [])
        with fresh():
            done = release.execute(session, None, name, p4009, rollback=False)
        self.assertEqual(done["imageDigest"], NEW)
        back = release.changeset(session, None, p4009, rollback=True)
        self.assertRegex(back["changeSetName"], r"^p4-009-rollback-[0-9a-f]{8}$")

    def test_rollback_needs_the_previous_image_in_the_registry(self) -> None:
        session = self.published()
        session.cf.values["Phase4ApiImageDigest"] = NEW
        session.ecs.image = NEW
        session.ecr.digests.discard(OLD)
        with self.assertRaisesRegex(ValueError, "rollback_image"):
            release.changeset(session, None, record(), rollback=True)

    def test_execute_rechecks_name_template_and_values(self) -> None:
        cases = (
            (lambda s, n: ("p5-010-rollback-" + n[-8:], {}), "change_set_name_binding"),
            (lambda s, n: (n, {"template": {"Resources": {}}}), "change_set_template"),
            (lambda s, n: (n, {"value": {"Phase4ApiImageDigest": OLD}}), "change_set_image"),
            (lambda s, n: (n, {"value": {"Phase4ActivateApi": "false"}}), "change_set_parameter"),
        )
        for prepare, label in cases:
            session = self.published()
            name = release.changeset(session, None, record(), rollback=False)["changeSetName"]
            used, change = prepare(session, name)
            if "template" in change:
                session.cf.change_template = change["template"]
            session.cf.change_parameter_override = change.get("value", {})
            with fresh(), self.assertRaisesRegex(ValueError, label):
                release.execute(session, None, used, record(), rollback=False)
            self.assertEqual(session.cf.executed, [], label)

    def test_execute_refuses_stale_credentials(self) -> None:
        session = self.published()
        name = release.changeset(session, None, record(), rollback=False)["changeSetName"]
        with mock.patch.object(release, "require_fresh_credentials", side_effect=ValueError("x")):
            with self.assertRaises(ValueError):
                release.execute(session, None, name, record(), rollback=False)
        self.assertEqual(session.cf.executed, [])

    def test_wait_reads_back_status_template_image_and_service(self) -> None:
        session = self.published()
        session.cf.values["Phase4ApiImageDigest"] = NEW
        session.ecs.move_to(NEW)
        self.assertEqual(release.wait_for_stack(session, None, record(), False)["imageDigest"], NEW)
        for mutate, label in (
            (lambda s: setattr(s.cf, "status", "UPDATE_ROLLBACK_COMPLETE"), "stack_update_failed"),
            (lambda s: s.cf.templates["HostedRuntime"].update(X=1), "template_readback"),
            (lambda s: s.cf.values.update(Phase4ApiImageDigest=OLD), "image_readback"),
            (lambda s: setattr(s.ecs, "image", OLD), "api_image_not_as_expected"),
        ):
            changed = self.published()
            changed.cf.values["Phase4ApiImageDigest"] = NEW
            changed.ecs.move_to(NEW)
            mutate(changed)
            with self.assertRaisesRegex(ValueError, label):
                release.wait_for_stack(changed, None, record(), False)


class Publish(unittest.TestCase):
    def sealed(self, **changes: str) -> dict[str, str]:
        value = {
            "imageManifestDigest": NEW,
            "imageConfigDigest": CONFIG,
            "sourceArchiveSha256": ARCHIVE_SHA,
        }
        value.update(changes)
        return value

    def test_publish_needs_a_matching_seal_and_reuses_an_identical_tag(self) -> None:
        for changes in (
            {"imageManifestDigest": OLD},
            {"imageConfigDigest": OLD},
            {"sourceArchiveSha256": "e" * 64},
        ):
            with (
                mock.patch.object(api_artifacts, "verify", return_value=self.sealed(**changes)),
                self.assertRaisesRegex(ValueError, "api_artifact_binding"),
            ):
                release.publish_api(FakeSession(), None, Path("x"), record())
        session = FakeSession()
        session.ecr.tags[release.tag(record())] = NEW
        with mock.patch.object(api_artifacts, "verify", return_value=self.sealed()) as verify:
            result = release.publish_api(session, None, Path("x"), record())
        verify.assert_called_once_with(Path("x"), SOURCE)
        self.assertEqual(result, {"apiPublished": True, "existingIdenticalImageReused": True})
        session.ecr.tags[release.tag(record())] = OLD
        with (
            mock.patch.object(api_artifacts, "verify", return_value=self.sealed()),
            self.assertRaisesRegex(ValueError, "tag_conflict"),
        ):
            release.publish_api(session, None, Path("x"), record())

    def test_tag_names_the_release_and_commit(self) -> None:
        self.assertEqual(release.tag(record()), "p5-010-api-ccccccc")
        self.assertEqual(release.tag(record(reference=P4009)), "p4-009-api-ccccccc")


class Guards(unittest.TestCase):
    """Every guard of the release tool fails a test when it is removed (QA, P5-010)."""

    def published(self) -> FakeSession:
        session = FakeSession()
        session.ecr.tags[release.tag(record())] = NEW
        session.ecr.digests.add(NEW)
        return session

    def test_expected_changes_are_exactly_the_api_task_and_service(self) -> None:
        self.assertEqual(
            release.EXPECTED_CHANGES,
            {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")},
        )
        verdict = release.classify({"ApiTask": ("Modify", "True")})
        self.assertEqual(verdict, {"unexpected": [], "missing": ["ApiService"]})
        verdict = release.classify(
            {"ApiTask": ("Modify", "Conditional"), "ApiService": ("Modify", "False")}
        )
        self.assertEqual(verdict, {"unexpected": ["ApiTask"], "missing": []})

    def test_missing_change_is_reported_and_blocks_execution(self) -> None:
        session = self.published()
        del session.cf.change_entries["ApiService"]
        result = release.changeset(session, None, record(), rollback=False)
        self.assertEqual(result["missing"], ["ApiService"])
        self.assertIsNone(result["nextIfReviewed"])
        with fresh(), self.assertRaisesRegex(ValueError, "change_set_not_as_expected"):
            release.execute(session, None, result["changeSetName"], record(), rollback=False)

    def test_changeset_refuses_inactive_api_odd_parameters_and_a_failed_change_set(self) -> None:
        for mutate, label in (
            (lambda s: s.cf.values.update(Phase4ActivateApi="false"), "api_not_active"),
            (lambda s: s.cf.values.update(Extra="x"), "live_parameters"),
            (lambda s: setattr(s.ecs, "image", CONFIG), "api_image_not_as_expected"),
            (lambda s: setattr(s.cf, "change_status", "FAILED"), "change_set_failed"),
        ):
            session = self.published()
            mutate(session)
            with self.assertRaisesRegex(ValueError, label):
                release.changeset(session, None, record(), rollback=False)

    def test_execute_rechecks_status_reference_and_parameter_set(self) -> None:
        for mutate, label in (
            (lambda s: setattr(s.cf, "execution_status", "UNAVAILABLE"), "not_executable"),
            (lambda s: setattr(s.cf, "change_status", "FAILED"), "not_executable"),
            (lambda s: setattr(s.cf, "change_description", "P5-010-OTHER-1"), "reference"),
            (lambda s: setattr(s.cf, "change_drop_parameter", "FaceProvider"), "parameters"),
        ):
            session = self.published()
            name = release.changeset(session, None, record(), rollback=False)["changeSetName"]
            mutate(session)
            with fresh(), self.assertRaisesRegex(ValueError, "change_set_" + label):
                release.execute(session, None, name, record(), rollback=False)
            self.assertEqual(session.cf.executed, [], label)

    def test_change_set_creation_has_a_deadline(self) -> None:
        session = self.published()
        session.cf.change_status = "CREATE_IN_PROGRESS"
        clock = iter([0.0, 1.0, 200.0])
        with (
            mock.patch.object(release.time, "monotonic", lambda: next(clock)),
            mock.patch.object(release.time, "sleep", lambda seconds: None),
            self.assertRaisesRegex(ValueError, "change_set_deadline"),
        ):
            release.changeset(session, None, record(), rollback=False)

    def test_wait_reads_back_activation(self) -> None:
        session = self.published()
        session.cf.values.update(Phase4ApiImageDigest=NEW, Phase4ActivateApi="false")
        session.ecs.move_to(NEW)
        with self.assertRaisesRegex(ValueError, "activation_readback"):
            release.wait_for_stack(session, None, record(), False)

    def test_preflight_needs_a_digest_parameter(self) -> None:
        session = FakeSession()
        session.cf.values["Phase4ApiImageDigest"] = "latest"
        with self.assertRaisesRegex(ValueError, "current_image_parameter"):
            release.preflight(session, None)

    def test_base_template_file_is_hash_bound(self) -> None:
        changed = dict(BASE)
        changed["stacks"] = {**BASE["stacks"]}
        changed["stacks"]["HostedRuntime"] = {
            **BASE["stacks"]["HostedRuntime"],
            "releaseSha256": "0" * 64,
        }
        with (
            mock.patch.object(release, "base_manifest", return_value=changed),
            self.assertRaisesRegex(ValueError, "base_template_file"),
        ):
            release.release_parameters()

    def test_registry_lookup_by_digest_must_return_that_digest(self) -> None:
        session = FakeSession()
        self.assertTrue(release.image_in_registry(session, None, OLD))
        session.ecr.digest_answer = NEW
        self.assertFalse(release.image_in_registry(session, None, OLD))
        self.assertFalse(release.image_in_registry(FakeSession(), None, NEW))

    def test_reference_must_be_a_full_reference_of_a_named_release(self) -> None:
        for reference in (
            "P5-010-SHORT",
            "p5-010-download-filename-1",
            "P5-010-A B C D E F",
            "P4-009-SHORT",
            "P4-008-FACE-SEARCH-1",
            "P5-007-DOWNLOAD-ROLE-1",
            "XP4-009-ROSTER-EDITING-1",
        ):
            with self.assertRaisesRegex(ValueError, "approval_reference"):
                tools = ROOT / "infra/.tools"
                tools.mkdir(exist_ok=True)
                directory = Path(tempfile.mkdtemp(dir=tools))
                self.addCleanup(shutil.rmtree, directory)
                path = directory / "record.json"
                path.write_text(json.dumps(record(reference=reference)))
                release.load_record(path)


def oci_archive(directory: Path, layer: bytes = b"layer-bytes-0123456789") -> dict[str, Any]:
    """A tiny OCI layout: one image manifest, a config blob and one layer."""
    import hashlib
    import tarfile

    def digest(data: bytes) -> str:
        return "sha256:" + hashlib.sha256(data).hexdigest()

    config = b'{"architecture":"arm64"}'
    manifest = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"digest": digest(config), "size": len(config)},
            "layers": [{"digest": digest(layer), "size": len(layer)}],
        }
    ).encode()
    index = json.dumps({"manifests": [{"digest": digest(manifest)}]}).encode()
    path = directory / api_artifacts.ARCHIVE
    with tarfile.open(path, "w") as handle:
        for name, data in (
            ("index.json", index),
            ("blobs/sha256/" + digest(manifest)[7:], manifest),
            ("blobs/sha256/" + digest(config)[7:], config),
            ("blobs/sha256/" + digest(layer)[7:], layer),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            handle.addfile(info, io.BytesIO(data))
    return {"image": digest(manifest), "config": digest(config), "layer": digest(layer)}


class Upload(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory)
        self.oci = oci_archive(self.directory)
        self.record = record(imageDigest=self.oci["image"])

    def publish(self, session: FakeSession, wanted: dict[str, str] | None = None) -> Any:
        wanted = wanted or self.record
        sealed = {
            "imageManifestDigest": wanted["imageDigest"],
            "imageConfigDigest": wanted["imageConfigDigest"],
            "sourceArchiveSha256": wanted["sourceArchiveSha256"],
        }
        with mock.patch.object(api_artifacts, "verify", return_value=sealed):
            return release.publish_api(session, None, self.directory, wanted)

    def test_uploads_every_missing_blob_then_the_manifest_under_the_tag(self) -> None:
        session = FakeSession()
        session.ecr.present[self.oci["config"]] = len(b'{"architecture":"arm64"}')
        self.assertEqual(
            self.publish(session), {"apiPublished": True, "tag": release.tag(self.record)}
        )
        self.assertEqual(set(session.ecr.blobs), {self.oci["layer"]})
        self.assertEqual(session.ecr.blobs[self.oci["layer"]], b"layer-bytes-0123456789")
        (put,) = session.ecr.put
        self.assertEqual(put["imageDigest"], self.oci["image"])
        self.assertEqual(put["imageTag"], release.tag(self.record))

    def test_upload_guards(self) -> None:
        for mutate, wanted, label in (
            (lambda s: setattr(s.ecr, "mutability", "MUTABLE"), None, "repository_binding"),
            (None, record(imageDigest=NEW), "manifest_digest"),
            (lambda s: setattr(s.ecr, "ack_shift", 1), None, "registry_upload_ack"),
            (lambda s: setattr(s.ecr, "complete_digest", OLD), None, "registry_blob_digest"),
            (lambda s: setattr(s.ecr, "put_digest", OLD), None, "registry_manifest_digest"),
        ):
            session = FakeSession()
            if mutate:
                mutate(session)
            with self.assertRaisesRegex(ValueError, label):
                self.publish(session, wanted)
            if label != "registry_manifest_digest":  # That check reads put_image's answer.
                self.assertEqual(session.ecr.put, [], label)

    def test_blob_size_must_match_its_descriptor(self) -> None:
        oci_archive(self.directory, layer=b"short")
        # The manifest still names the layer it was built with; rebuild with a lying size.
        import tarfile

        with tarfile.open(self.directory / api_artifacts.ARCHIVE) as handle:
            index = json.load(handle.extractfile("index.json"))  # type: ignore[arg-type]
            names = {m.name: handle.extractfile(m).read() for m in handle.getmembers()}  # type: ignore[union-attr]
        manifest_name = "blobs/sha256/" + index["manifests"][0]["digest"][7:]
        manifest = json.loads(names.pop(manifest_name))
        manifest["layers"][0]["size"] += 1
        body = json.dumps(manifest).encode()
        import hashlib

        image = "sha256:" + hashlib.sha256(body).hexdigest()
        names["blobs/sha256/" + image[7:]] = body
        names["index.json"] = json.dumps({"manifests": [{"digest": image}]}).encode()
        with tarfile.open(self.directory / api_artifacts.ARCHIVE, "w") as handle:
            for name, data in names.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                handle.addfile(info, io.BytesIO(data))
        with self.assertRaisesRegex(ValueError, "^registry_blob$"):
            self.publish(FakeSession(), record(imageDigest=image))


class LocalArchive(unittest.TestCase):
    def test_archive_of_a_commit_in_a_temporary_repository(self) -> None:
        import hashlib
        import subprocess

        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)

        def git(*args: str) -> bytes:
            return subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=t",
                    "-c",
                    "user.email=t@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.hooksPath=.no-hooks",
                    *args,
                ],
                cwd=directory,
                check=True,
                capture_output=True,
            ).stdout

        git("init", "-q")
        (directory / "a.txt").write_bytes(b"line one\nline two\n")
        git("add", "a.txt")
        git("commit", "-q", "-m", "x")
        commit = git("rev-parse", "HEAD").decode().strip()
        expected = hashlib.sha256(
            git("-c", "core.autocrlf=false", "archive", "--format=tar", commit)
        ).hexdigest()
        with mock.patch.object(api_artifacts, "ROOT", directory):
            self.assertEqual(api_artifacts.local_source_archive_sha256(commit), expected)
            with self.assertRaisesRegex(ValueError, "source_commit_unavailable"):
                api_artifacts.local_source_archive_sha256("0" * 40)
            with self.assertRaisesRegex(ValueError, "source_sha"):
                api_artifacts.local_source_archive_sha256(commit[:12])
        # core.autocrlf=false: archives keep LF even where checkouts convert to CRLF.
        with mock.patch.object(api_artifacts.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=b"")
            api_artifacts.local_source_archive_sha256(commit)
        self.assertEqual(run.call_args.args[0][:3], ["git", "-c", "core.autocrlf=false"])

    def test_artifact_failures_print_only_labels(self) -> None:
        for error, expected in (
            (ValueError("api_manifest_binding"), "api_manifest_binding"),
            (OSError("C:/secret/path"), "OSError"),
        ):
            out = io.StringIO()
            with (
                mock.patch.object(api_artifacts, "main", side_effect=error),
                redirect_stdout(out),
                self.assertRaises(SystemExit),
            ):
                api_artifacts.safe_main()
            self.assertEqual(json.loads(out.getvalue()), {"completed": False, "label": expected})


class Output(unittest.TestCase):
    def test_failures_print_only_labels(self) -> None:
        for error, expected in (
            (ValueError("api_not_on_source"), "api_not_on_source"),
            (ValueError("secret value sha256:abc"), "ValueError"),
            (RuntimeError("anything"), "RuntimeError"),
        ):
            out = io.StringIO()
            with (
                mock.patch.object(release, "main", side_effect=error),
                redirect_stdout(out),
                self.assertRaises(SystemExit),
            ):
                release.safe_main()
            printed = json.loads(out.getvalue())
            self.assertEqual(printed, {"completed": False, "label": expected, "awsErrorCode": None})

    def test_preflight_needs_no_record_and_other_steps_do(self) -> None:
        with (
            mock.patch("sys.argv", ["api_release.py", "changeset"]),
            self.assertRaisesRegex(ValueError, "record_required"),
        ):
            release.main()

    def test_aws_error_codes_are_shown_only_when_plain(self) -> None:
        for code, shown in (("AccessDenied", "AccessDenied"), ("bad code; x", None)):
            error = RuntimeError("x")
            error.response = {"Error": {"Code": code}}  # type: ignore[attr-defined]
            out = io.StringIO()
            with (
                mock.patch.object(release, "main", side_effect=error),
                redirect_stdout(out),
                self.assertRaises(SystemExit),
            ):
                release.safe_main()
            self.assertEqual(json.loads(out.getvalue())["awsErrorCode"], shown)

    def test_publish_needs_five_minutes_of_credentials_before_any_call(self) -> None:
        tools = ROOT / "infra/.tools"
        tools.mkdir(exist_ok=True)
        directory = Path(tempfile.mkdtemp(dir=tools))
        self.addCleanup(shutil.rmtree, directory)
        path = directory / "record.json"
        path.write_text(json.dumps(record()))
        argv = ["api_release.py", "--record", str(path), "publish-api", "--artifacts", "x"]
        with (
            mock.patch("sys.argv", argv),
            mock.patch("release_deploy.credential_seconds", return_value=299),
            mock.patch.object(release, "aws") as aws,
            self.assertRaisesRegex(ValueError, "refresh_credentials_before_this_step"),
        ):
            release.main()
        aws.assert_not_called()
        # Five minutes is enough for publishing (execute needs ten).
        with (
            mock.patch("sys.argv", argv),
            mock.patch("release_deploy.credential_seconds", return_value=301),
            mock.patch.object(release, "aws", side_effect=RuntimeError("stop")) as aws,
            self.assertRaisesRegex(RuntimeError, "stop"),
        ):
            release.main()
        aws.assert_called_once()


if __name__ == "__main__":
    unittest.main()
