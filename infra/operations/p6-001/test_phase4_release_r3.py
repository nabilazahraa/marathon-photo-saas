"""Focused R3 safety, all-stage diagnostics and transport/recovery regressions."""

import copy
import hmac
import io
import json
import tarfile
import tempfile
import types
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_credentials as credentials
import phase4_deploy as deploy
import phase4_diagnostics as diag
import phase4_launch as launch
import phase4_migration as migration
import phase4_private_task as private
import phase4_publish as publish
import phase4_reconcile_r3 as r3
import test_phase4_prerequisites_r2 as previous_tests
from botocore.config import Config
from botocore.exceptions import ClientError, ReadTimeoutError


class DiagnosticsTests(unittest.TestCase):
    def tearDown(self):
        diag.set_stage("offline")

    def test_every_stage_reports_and_persists_only_safe_metadata(self):
        for stage in diag.STAGES:
            diag.set_stage(stage)
            sink = Mock()
            diag.bind_failure_sink(sink)
            output = io.StringIO()
            with patch("sys.stdout", output), self.assertRaises(SystemExit):
                c.safe_main(lambda: (_ for _ in ()).throw(RuntimeError("private-synthetic-secret")))
            value = json.loads(output.getvalue())
            self.assertEqual(value["operation"], "stage." + stage)
            self.assertEqual(value["errorCode"], "UnrecognizedLocalError")
            self.assertNotIn("private-synthetic", output.getvalue())
            sink.assert_called_once()

    def test_every_reviewed_sdk_operation_is_wrapped_without_retries(self):
        for service, methods in diag.METHODS.items():
            for method in methods:
                client = Mock()
                getattr(client, method).side_effect = ClientError(
                    {"Error": {"Code": "AccessDenied", "Message": "private-synthetic"}}, method
                )
                with self.assertRaises(diag.DiagnosticFailure) as caught:
                    getattr(diag.DiagnosticClient(client, service), method)()
                self.assertEqual(
                    caught.exception.report(),
                    {"operation": service + "." + method, "errorCode": "AccessDenied"},
                )
                self.assertEqual(getattr(client, method).call_count, 1)

    def test_unknown_cli_codes_messages_and_http_bodies_are_not_reported(self):
        for raw, expected in [
            (
                b"An error occurred (AccessDeniedException): private-synthetic",
                "AccessDeniedException",
            ),
            (b"An error occurred (private-synthetic): private-synthetic", "CliExitError"),
        ]:
            with self.assertRaises(c.OperationFailure) as caught:
                diag.check_cli(types.SimpleNamespace(returncode=1, stderr=raw), "amplify.publish")
            self.assertEqual(caught.exception.code, expected)
            self.assertNotIn("private-synthetic", str(caught.exception.report()))

    def test_untrusted_valueerror_does_not_leak_and_known_guard_is_actionable(self):
        self.assertNotIn(
            "private_synthetic_secret",
            str(
                diag.DiagnosticFailure(
                    "artifact.publish", ValueError("private_synthetic_secret")
                ).report()
            ),
        )
        self.assertEqual(
            diag.DiagnosticFailure("artifact.publish", ValueError("api_artifact_binding")).report()[
                "guard"
            ],
            "api_artifact_binding",
        )

    def test_nested_operation_preserves_sanitized_cli_failure(self):
        @diag.diagnosed("artifact.publish")
        def publish_cli():
            with diag.operation("amplify.publish"):
                diag.check_cli(
                    types.SimpleNamespace(
                        returncode=1,
                        stderr=b"An error occurred (AccessDeniedException): private-synthetic",
                    ),
                    "amplify.publish",
                )

        with self.assertRaises(c.OperationFailure) as caught:
            publish_cli()
        self.assertEqual(
            caught.exception.report(),
            {"operation": "amplify.publish", "errorCode": "AccessDeniedException"},
        )

    def test_direct_operator_refresh_rejects_another_same_account_role(self):
        operator = {
            "Account": c.ACCOUNT,
            "Arn": (
                f"arn:aws:sts::{c.ACCOUNT}:assumed-role/MarathonPhotoDevDeploymentOperator/session"
            ),
        }
        other = {**operator, "Arn": f"arn:aws:sts::{c.ACCOUNT}:assumed-role/OtherRole/session"}
        value = {
            "AccessKeyId": "synthetic",
            "SecretAccessKey": "synthetic",
            "SessionToken": "synthetic",
            "Expiration": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
        checked = Mock()
        checked.client.return_value.get_caller_identity.side_effect = [operator, operator, other]
        callbacks = []

        def capture(refresh, initial, mandatory=None):
            callbacks.append(refresh)
            return Mock()

        with (
            patch("boto3.Session", return_value=checked),
            patch.object(
                credentials.subprocess,
                "run",
                return_value=types.SimpleNamespace(returncode=0, stdout=json.dumps(value)),
            ),
            patch.object(credentials, "refreshing", side_effect=capture),
            patch.dict(credentials.os.environ, {}, clear=True),
        ):
            credentials.operator_session("synthetic")
            self.assertEqual(len(callbacks), 2)
            with self.assertRaisesRegex(ValueError, "^operator_identity_binding$"):
                callbacks[-1]()

    def test_upload_has_bounded_dedicated_timeout_no_retry_and_credentials_passthrough(self):
        real = Mock()
        session = diag.DiagnosticSession(real)
        session.client("ecr", config=Config(read_timeout=30))
        config = real.client.call_args.kwargs["config"]
        self.assertEqual(config.read_timeout, 300)
        self.assertEqual(config.retries["total_max_attempts"], 1)
        self.assertIs(session.get_credentials(), real.get_credentials.return_value)

    def test_refresh_metadata_rejects_missing_naive_or_near_expiry(self):
        base = {
            "AccessKeyId": "synthetic",
            "SecretAccessKey": "synthetic",
            "SessionToken": "synthetic",
        }
        good = {**base, "Expiration": datetime.now(UTC) + timedelta(hours=1)}
        self.assertEqual(credentials.metadata(good)["access_key"], "synthetic")
        for bad in [datetime.now(), datetime.now(UTC) + timedelta(seconds=30)]:
            with self.assertRaises(ValueError):
                credentials.metadata({**base, "Expiration": bad})

    def test_refreshable_credentials_refresh_without_expanding_role(self):
        now = datetime.now(UTC)
        initial = {
            "access_key": "synthetic-initial",
            "secret_key": "synthetic",
            "token": "synthetic",
            "expiry_time": (now + timedelta(minutes=5)).isoformat(),
        }
        replacement = {
            **initial,
            "access_key": "synthetic-refreshed",
            "expiry_time": (now + timedelta(hours=1)).isoformat(),
        }
        refresh = Mock(return_value=replacement)
        result = credentials.refreshing(refresh, initial).get_credentials().get_frozen_credentials()
        self.assertEqual(result.access_key, "synthetic-refreshed")
        refresh.assert_called_once_with()

    def test_truncated_iam_listing_and_wrong_rollback_routing_are_rejected(self):
        for result in [{"PolicyNames": []}, {"PolicyNames": [], "IsTruncated": True}]:
            with self.assertRaises(ValueError):
                deploy.complete_iam(result, "PolicyNames")
        with (
            patch.object(deploy, "gen3", return_value={"Aliases": [], "NextToken": "more"}),
            self.assertRaises(ValueError),
        ):
            deploy.wait_routing(None, "abcdefghij")

    def test_private_failure_is_sanitized_and_preserves_cleanup_evidence(self):
        error = RuntimeError("private-synthetic-dsn")
        error.evidence = {"cleanup_completed": False, "private": "private-synthetic"}
        output = io.StringIO()
        with (
            patch.object(private, "run", side_effect=error),
            patch.object(private.signal, "signal"),
            patch("sys.stdout", output),
            self.assertRaises(SystemExit),
        ):
            private.main("a" * 64)
        result = json.loads(output.getvalue())
        self.assertFalse(result["cleanup_completed"])
        self.assertEqual(set(result["diagnostic"]), {"operation", "errorCode"})
        self.assertNotIn("private-synthetic", output.getvalue())

    def test_sqlstate_capture_is_finite_passive_and_preserves_first_failure(self):
        with patch.object(migration, "LAST_SQLSTATE", None):
            self.assertIsNone(
                migration.capture_sql_error(
                    types.SimpleNamespace(
                        original_exception=types.SimpleNamespace(sqlstate="42501")
                    )
                )
            )
            migration.capture_sql_error(
                types.SimpleNamespace(
                    original_exception=types.SimpleNamespace(sqlstate="private-synthetic")
                )
            )
            self.assertEqual(migration.LAST_SQLSTATE, "42501")
        with patch.object(migration, "LAST_SQLSTATE", None):
            migration.capture_sql_error(
                types.SimpleNamespace(
                    original_exception=types.SimpleNamespace(sqlstate="private-synthetic")
                )
            )
            self.assertEqual(migration.LAST_SQLSTATE, "DatabaseError")


class PublicationTests(unittest.TestCase):
    def fixture(self):
        temp = tempfile.TemporaryDirectory(dir=c.ROOT / "infra/.tools")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        config = b"{}"
        layer = b"x" * (5 * 1024**2 + 1237)
        descriptors = [
            {"digest": "sha256:" + c.sha(blob), "size": len(blob)} for blob in [config, layer]
        ]
        manifest = c.canonical(
            {
                "config": descriptors[0],
                "layers": descriptors[1:],
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
            }
        )
        digest = "sha256:" + c.sha(manifest)
        with tarfile.open(root / "api.oci.tar", "w") as tar:
            for name, body in [
                ("index.json", c.canonical({"manifests": [{"digest": digest}]})),
                ("blobs/sha256/" + digest[7:], manifest),
                *(
                    ("blobs/sha256/" + d["digest"][7:], b)
                    for d, b in zip(descriptors, [config, layer], strict=True)
                ),
            ]:
                entry = tarfile.TarInfo(name)
                entry.size = len(body)
                tar.addfile(entry, io.BytesIO(body))
        client = Mock()
        client.describe_repositories.return_value = {
            "repositories": [
                {
                    "repositoryArn": f"arn:aws:ecr:{c.REGION}:{c.ACCOUNT}:repository/"
                    + c.REPOSITORY,
                    "imageTagMutability": "IMMUTABLE",
                }
            ]
        }
        client.batch_get_image.side_effect = [
            {"images": [], "failures": []},
            {"images": [{"imageManifest": manifest.decode()}]},
        ]
        client.batch_check_layer_availability.return_value = {
            "layers": [
                {
                    "layerDigest": descriptors[0]["digest"],
                    "layerAvailability": "AVAILABLE",
                    "layerSize": 2,
                },
                {"layerDigest": descriptors[1]["digest"], "layerAvailability": "UNAVAILABLE"},
            ],
            "failures": [],
        }
        client.initiate_layer_upload.return_value = {
            "partSize": 5 * 1024**2,
            "uploadId": "synthetic",
        }
        client.upload_layer_part.side_effect = lambda **p: {
            "uploadId": p["uploadId"],
            "lastByteReceived": p["partLastByte"],
        }
        client.complete_layer_upload.side_effect = lambda **p: {"layerDigest": p["layerDigests"][0]}
        client.put_image.return_value = {"image": {"imageId": {"imageDigest": digest}}}
        return root, client, digest

    def test_multipart_ranges_tail_and_complete_verified_config_reuse(self):
        root, client, digest = self.fixture()
        with (
            patch.object(publish, "seal_api", return_value={}),
            patch.object(publish, "IMAGE", digest),
        ):
            publish.publish_api(diag.DiagnosticClient(client, "ecr"), root, {})
        self.assertEqual(client.initiate_layer_upload.call_count, 1)
        self.assertEqual(
            [x.kwargs["partFirstByte"] for x in client.upload_layer_part.call_args_list],
            [0, 5 * 1024**2],
        )
        self.assertEqual(
            len(client.upload_layer_part.call_args_list[-1].kwargs["layerPartBlob"]), 1237
        )
        self.assertEqual(client.put_image.call_count, 1)

    def test_lost_ack_or_wrong_ack_stops_without_resubmission_completion_or_tag_write(self):
        for failure in [
            ReadTimeoutError(endpoint_url="https://private.invalid"),
            {"uploadId": "synthetic", "lastByteReceived": 0},
        ]:
            root, client, digest = self.fixture()
            if isinstance(failure, Exception):
                client.upload_layer_part.side_effect = failure
            else:
                client.upload_layer_part.side_effect = None
                client.upload_layer_part.return_value = failure
            with (
                patch.object(publish, "seal_api", return_value={}),
                patch.object(publish, "IMAGE", digest),
                self.assertRaises((ValueError, c.OperationFailure)),
            ):
                publish.publish_api(diag.DiagnosticClient(client, "ecr"), root, {})
            self.assertEqual(client.upload_layer_part.call_count, 1)
            client.complete_layer_upload.assert_not_called()
            client.put_image.assert_not_called()

    def test_real_entropy_private_commands_remain_within_ecs_limit(self):
        import secrets

        import test_phase4_launchers as previous

        request = previous.LauncherTests()
        for mode in ["migrate", "forwarding"]:
            digest = secrets.token_hex(32)
            payload = request.request(mode)
            payload["manifest"] = digest
            result = launch.overrides(mode, digest, c.seal(payload, "synthetic-focused-password"))
            self.assertLessEqual(len(c.canonical(result)), 8192)

    def test_only_complete_known_matching_digest_size_can_be_reused(self):
        descriptors = [{"digest": "sha256:" + "a" * 64, "size": 7}]
        valid = {
            "layers": [
                {
                    "layerDigest": descriptors[0]["digest"],
                    "layerAvailability": "AVAILABLE",
                    "layerSize": 7,
                }
            ],
            "failures": [],
        }
        self.assertEqual(publish.verified_available(valid, descriptors), {descriptors[0]["digest"]})
        cases = [{"layers": [], "failures": []}, {"layers": valid["layers"] * 2, "failures": []}]
        for key, bad in [
            ("layerDigest", "sha256:" + "b" * 64),
            ("layerSize", 8),
            ("layerAvailability", "UNKNOWN"),
        ]:
            value = copy.deepcopy(valid)
            value["layers"][0][key] = bad
            cases.append(value)
        for value in cases:
            with self.assertRaises(ValueError):
                publish.verified_available(value, descriptors)
        self.assertEqual(
            publish.verified_available(
                {
                    "layers": [
                        {
                            "layerDigest": descriptors[0]["digest"],
                            "layerAvailability": "UNAVAILABLE",
                        }
                    ],
                    "failures": [],
                },
                descriptors,
            ),
            set(),
        )


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = previous_tests.RecoveryTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.base.record = {"reference": r3.OLD_APPROVAL["reference"], "approvedHead": r3.OLD_HEAD}
        state = self.base.recover()
        state["completed"] = ["prerequisites"]
        state["attempting"] = "publish-api"
        self.raw = self.base.sign(state, "e" * 64)
        self.base.target.write_bytes(self.raw)
        patch.object(r3, "ROOT", self.base.root).start()
        patch.object(r3, "OLD_HASH", "e" * 64).start()
        patch.object(r3, "OLD_JOURNAL", c.sha(self.raw)).start()
        self.record = {"reference": "P6-001-PHASE4-20261208-R3", "approvedHead": "f" * 40}
        self.target = self.base.target.with_name(r3.NEW_STATE)
        self.digest = "a" * 64

    def recover(self, check=lambda: None):
        return r3.reconcile(
            self.base.target,
            self.base.original,
            self.base.source,
            self.target,
            self.base.password,
            self.digest,
            self.record,
            check,
        )

    def test_initial_preserves_three_journals_prerequisites_and_approval_history(self):
        sources = [self.base.target, self.base.original, self.base.source]
        before = [p.read_bytes() for p in sources]
        state = self.recover()
        self.assertEqual([p.read_bytes() for p in sources], before)
        self.assertEqual(state["completed"], ["prerequisites"])
        self.assertNotIn("attempting", state)
        self.assertEqual(state["publicationAttempts"], 1)
        self.assertEqual(
            state["reconciliationR3"]["previousJournal"]["state"], json.loads(self.raw)["state"]
        )
        r3.require_reconciled({"amendmentR3": r3.AMENDMENT}, self.target, state, self.record)
        with self.assertRaises(ValueError):
            self.recover()

    def test_changed_journals_old_approval_failed_checks_and_races_are_denied(self):
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        self.assertFalse(self.target.exists())
        with self.assertRaises(ValueError):
            self.recover(lambda: self.base.original.write_bytes(b"changed"))
        self.assertFalse(self.target.exists())
        self.base.original.write_bytes(self.base.first)
        self.record["reference"] = r3.OLD_APPROVAL["reference"]
        with self.assertRaises(ValueError):
            self.recover()

    def prepare_plan(self, action="retry-publish"):
        state = self.recover()
        state["attempting"] = "publish-api"
        state["publicationAttempts"] = 2
        r3.write_exclusive(
            self.target.with_name("temp.json"), state, self.base.password, self.digest
        )
        self.target.write_bytes(self.target.with_name("temp.json").read_bytes())
        plan = {
            "manifestSha256": self.digest,
            "sourceJournalSha256": c.sha(self.target.read_bytes()),
            "stage": "publish-api",
            "action": action,
        }
        grant = {
            **self.record,
            "manifestSha256": self.digest,
            "approvedBy": "Shaheer Tariq",
            "gate": "production_aws",
            "reference": "P6-001-RECOVERY-20261208-01",
            "recoveryPlanSha256": c.sha(c.canonical(plan)),
        }
        return state, plan, grant

    def test_future_explicit_plan_preserves_budgets_and_source_and_rejects_replay(self):
        state, plan, grant = self.prepare_plan()
        raw = self.target.read_bytes()
        check = Mock()
        output = r3.recover_same_package(
            self.target,
            plan,
            grant,
            self.base.password,
            self.digest,
            self.record,
            {"amendmentR3": r3.AMENDMENT},
            check,
        )
        self.assertEqual(self.target.read_bytes(), raw)
        check.assert_called_once_with("retry-publish")
        result = json.loads(output.read_bytes())["state"]
        self.assertEqual(result["publicationAttempts"], 2)
        self.assertEqual(result["completed"], ["prerequisites"])
        self.assertNotIn("attempting", result)
        with self.assertRaises(ValueError):
            r3.recover_same_package(
                self.target,
                plan,
                grant,
                self.base.password,
                self.digest,
                self.record,
                {"amendmentR3": r3.AMENDMENT},
                check,
            )

    def test_future_plan_cannot_skip_stages_reset_budgets_or_use_wrong_approval(self):
        state, plan, grant = self.prepare_plan()
        for change in [
            {"stage": "migrate"},
            {"action": "adopt-completed"},
            {"sourceJournalSha256": "b" * 64},
        ]:
            with self.assertRaises(ValueError):
                r3.recover_same_package(
                    self.target,
                    {**plan, **change},
                    grant,
                    self.base.password,
                    self.digest,
                    self.record,
                    {"amendmentR3": r3.AMENDMENT},
                    Mock(),
                )
        with self.assertRaises(ValueError):
            r3.recover_same_package(
                self.target,
                plan,
                {**grant, "recoveryPlanSha256": "b" * 64},
                self.base.password,
                self.digest,
                self.record,
                {"amendmentR3": r3.AMENDMENT},
                Mock(),
            )

    def test_rollback_recovery_preserves_consumed_task_and_otp_budgets(self):
        state, plan, grant = self.prepare_plan("rollback-only")
        state.update(privateRuns=4, otpChallengeRequested=True, attempting="activate")
        self.target.write_bytes(
            c.canonical(
                {
                    "state": state,
                    "mac": hmac.digest(
                        r3.r1.journal_key(self.base.password, self.digest),
                        c.canonical(state),
                        "sha256",
                    ).hex(),
                }
            )
            + b"\n"
        )
        plan.update(stage="activate", sourceJournalSha256=c.sha(self.target.read_bytes()))
        grant["recoveryPlanSha256"] = c.sha(c.canonical(plan))
        output = r3.recover_same_package(
            self.target,
            plan,
            grant,
            self.base.password,
            self.digest,
            self.record,
            {"amendmentR3": r3.AMENDMENT},
            Mock(),
        )
        restored = json.loads(output.read_bytes())["state"]
        self.assertEqual(restored["privateRuns"], 4)
        self.assertTrue(restored["otpChallengeRequested"])
        self.assertEqual(restored["publicationAttempts"], 2)
        self.assertEqual(restored["recoveryRestriction"], "rollback-only")


if __name__ == "__main__":
    unittest.main()
