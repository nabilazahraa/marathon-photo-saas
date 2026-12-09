"""Offline checks of the combined-release templates, manifest and launcher. No AWS calls."""

import json
import re
import tempfile
import time
import unittest
from pathlib import Path

import release_deploy as deploy
import release_private_task as task
import release_templates as templates

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads(templates.output_path(name).read_bytes())


class TemplateTests(unittest.TestCase):
    def test_committed_templates_are_current_and_only_listed_deltas(self):
        files = templates.build()
        for name, data in files.items():
            self.assertEqual(templates.output_path(name).read_bytes(), data, name)

    def test_manifest_binds_base_and_release_hashes(self):
        manifest = deploy.manifest()
        self.assertEqual(manifest["release"], templates.RELEASE)
        for name, binding in manifest["stacks"].items():
            self.assertEqual(binding["baseSha256"], templates.BASES[name][1])
            self.assertEqual(
                binding["releaseSha256"], deploy.sha(templates.output_path(name).read_bytes())
            )

    def test_no_address_or_secret_committed(self):
        for path in [*(HERE / "release").glob("*.json")]:
            text = path.read_text()
            self.assertIsNone(re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text))

    def test_sandbox_recipient_is_one_exact_optional_identity(self):
        pattern = templates.SANDBOX_PARAMETER["AllowedPattern"]
        self.assertTrue(templates.SANDBOX_PARAMETER["NoEcho"])
        self.assertEqual(templates.SANDBOX_PARAMETER["Default"], "")
        self.assertRegex("", pattern)
        self.assertRegex("runner@example.invalid", pattern)
        for bad in ["*@example.invalid", "a?@example.invalid", "a@b", "a@example.invalid,b@x.io"]:
            self.assertNotRegex(bad, pattern)
        for name, resource in [
            ("Application", "DemoApiRoleDefaultPolicy5BF8A044"),
            ("SecurityFoundation", "RuntimeBoundary"),
        ]:
            doc = load(name)
            statements = {
                s.get("Sid"): s
                for s in doc["Resources"][resource]["Properties"]["PolicyDocument"]["Statement"]
            }
            self.assertEqual(
                statements["OnlyLoginSender"]["Resource"][-1], templates.SANDBOX_IDENTITY
            )
            self.assertEqual(
                statements["DenyOtherSendingResources"]["NotResource"][-1],
                templates.SANDBOX_IDENTITY,
            )
            # The sender restriction still applies to every send.
            self.assertEqual(
                statements["DenyOtherSenders"]["Condition"]["StringNotEquals"],
                {"ses:FromAddress": {"Ref": "SenderAddress"}},
            )

    def test_face_permissions_are_collection_scoped(self):
        boundary = load("SecurityFoundation")["Resources"]["RuntimeBoundary"]["Properties"][
            "PolicyDocument"
        ]["Statement"]
        face = [s for s in boundary if s.get("Sid") == "FaceCollections"]
        self.assertEqual(face, [templates.BOUNDARY_FACE])
        api = load("Application")["Resources"]["DemoApiRoleDefaultPolicy5BF8A044"]["Properties"][
            "PolicyDocument"
        ]["Statement"]
        self.assertIn(templates.API_FACE, api)
        self.assertNotIn("rekognition:CreateCollection", json.dumps(templates.API_FACE))
        worker = load("Processing")["Resources"]["WorkerRoleDefaultPolicy1750E153"]["Properties"][
            "PolicyDocument"
        ]["Statement"]
        self.assertIn(templates.WORKER_FACE, worker)
        for statement in (templates.API_FACE, templates.WORKER_FACE, templates.BOUNDARY_FACE):
            self.assertEqual(statement["Resource"], templates.COLLECTIONS)

    def test_api_environment_and_holding_revision(self):
        doc = load("HostedRuntime")
        env = doc["Resources"]["ApiTask"]["Properties"]["ContainerDefinitions"][0]["Environment"]
        self.assertIn({"Name": "MARATHON_FACE_PROVIDER", "Value": {"Ref": "FaceProvider"}}, env)
        self.assertIn(
            {"Name": "MARATHON_PAYMENT_TEST_MODE", "Value": {"Ref": "PaymentTestMode"}}, env
        )
        self.assertIn({"Name": "MARATHON_ENVIRONMENT", "Value": "development"}, env)
        self.assertEqual(doc["Parameters"]["PaymentTestMode"]["Default"], "false")
        self.assertEqual(doc["Parameters"]["FaceProvider"]["Default"], "disabled")
        self.assertEqual(
            doc["Parameters"]["Phase4PreviousApiTaskArn"]["AllowedValues"],
            [templates.CURRENT_API_TASK],
        )
        base = json.loads((HERE / templates.BASES["HostedRuntime"][0]).read_bytes())
        self.assertEqual(
            doc["Resources"]["InitializationTask"], base["Resources"]["InitializationTask"]
        )
        threshold = doc["Parameters"]["FaceMatchThreshold"]["AllowedPattern"]
        for good in ["", "99", "99.5", "100", "50.25"]:
            self.assertRegex(good, threshold)
        for bad in ["49", "101", "99.999", "abc"]:
            self.assertNotRegex(bad, threshold)

    def test_processing_records_live_activation_and_parameterised_code(self):
        doc = load("Processing")
        resources = doc["Resources"]
        for name in ("Worker11F36D0F", "UploadCleanup938E33F2"):
            properties = resources[name]["Properties"]
            self.assertEqual(properties["Code"]["S3Key"], {"Ref": "WorkerPackageKey"})
            self.assertNotIn("ReservedConcurrentExecutions", properties)
        mapping = resources["WorkerSqsEventSourceMarathonPhotoDevProcessingE03DEBBDB78E8661"][
            "Properties"
        ]
        self.assertEqual(
            (mapping["Enabled"], mapping["BatchSize"], mapping["ScalingConfig"]),
            (True, 1, {"MaximumConcurrency": 8}),
        )
        schedule = resources["UploadCleanupSchedule66CEE25C"]["Properties"]
        self.assertEqual(schedule["State"], "ENABLED")
        self.assertTrue(
            schedule["Targets"][0]["Input"]["Fn::Join"][1][-1].endswith('"purge_face_data":true}')
        )

    def test_templates_fit_inline_body_limit(self):
        for name in templates.BASES:
            self.assertLess(len(templates.output_path(name).read_bytes()), 51200, name)


class LauncherTests(unittest.TestCase):
    def request(self, **changes):
        now = int(time.time())
        value = {
            "manifest": deploy.manifest_hash(),
            "approval": "P6-001-RELEASE-20261210",
            "mode": "migrate",
            "task": "arn:aws:ecs:us-east-1:089296488629:task-definition/marathon-photo-dev-api:5",
            "notBefore": now - 10,
            "expires": now + 900,
            "nonce": "0" * 32,
            "inventory": "a" * 64,
            "core": "b" * 64,
            "backup": (
                "arn:aws:rds:us-east-1:089296488629:snapshot:rds:marathonphotodev-database-v1-x"
            ),
            "quiescentAt": now,
            "image": "sha256:" + "c" * 64,
            "imageConfig": "sha256:" + "d" * 64,
        }
        value.update(changes)
        return value

    def test_private_request_validation(self):
        digest = deploy.manifest_hash()
        task.validate(self.request(), digest)
        for bad in [
            {"mode": "forwarding"},
            {"approval": "not-an-approval"},
            {"image": "latest"},
            {"expires": int(time.time()) + 5000},
            {"backup": "arn:aws:rds:us-east-1:089296488629:snapshot:other"},
        ]:
            with self.assertRaises(ValueError):
                task.validate(self.request(**bad), digest)
        missing = self.request()
        del missing["imageConfig"]
        with self.assertRaises(ValueError):
            task.validate(missing, digest)

    def test_sealed_override_fits_and_carries_no_plain_request(self):
        sealed = deploy.seal(self.request(), "x" * 32)
        result = deploy.overrides(deploy.manifest_hash(), sealed)
        text = json.dumps(result)
        self.assertNotIn("P6-001-RELEASE", text)
        self.assertEqual(task.AAD, deploy.AAD)
        self.assertIn("release_private_task", text)

    def test_record_validation(self):
        (deploy.ROOT / "infra/.tools").mkdir(exist_ok=True)
        good = {
            "reference": "P6-001-RELEASE-20261210",
            "imageDigest": "sha256:" + "1" * 64,
            "imageConfigDigest": "sha256:" + "2" * 64,
            "sourceArchiveSha256": "3" * 64,
            "workerPackageKey": "4" * 64 + ".zip",
            "frontendArchiveSha256": "5" * 64,
            "frontendZipSha256": "6" * 64,
            "faceMatchThreshold": "99",
            "sandboxRecipientAddress": "runner@example.invalid",
        }
        with tempfile.TemporaryDirectory(dir=deploy.ROOT / "infra/.tools") as directory:
            path = Path(directory) / "record.json"
            path.write_text(json.dumps(good))
            self.assertEqual(deploy.load_record(path)["faceMatchThreshold"], "99")
            for key, value in [
                ("faceMatchThreshold", ""),
                ("sandboxRecipientAddress", "*@example.invalid"),
                ("workerPackageKey", "../x.zip"),
            ]:
                path.write_text(json.dumps({**good, key: value}))
                with self.assertRaises(ValueError):
                    deploy.load_record(path)
        with tempfile.TemporaryDirectory() as outside:
            path = Path(outside) / "record.json"
            path.write_text(json.dumps(good))
            with self.assertRaises(ValueError):
                deploy.load_record(path)

    def test_step_parameters(self):
        record = {
            "sandboxRecipientAddress": "",
            "imageDigest": "sha256:" + "1" * 64,
            "faceMatchThreshold": "99",
            "workerPackageKey": "4" * 64 + ".zip",
        }
        dormant = deploy.step_parameters("HostedRuntime:dormant", record)
        self.assertEqual(dormant["Phase4ActivateApi"], "false")
        self.assertEqual(dormant["Phase4PreviousApiTaskArn"], templates.CURRENT_API_TASK)
        self.assertEqual(dormant["PaymentTestMode"], "true")
        self.assertEqual(
            deploy.step_parameters("HostedRuntime:activate", record), {"Phase4ActivateApi": "true"}
        )


if __name__ == "__main__":
    unittest.main()
