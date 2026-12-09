"""Focused new-launcher tests: no AWS, development database or outbound request."""

import copy
import hashlib
import http.cookiejar
import io
import json
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import quote

import phase4_contract as contract
import phase4_deploy as deploy
import phase4_forwarding as forwarding
import phase4_launch as launch
import phase4_otp as otp
import phase4_private_task as private
import phase4_publish as publish
import test_artifact_seal as fixtures


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=contract.ROOT / "infra/.tools")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def request(self, mode="migrate"):
        value = contract.private_request(
            "a" * 64,
            {"reference": "P6-001-TEST-20261208"},
            mode,
            f"arn:aws:ecs:{contract.REGION}:{contract.ACCOUNT}:task-definition/"
            "marathon-photo-dev-api:4",
            inventory=secrets.token_hex(32),
            core=secrets.token_hex(32),
            backup=f"arn:aws:rds:{contract.REGION}:{contract.ACCOUNT}:snapshot:rds:"
            "marathonphotodev-database-v1-2026-12-08-07-08",
            quiescentAt=int(time.time()),
        )
        if mode == "forwarding":
            value.update(hops=1, rateKey=secrets.token_hex(32))
        return value

    def test_both_packed_commands_and_encrypted_requests_fit_ecs(self):
        for mode in ["migrate", "forwarding"]:
            value = self.request(mode)
            private.validate(value, "a" * 64)
            sealed = contract.seal(value, "synthetic-password-for-focused-test")
            result = launch.overrides(mode, "a" * 64, sealed)
            self.assertLessEqual(len(contract.canonical(result)), 8192)
            self.assertNotIn(value["nonce"], contract.canonical(result).decode())
            compile(result["containerOverrides"][0]["command"][2], "<packed>", "exec")
        with self.assertRaisesRegex(ValueError, "ecs_override_size"):
            launch.overrides("migrate", "a" * 64, "a" * 8192)

    def test_private_request_rejects_expiry_extra_fields_bad_mode_and_types(self):
        for key, bad in [
            ("expires", 1),
            ("nonce", "bad"),
            ("mode", "sql"),
            ("quiescentAt", True),
            ("inventory", "bad"),
            ("unexpected", "field"),
        ]:
            with self.subTest(key=key):
                value = self.request()
                value[key] = bad
                with self.assertRaises(ValueError):
                    private.validate(value, "a" * 64)
        value = self.request("forwarding")
        value["hops"] = True
        with self.assertRaises(ValueError):
            private.validate(value, "a" * 64)

    def test_journal_mac_and_interrupted_stage_fail_closed(self):
        path = self.root / "state.json"
        key = b"synthetic journal key"
        state = deploy.journal(path, "a" * 64, key)
        deploy.begin_stage(state, "migrate")
        deploy.save(path, state, key)
        restored = deploy.journal(path, "a" * 64, key)
        with self.assertRaisesRegex(ValueError, "unfinished_stage"):
            deploy.begin_stage(restored, "migrate")
        deploy.begin_stage(restored, "rollback")
        wrapper = json.loads(path.read_bytes())
        wrapper["state"]["completed"] = ["migrate"]
        path.write_bytes(contract.canonical(wrapper))
        with self.assertRaisesRegex(ValueError, "journal_binding"):
            deploy.journal(path, "a" * 64, key)

    def test_approval_rejects_a_merged_head_without_the_frozen_package(self):
        manifest = self.root / "operation.json"
        manifest.write_bytes(
            contract.canonical(
                {
                    "account": contract.ACCOUNT,
                    "region": contract.REGION,
                    "filesSha256": {},
                }
            )
        )
        decision = self.root / "approval.json"
        decision.write_bytes(
            contract.canonical(
                {
                    "manifestSha256": contract.sha(manifest.read_bytes()),
                    "gate": "production_aws",
                    "approvedBy": "Shaheer Tariq",
                    "approvedHead": "a" * 40,
                    "reference": "P6-001-TEST-20261208",
                }
            )
        )
        with patch.object(
            contract.subprocess,
            "run",
            side_effect=[
                subprocess.CompletedProcess([], 0),
                subprocess.CompletedProcess([], 1, b""),
            ],
        ):
            with self.assertRaisesRegex(ValueError, "approved_head_package_mismatch"):
                contract.approval(manifest, decision)

    def test_offline_default_does_not_authenticate(self):
        with (
            patch.object(sys, "argv", ["phase4_deploy.py"]),
            patch.object(deploy, "verify_package", return_value=({}, "a" * 64)),
            patch.object(deploy, "session") as aws,
            patch("builtins.print"),
        ):
            deploy.main()
        aws.assert_not_called()

    def test_result_waits_for_delayed_logs_without_task_reexecution(self):
        logs = Mock()
        logs.get_log_events.side_effect = [
            {"events": []},
            {"events": [{"message": '{"phase4PrivateCompleted":true}'}]},
        ]
        with patch.object(launch.time, "sleep"):
            self.assertEqual(
                launch.task_result(logs, "runtime/api/" + "a" * 32),
                {"phase4PrivateCompleted": True},
            )
        self.assertEqual(logs.get_log_events.call_count, 2)

    def test_partial_rollback_distinguishes_baseline_from_candidate(self):
        candidate = {"Resources": {}}
        path = self.root / "Ses.candidate.template.json"
        path.write_bytes(contract.canonical(candidate) + b"\n")
        baseline = {"Resources": {"Before": {}}}
        manifest = {
            "stacks": {
                "Ses": {
                    "id": "existing",
                    "baselineSha256": contract.sha(contract.canonical(baseline) + b"\n"),
                }
            }
        }
        cf = Mock()
        cf.get_template.side_effect = [
            {"TemplateBody": baseline},
            {"TemplateBody": candidate},
            {"TemplateBody": {"unreviewed": True}},
        ]
        with patch.object(deploy, "PHASE4", self.root):
            self.assertFalse(deploy.candidate_applied(cf, manifest, "Ses"))
            self.assertTrue(deploy.candidate_applied(cf, manifest, "Ses"))
            with self.assertRaisesRegex(ValueError, "rollback_template_not_reviewed"):
                deploy.candidate_applied(cf, manifest, "Ses")

    def test_stack_readback_waits_for_this_changeset_not_stale_complete(self):
        baseline = {"Resources": {"Existing": {}}, "Parameters": {"Activate": {"Type": "String"}}}
        candidate = copy.deepcopy(baseline)
        candidate["Resources"]["Existing"]["Metadata"] = {"reviewed": True}
        (self.root / "Ses.candidate.template.json").write_bytes(
            contract.canonical(candidate) + b"\n"
        )
        manifest = {
            "stacks": {
                "Ses": {
                    "id": "existing-stack",
                    "roleArn": None,
                    "changedLogicalIds": ["Existing"],
                    "baselineSha256": contract.sha(contract.canonical(baseline) + b"\n"),
                }
            }
        }
        before = {
            "StackStatus": "UPDATE_COMPLETE",
            "Parameters": [{"ParameterKey": "Activate", "ParameterValue": "false"}],
        }
        after = copy.deepcopy(before)
        after["Parameters"][0]["ParameterValue"] = "true"
        cf = Mock()
        cf.describe_stacks.side_effect = [
            {"Stacks": [before]},
            {"Stacks": [before]},
            {"Stacks": [after]},
        ]
        cf.get_template.side_effect = [{"TemplateBody": baseline}, {"TemplateBody": candidate}]
        cf.create_change_set.return_value = {"Id": "changeset"}
        cf.describe_change_set.side_effect = [
            {
                "Status": "CREATE_COMPLETE",
                "ExecutionStatus": "AVAILABLE",
                "Changes": [
                    {
                        "ResourceChange": {
                            "Action": "Modify",
                            "LogicalResourceId": "Existing",
                            "Replacement": "False",
                        }
                    }
                ],
            },
            {"ExecutionStatus": "EXECUTE_IN_PROGRESS"},
            {"ExecutionStatus": "EXECUTE_COMPLETE"},
        ]
        with patch.object(deploy, "PHASE4", self.root), patch.object(deploy.time, "sleep"):
            deploy.stack_update(cf, manifest, "Ses", {"Activate": "true"}, "P6-001-TEST-20261208")
        self.assertEqual(cf.describe_stacks.call_count, 3)
        self.assertEqual(cf.get_template.call_count, 2)

    def test_policy_has_no_run_grant_before_exact_revision_binding(self):
        base = deploy.policy({}, "sender@example.invalid")
        self.assertFalse(
            any(s["Sid"] in {"PrivateTaskRun", "PrivateTaskPass"} for s in base["Statement"])
        )
        arn = self.request()["task"]
        final = deploy.policy({}, "sender@example.invalid", arn)
        grant = next(s for s in final["Statement"] if s["Sid"] == "PrivateTaskRun")
        self.assertEqual(grant["Resource"], arn)
        self.assertNotIn("ecs:subnet", json.dumps(grant))
        # R9: ECS Exec is a String condition key, in the existing StringEquals map.
        self.assertNotIn("Bool", grant["Condition"])
        self.assertEqual(
            grant["Condition"]["StringEquals"],
            {"aws:RequestedRegion": "us-east-1", "ecs:enable-execute-command": "false"},
        )

    def test_immutable_transport_reaches_tls_connect_for_both_modes(self):
        """Protocol integration only; no mocked SQL results or database claim."""
        source = subprocess.run(
            [
                "git",
                "show",
                "ba196f696d20f092024ed5a1fff34964c851cf1c:scripts/stage3/private_migration_task.py",
            ],
            cwd=contract.ROOT,
            check=True,
            capture_output=True,
        ).stdout
        core = b"synthetic immutable core"
        original = self.root / "private_migration_task.py"
        original.write_bytes(source)
        original.with_name("migrate_0017.py").write_bytes(core)
        ca = self.root / "ca.pem"
        ca.write_bytes(b"synthetic CA")
        for mode in ["migrate", "forwarding"]:
            old = types.ModuleType("test_old_private_transport")
            old.__file__ = str(original)
            exec(compile(source, str(original), "exec"), old.__dict__)
            value = self.request(mode)
            value["core"] = hashlib.sha256(core).hexdigest()
            password = "synthetic-private-bootstrap-password"
            sealed = contract.seal(value, password)
            fake = types.ModuleType("marathon_api.hosted_runtime")
            aws = Mock()
            aws.get_caller_identity.return_value = {
                "Account": contract.ACCOUNT,
                "Arn": f"arn:aws:sts::{contract.ACCOUNT}:assumed-role/"
                "MarathonPhotoDev-Initializer/focused-test",
            }
            aws.describe_db_instances.return_value = {
                "DBInstances": [
                    {
                        "DBInstanceArn": f"arn:aws:rds:{contract.REGION}:{contract.ACCOUNT}:db:"
                        + private.INSTANCE,
                        "DbiResourceId": "db-PGGQDMOTSYEX3J4E4QDKCEC3AA",
                        "Endpoint": {"Address": private.HOST, "Port": 5432},
                        "DBName": "marathon_photo_dev",
                        "DBInstanceStatus": "available",
                        "PubliclyAccessible": False,
                        "StorageEncrypted": True,
                        "KmsKeyId": old.KEY,
                    }
                ]
            }
            fake.aws_client = lambda service, client=aws: client
            fake.bootstrap_secret = lambda *args, secret=password: {"password": secret}
            fake.database_url = lambda *args: (
                "postgresql://marathon_bootstrap:synthetic@"
                + private.HOST
                + "/marathon_photo_dev?sslmode=verify-full&sslrootcert="
                + quote(str(ca), safe="")
            )
            initializer = types.ModuleType("marathon_api.initialize_hosted")
            initializer.verify_release = Mock()
            initializer.verify_bootstrap_sources = Mock()
            old.ecs_metadata = lambda: {
                "Cluster": launch.CLUSTER,
                "Family": "marathon-photo-dev-api",
                "Revision": 4,
                "Containers": [
                    {"Name": "api", "Image": contract.IMAGE_URI, "ImageID": private.CONFIG}
                ],
            }
            with (
                patch.dict(
                    sys.modules,
                    {
                        "marathon_api.hosted_runtime": fake,
                        "marathon_api.initialize_hosted": initializer,
                    },
                ),
                patch.object(private, "load", return_value=old),
                patch.object(private, "inventory", return_value=value["inventory"]),
                patch.dict(
                    "os.environ",
                    {
                        "MARATHON_MIGRATION_SEALED": sealed,
                        "MARATHON_DB_HOST": private.HOST,
                        "MARATHON_DB_SSLROOTCERT": str(ca),
                        "AWS_DEFAULT_REGION": contract.REGION,
                    },
                ),
                patch(
                    "psycopg.connect", side_effect=RuntimeError("transport_test_stop")
                ) as connect,
            ):
                with self.assertRaisesRegex(RuntimeError, "transport_test_stop"):
                    private.run("a" * 64)
                connect.assert_called_once()
                self.assertIn("sslmode=verify-full", connect.call_args.args[0])
            # Freshness, inventory and image bindings all ran before connect.
            initializer.verify_release.assert_called_once()


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ArtifactSealTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.source = self.fixture.source.rename(
            self.fixture.root / "application-source.tar"
        )
        self.fixture.archive = self.fixture.root / "api.oci.tar"

    def registry(self, manifest):
        client = Mock()
        client.describe_repositories.return_value = {
            "repositories": [
                {
                    "repositoryArn": f"arn:aws:ecr:{contract.REGION}:{contract.ACCOUNT}:repository/"
                    + contract.REPOSITORY,
                    "imageTagMutability": "IMMUTABLE",
                }
            ]
        }
        client.batch_get_image.side_effect = [
            {"images": [], "failures": [{"failureCode": "ImageNotFound"}]},
            {"images": [{"imageManifest": manifest.decode()}]},
        ]
        definition = json.loads(manifest)
        descriptors = (
            [definition["config"], *definition["layers"]] if "config" in definition else []
        )
        client.batch_check_layer_availability.return_value = {
            "layers": [
                {"layerDigest": d["digest"], "layerAvailability": "UNAVAILABLE"}
                for d in descriptors
            ],
            "failures": [],
        }
        client.initiate_layer_upload.return_value = {"partSize": 5 * 1024**2, "uploadId": "test"}
        client.upload_layer_part.side_effect = lambda **p: {
            "uploadId": p["uploadId"],
            "lastByteReceived": p["partLastByte"],
        }
        client.complete_layer_upload.side_effect = lambda **p: {"layerDigest": p["layerDigests"][0]}
        client.put_image.return_value = {
            "image": {"imageId": {"imageDigest": "sha256:" + contract.sha(manifest)}}
        }
        return client

    def test_registry_preserves_original_manifest_and_blob_bytes(self):
        descriptor, _ = self.fixture.build()
        expected = fixtures.seal.seal_api(self.fixture.archive, self.fixture.source)
        with tarfile.open(self.fixture.archive) as tar:
            manifest = tar.extractfile("blobs/sha256/" + descriptor["digest"][7:]).read()
            definition = json.loads(manifest)
            blobs = [
                tar.extractfile("blobs/sha256/" + d["digest"][7:]).read()
                for d in [definition["config"], *definition["layers"]]
            ]
        client = self.registry(manifest)
        with patch.object(publish, "IMAGE", descriptor["digest"]):
            result = publish.publish_api(client, self.fixture.root, expected)
        self.assertTrue(result["manifestBytesPreserved"])
        self.assertEqual(client.put_image.call_args.kwargs["imageManifest"].encode(), manifest)
        self.assertEqual(
            [c.kwargs["layerPartBlob"] for c in client.upload_layer_part.call_args_list], blobs
        )

    def test_registry_conflicting_immutable_tag_stops_without_upload(self):
        self.fixture.build()
        expected = fixtures.seal.seal_api(self.fixture.archive, self.fixture.source)
        client = self.registry(b"{}")
        client.batch_get_image.side_effect = None
        client.batch_get_image.return_value = {"images": [{"imageId": {"imageDigest": "bad"}}]}
        with self.assertRaisesRegex(ValueError, "existing_tag_conflict"):
            publish.publish_api(client, self.fixture.root, expected)
        client.initiate_layer_upload.assert_not_called()
        client.put_image.assert_not_called()

    def frontend(self, name=".amplify/static/a.txt", kind=None):
        archive = self.fixture.root / "frontend.tar"
        with tarfile.open(archive, "w") as tar:
            for filename, content in [
                (".amplify/deployment-manifest.json", b"{}"),
                (name, b"test"),
            ]:
                member = tarfile.TarInfo(filename)
                member.size = len(content)
                member.mode = 0o644
                if kind and filename == name:
                    member.type = kind
                tar.addfile(member, io.BytesIO(content))
        return archive

    def test_prebuilt_zip_is_portable_and_keeps_exact_files(self):
        archive = self.frontend()
        body = publish.frontend_zip(archive, contract.sha(archive.read_bytes()))
        self.assertEqual(body, publish.frontend_zip(archive, contract.sha(archive.read_bytes())))
        with zipfile.ZipFile(io.BytesIO(body)) as zipped:
            self.assertEqual(zipped.read("static/a.txt"), b"test")
            self.assertTrue(
                all(
                    i.create_system == 3 and i.compress_type == zipfile.ZIP_STORED
                    for i in zipped.infolist()
                )
            )

    def test_prebuilt_rejects_traversal_and_links(self):
        for name, kind in [(".amplify/../escape", None), (".amplify/link", tarfile.SYMTYPE)]:
            archive = self.frontend(name, kind)
            with self.assertRaisesRegex(ValueError, "frontend_archive_path"):
                publish.frontend_zip(archive, contract.sha(archive.read_bytes()))


def host_cookie(name):
    return http.cookiejar.Cookie(
        0,
        name,
        "synthetic-value",
        None,
        False,
        "marathon-photo-dev-web.amplify.app",
        False,
        False,
        "/",
        True,
        True,
        None,
        True,
        None,
        None,
        {"HttpOnly": None, "SameSite": "Strict"},
        False,
    )


class OtpTests(unittest.TestCase):
    def test_one_challenge_flow_and_budget_before_request(self):
        requests = []
        budget = []
        codes = []
        revoked = False

        def respond(jar, path, *, event=None, action=None, fields=None):
            nonlocal revoked
            requests.append(action)
            if action == otp.REQUEST:
                self.assertEqual(budget, [True])
                self.assertTrue(fields["email"].endswith(".invalid"))
                jar.set_cookie(host_cookie(otp.CHALLENGE))
                return 200, "/sign-in?step=code"
            if action == otp.VERIFY:
                codes.append(fields["code"])
                if fields["code"] == "123456" and len(codes) == 2:
                    jar.set_cookie(host_cookie(otp.SESSION))
                    return 200, "/events/" + event + "/me"
                return 200, "/sign-in?error=refused"
            if action == otp.LOGOUT:
                revoked = True
                return 200, "/sign-in"
            if revoked or path != "/events/test-event/me":
                return 307, "/sign-in"
            return 200, ""

        with patch.object(otp, "response", side_effect=respond):
            evidence = otp.smoke(
                "test-event",
                "TEST",
                "recipient@example.invalid",
                before_request=lambda: budget.append(True),
                code_input=lambda prompt: "123456",
            )
        self.assertTrue(all(evidence.values()))
        self.assertEqual(requests.count(otp.REQUEST), 1)
        self.assertNotEqual(codes[0], codes[1])
        self.assertEqual(codes[1], codes[2])

    def test_cookie_domain_or_missing_security_is_rejected(self):
        for change in ["domain_specified", "secure"]:
            jar = http.cookiejar.CookieJar()
            value = host_cookie(otp.SESSION)
            setattr(value, change, change == "domain_specified")
            jar.set_cookie(value)
            with self.assertRaisesRegex(ValueError, "host_cookie_security"):
                otp.cookie(jar, otp.SESSION)

    def test_multipart_protocol_fields_match_both_actions(self):
        body = forwarding.multipart("event", "fixture@example.invalid", "boundary")
        self.assertIn(b'name="_1_bibNumber"', body)
        self.assertIn(b'name="_1_email"', body)
        self.assertIn(b'["event","$K1"]', body)
        self.assertIn(b'["event"]', otp.multipart("event", None, "boundary"))
        self.assertNotIn(b"$K1", otp.multipart("event", None, "boundary"))


if __name__ == "__main__":
    unittest.main()
