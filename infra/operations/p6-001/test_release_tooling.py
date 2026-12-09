"""Offline checks of the combined-release templates, manifest and launcher. No AWS calls."""

import base64
import hashlib
import io
import json
import os
import re
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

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
        for bad in [
            "*@example.invalid",
            "a?@example.invalid",
            "a@b",
            "${aws:username}@example.invalid",
            "a@example.invalid,b@example.invalid",
        ]:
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


class FakeCloudFormation:
    def __init__(self, changes, template, parameters, status="CREATE_COMPLETE"):
        self.changes, self.template, self.parameters, self.status = (
            changes,
            template,
            parameters,
            status,
        )
        self.executed = False
        self.values = {}
        self.stack_values = {}

    def describe_change_set(self, StackName, ChangeSetName, NextToken=None):
        items = [
            {"ResourceChange": {"LogicalResourceId": k, "Action": a, "Replacement": r}}
            for k, (a, r) in self.changes.items()
        ]
        half = len(items) // 2
        page = {
            "Status": self.status,
            "ExecutionStatus": "AVAILABLE",
            "Parameters": [
                {"ParameterKey": k, "ParameterValue": self.values.get(k, "prev")}
                for k in self.parameters
            ],
        }
        if NextToken is None and half:
            return {**page, "Changes": items[:half], "NextToken": "t"}
        return {**page, "Changes": items[half:] if NextToken else items}

    def get_template(self, StackName, ChangeSetName):
        return {"TemplateBody": self.template}

    def execute_change_set(self, **kwargs):
        self.executed = True

    def describe_stacks(self, StackName):
        params = [{"ParameterKey": k, "ParameterValue": "prev"} for k in self.parameters]
        params = [
            {
                "ParameterKey": p["ParameterKey"],
                "ParameterValue": self.stack_values.get(p["ParameterKey"], "prev"),
            }
            for p in params
        ]
        return {"Stacks": [{"StackStatus": "UPDATE_COMPLETE", "Parameters": params}]}


class FakeSession:
    def __init__(self, **clients):
        self.clients = clients

    def client(self, name, config=None):
        return self.clients[name]


def fresh(seconds=900):
    when = datetime.now(UTC) + timedelta(seconds=seconds)
    return mock.patch.dict(os.environ, {"AWS_CREDENTIAL_EXPIRATION": when.isoformat()})


class DeployLogicTests(unittest.TestCase):
    def test_classify_flags_unexpected_and_missing(self):
        ok = {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "False")}
        self.assertEqual(
            deploy.classify(ok, "HostedRuntime:dormant"), {"unexpected": [], "missing": []}
        )
        self.assertEqual(
            deploy.classify({"ApiService": ("Modify", "False")}, "HostedRuntime:dormant")[
                "missing"
            ],
            ["ApiTask"],
        )
        for bad in [
            {"ApiTask": ("Modify", "False")},
            {"ApiTask": ("Modify", "True"), "ApiService": ("Modify", "Conditional")},
            {"ApiTask": ("Modify", "True"), "Other": ("Add", "False")},
            {"ApiTask": ("Remove", "True")},
        ]:
            self.assertTrue(deploy.classify(bad, "HostedRuntime:dormant")["unexpected"], bad)
        partial = {"Worker11F36D0F": ("Modify", "False")}
        self.assertEqual(len(deploy.classify(partial, "Processing")["missing"]), 4)

    def test_safe_main_shows_operation_failure_detail_only(self):
        import contextlib
        import io

        from phase4_contract import OperationFailure
        from phase4_diagnostics import DiagnosticFailure

        def run(error):
            out = io.StringIO()
            with (
                mock.patch.object(deploy, "main", side_effect=error),
                contextlib.redirect_stdout(out),
                self.assertRaises(SystemExit),
            ):
                deploy.safe_main()
            return json.loads(out.getvalue())

        self.assertEqual(
            run(OperationFailure("amplify.get-app", "ProcessTimeout")),
            {
                "completed": False,
                "label": "operation_failed",
                "operation": "amplify.get-app",
                "errorCode": "ProcessTimeout",
            },
        )
        odd = run(OperationFailure("amplify publish secret=x", "Bad Code!"))
        self.assertEqual(odd, {"completed": False, "label": "operation_failed"})
        wrapped = run(DiagnosticFailure("amplify.get-app", RuntimeError("raw text secret")))
        self.assertEqual(wrapped["operation"], "amplify.get-app")
        self.assertNotIn("secret", json.dumps(wrapped))

    def test_dynamic_reference_set_aside_only_in_exact_shape(self):
        perm = "UploadCleanupScheduleAllowEventRuleMarathonPhotoDevUploadCleanupDA273ECA6D61366F"

        def ref(cause, evaluation="Dynamic", source="ResourceAttribute"):
            return {
                "Target": {"Attribute": "Properties", "RequiresRecreation": "Always"},
                "Evaluation": evaluation,
                "ChangeSource": source,
                "CausingEntity": cause,
            }

        live_details = [ref("UploadCleanup938E33F2.Arn"), ref("UploadCleanupSchedule66CEE25C.Arn")]
        base = {k: ("Modify", "False") for k in deploy.templates.DELTAS["Processing"]}
        changes = {**base, perm: ("Modify", "Conditional")}
        self.assertEqual(deploy.classify(changes, "Processing")["unexpected"], [perm])
        kept, aside = deploy.set_aside_dynamic_references(
            changes, {perm: live_details}, "Processing"
        )
        self.assertEqual(aside, [perm])
        self.assertEqual(deploy.classify(kept, "Processing"), {"unexpected": [], "missing": []})

        rejected = [
            ("no details", changes, {perm: []}, "Processing"),
            (
                "direct change",
                changes,
                {perm: [ref("UploadCleanup938E33F2.Arn", "Static", "DirectModification")]},
                "Processing",
            ),
            (
                "static evaluation",
                changes,
                {perm: [ref("UploadCleanup938E33F2.Arn", "Static")]},
                "Processing",
            ),
            ("unknown cause", changes, {perm: [ref("Worker11F36D0F.Arn")]}, "Processing"),
            (
                "cause replaced",
                {**changes, "UploadCleanup938E33F2": ("Modify", "True")},
                {perm: live_details},
                "Processing",
            ),
            (
                "cause conditional",
                {**changes, "UploadCleanupSchedule66CEE25C": ("Modify", "Conditional")},
                {perm: live_details},
                "Processing",
            ),
            (
                "cause absent",
                {k: v for k, v in changes.items() if k != "UploadCleanup938E33F2"},
                {perm: live_details},
                "Processing",
            ),
            (
                "replacement true",
                {**changes, perm: ("Modify", "True")},
                {perm: live_details},
                "Processing",
            ),
            (
                "removed",
                {**changes, perm: ("Remove", "Conditional")},
                {perm: live_details},
                "Processing",
            ),
            ("other step", changes, {perm: live_details}, "HostedRuntime:dormant"),
        ]
        for label, case, details, step in rejected:
            kept, aside = deploy.set_aside_dynamic_references(case, details, step)
            self.assertEqual(aside, [], label)
            self.assertIn(perm, kept, label)

    def fake_for(self, step, **overrides):
        name, _ = deploy.STEPS[step]
        release = json.loads(templates.output_path(name).read_bytes())
        changes = {
            k: ("Modify", "True" if v else "False") for k, v in deploy.STEPS[step][1].items()
        }
        values = {
            "changes": changes,
            "template": release,
            "parameters": list(release["Parameters"]),
        }
        values.update(overrides)
        return FakeCloudFormation(**values)

    RECORD = {
        "sandboxRecipientAddress": "",
        "imageDigest": "sha256:" + "1" * 64,
        "faceMatchThreshold": "99",
        "workerPackageKey": "4" * 64 + ".zip",
    }

    def dormant_values(self, cf):
        cf.values = dict(deploy.step_parameters("HostedRuntime:dormant", self.RECORD))
        # After execution the stack reads back the dormant activation value.
        cf.stack_values = {"Phase4ActivateApi": "false"}
        return cf

    def run_execute(self, cf, step="HostedRuntime:dormant", name=None):
        name = name or "p6-release-" + step.lower().replace(":", "-") + "-0123abcd"
        with (
            fresh(),
            mock.patch.object(
                deploy,
                "live_template",
                return_value=deploy.manifest()["stacks"][deploy.STEPS[step][0]]["releaseSha256"],
            ),
        ):
            return deploy.execute(FakeSession(cloudformation=cf), None, step, name, self.RECORD)

    def test_execute_runs_only_the_exact_release_change_set(self):
        cf = self.dormant_values(self.fake_for("HostedRuntime:dormant"))
        self.assertEqual(self.run_execute(cf)["status"], "UPDATE_COMPLETE")
        self.assertTrue(cf.executed)

    def test_execute_refuses_wrong_parameter_values(self):
        for key, value in [
            ("Phase4ActivateApi", "true"),
            ("PaymentTestMode", "false"),
            ("Phase4ApiImageDigest", "sha256:" + "9" * 64),
        ]:
            cf = self.dormant_values(self.fake_for("HostedRuntime:dormant"))
            cf.values[key] = value
            with self.assertRaisesRegex(ValueError, "change_set_parameter_value"):
                self.run_execute(cf)
            self.assertFalse(cf.executed)

    def test_execute_refuses_anything_else(self):
        step = "HostedRuntime:dormant"
        cases = [
            (
                self.fake_for(step, changes={"ApiTask": ("Modify", "True"), "X": ("Add", "False")}),
                "change_set_not_as_expected",
            ),
            (self.fake_for(step, template={"Resources": {}}), "change_set_template"),
            (self.fake_for(step, parameters=["FaceProvider"]), "change_set_parameters"),
            (self.fake_for(step, status="FAILED"), "change_set_not_executable"),
        ]
        for cf, label in cases:
            self.dormant_values(cf)
            with self.assertRaisesRegex(ValueError, label):
                self.run_execute(cf)
            self.assertFalse(cf.executed)
        with self.assertRaisesRegex(ValueError, "change_set_name_binding"):
            self.run_execute(self.fake_for(step), name="p6-release-processing-0123abcd")
        with mock.patch.dict(
            os.environ,
            {"AWS_CREDENTIAL_EXPIRATION": (datetime.now(UTC) + timedelta(seconds=100)).isoformat()},
        ):
            with self.assertRaisesRegex(ValueError, "refresh_credentials"):
                deploy.execute(
                    FakeSession(cloudformation=self.fake_for(step)),
                    None,
                    step,
                    "p6-release-hostedruntime-dormant-0123abcd",
                    self.RECORD,
                )

    def test_credentials_must_be_exported_with_expiry(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "export_credentials"):
                deploy.credential_seconds()
        with fresh(900):
            self.assertGreater(deploy.credential_seconds(), 800)

    def test_task_result_parsing(self):
        class Logs:
            class exceptions:  # noqa: N801
                class ResourceNotFoundException(Exception):
                    pass

            def __init__(self, messages):
                self.messages = messages

            def get_log_events(self, **kwargs):
                return {"events": [{"message": m} for m in self.messages]}

        good = json.dumps({"releasePrivateCompleted": True, "setup_committed": True})
        arn = "arn:aws:ecs:us-east-1:089296488629:task/marathon-photo-dev/" + "a" * 32
        self.assertTrue(deploy.task_result(Logs(["noise", good]), arn)["setup_committed"])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            deploy.task_result(Logs([good, good]), arn)

    def test_migration_result_stops_only_after_the_run_deadline(self):
        class Ecs:
            def __init__(self, age):
                self.age, self.stopped = age, False

            def describe_tasks(self, cluster, tasks):
                created = datetime.now(UTC) - timedelta(seconds=self.age)
                return {
                    "tasks": [
                        {
                            "lastStatus": "RUNNING",
                            "startedBy": "P6Releaseabc",
                            "createdAt": created,
                            "containers": [{}],
                        }
                    ]
                }

            def stop_task(self, **kwargs):
                self.stopped = True

        old = Ecs(2000)
        with fresh(), self.assertRaisesRegex(ValueError, "deadline_stopped"):
            deploy.migration_result(FakeSession(ecs=old), None, "a" * 32)
        self.assertTrue(old.stopped)
        young = Ecs(30)
        with fresh(30), self.assertRaisesRegex(ValueError, "still_running"):
            deploy.migration_result(FakeSession(ecs=young), None, "a" * 32)
        self.assertFalse(young.stopped)

    def test_operator_sources_are_pinned(self):
        self.assertEqual(
            deploy.operator_source_hashes(),
            deploy.manifest()["privateTasks"]["operatorSourcesSha256"],
        )
        with mock.patch.object(deploy, "operator_source_hashes", return_value={}):
            with self.assertRaisesRegex(ValueError, "operator_source_binding"):
                deploy.command("0" * 64)

    def test_existing_worker_package_must_match_checksum(self):
        from botocore.exceptions import ClientError

        with tempfile.TemporaryDirectory() as directory:
            import zipfile

            path = Path(directory) / "worker.zip"
            with zipfile.ZipFile(path, "w") as handle:
                for n in [
                    "index.py",
                    "marathon_api/worker/face_indexing.py",
                    "marathon_api/worker/face_retention.py",
                ]:
                    handle.writestr(n, "")
            body = path.read_bytes()
            key = hashlib.sha256(body).hexdigest() + ".zip"
            right = base64.b64encode(hashlib.sha256(body).digest()).decode()

            class S3:
                def __init__(self, checksum):
                    self.checksum, self.put = checksum, False

                def head_object(self, **kwargs):
                    if self.checksum is None:
                        raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
                    return {"ContentLength": len(body), "ChecksumSHA256": self.checksum}

                def put_object(self, **kwargs):
                    self.put = True

            record = {"workerPackageKey": key}
            same = S3(right)
            self.assertTrue(
                deploy.publish_worker(FakeSession(s3=same), None, Path(directory), record)[
                    "existingIdenticalPackageReused"
                ]
            )
            with self.assertRaisesRegex(ValueError, "existing_worker_package_differs"):
                deploy.publish_worker(FakeSession(s3=S3("x")), None, Path(directory), record)
            new = S3(None)
            deploy.publish_worker(FakeSession(s3=new), None, Path(directory), record)
            self.assertTrue(new.put)

    def test_safe_main_prints_only_fixed_labels(self):
        for error, expected in [
            (ValueError("stack_template_drift"), "stack_template_drift"),
            (ValueError("Expecting value: line 1 column 1 (char 0)"), "ValueError"),
            (KeyError("secret"), "KeyError"),
        ]:
            out = io.StringIO()
            with mock.patch.object(deploy, "main", side_effect=error), redirect_stdout(out):
                with self.assertRaises(SystemExit):
                    deploy.safe_main()
            self.assertEqual(json.loads(out.getvalue())["label"], expected)


if __name__ == "__main__":
    unittest.main()
