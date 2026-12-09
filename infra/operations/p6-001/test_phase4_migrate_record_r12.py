"""Focused R12 tests: recorded R11 migration, credential refresh floor, base-session reuse."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_credentials as cred
import phase4_deploy as d
import phase4_reconcile_r12 as r12

SENDER = "sender@example.invalid"
NABILA = r12.r11.r10.NABILA


def creds(seconds, key="synthetic-key"):
    expires = datetime.now(UTC) + timedelta(seconds=seconds)
    return {
        "access_key": key,
        "secret_key": "synthetic-secret",
        "token": "synthetic-token",
        "expiry_time": expires.isoformat(),
    }


def raw_creds(seconds, key="synthetic-key"):
    expires = datetime.now(UTC) + timedelta(seconds=seconds)
    return {
        "AccessKeyId": key,
        "SecretAccessKey": "synthetic-secret",
        "SessionToken": "synthetic-token",
        "Expiration": expires.isoformat(),
    }


class PolicyTests(unittest.TestCase):
    def test_manifest_changes_only_files_amendment_and_exact_patches(self):
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        r12.verify_revision(manifest)
        r12.r11.r10.r9.r7.verify_revision(manifest)
        old = r12.previous_manifest()
        self.assertEqual(
            {k for k in manifest if manifest[k] != old.get(k)}, {"filesSha256", "amendmentR12"}
        )
        self.assertEqual(
            {
                k
                for k in manifest["filesSha256"]
                if manifest["filesSha256"][k] != old["filesSha256"].get(k)
            },
            {r12.PREFIX + n for n in r12.ADDED | r12.CHANGED},
        )
        self.assertEqual((c.DIRECTORY / "phase4_reconcile_r7.py").read_bytes(), r12.r7_dispatch())
        self.assertEqual(
            (c.DIRECTORY / "phase4_credentials.py").read_bytes(), r12.credentials_patch()
        )
        self.assertEqual((c.DIRECTORY / "phase4_deploy.py").read_bytes(), r12.deploy_patch())
        self.assertEqual((c.DIRECTORY / "phase4_contract.py").read_bytes(), r12.contract_patch())
        for patched in ["r7_dispatch", "credentials_patch", "deploy_patch", "contract_patch"]:
            with (
                patch.object(r12, patched, return_value=b"synthetic"),
                self.assertRaises(ValueError),
            ):
                r12.verify_revision(manifest)
        for mutate in [
            lambda m: m["prerequisites"].update({"hostedBoundaryArn": "synthetic"}),
            lambda m: m["filesSha256"].update({r12.PREFIX + "phase4_launch.py": "0" * 64}),
            lambda m: m["filesSha256"].update({r12.PREFIX + "phase4_diagnostics.py": "0" * 64}),
            lambda m: m["amendmentR12"].update({"observedExitCode": 1}),
            lambda m: m["amendmentR11"].update({"trustWrites": 1}),
            lambda m: m.update({"cost": None}),
        ]:
            bad = copy.deepcopy(manifest)
            mutate(bad)
            with self.assertRaises(ValueError):
                r12.verify_revision(bad)

    def test_bound_evidence_is_the_launchers_success_shape(self):
        self.assertTrue(all(v is True for v in r12.COMPLETION.values()))
        self.assertIn("migration_committed", r12.COMPLETION)
        self.assertEqual(r12.TASK_DEFINITION, r12.r11.r10.r9.TASK)
        self.assertEqual(r12.STREAM, "runtime/api/" + r12.TASK.rsplit("/", 1)[1])
        self.assertEqual(cred.BASE_MANDATORY_REFRESH, r12.AMENDMENT["baseMandatoryRefreshSeconds"])
        self.assertLess(cred.BASE_MANDATORY_REFRESH, r12.AMENDMENT["freshCredentialSeconds"])


class CredentialTests(unittest.TestCase):
    """Real botocore RefreshableCredentials behind the launcher's refreshing()."""

    def frozen(self, initial, refresh, mandatory):
        boto = cred.refreshing(refresh, initial, mandatory)
        return boto.get_credentials().get_frozen_credentials()

    def test_failed_refresh_between_floor_and_600_keeps_current_credentials(self):
        refresh = Mock(side_effect=ValueError("fresh_private_credentials_required"))
        got = self.frozen(creds(400), refresh, cred.BASE_MANDATORY_REFRESH)
        self.assertEqual(got.access_key, "synthetic-key")
        refresh.assert_called()
        # Without R12's floor, the same moment aborts the stage (the R11 migrate failure).
        with self.assertRaises(ValueError):
            self.frozen(creds(400), refresh, None)

    def test_below_floor_a_failed_refresh_still_aborts(self):
        refresh = Mock(side_effect=ValueError("fresh_private_credentials_required"))
        with self.assertRaises(ValueError):
            self.frozen(creds(60), refresh, cred.BASE_MANDATORY_REFRESH)

    def test_renewed_credentials_are_adopted_only_through_the_600_second_check(self):
        refresh = Mock(return_value=creds(900, key="renewed"))
        got = self.frozen(creds(400), refresh, cred.BASE_MANDATORY_REFRESH)
        self.assertEqual(got.access_key, "renewed")
        with self.assertRaises(ValueError):
            cred.metadata(raw_creds(599))
        self.assertEqual(cred.metadata(raw_creds(900))["access_key"], "synthetic-key")

    def test_session_uses_the_floor_and_operator_reuses_the_base_session(self):
        out = Mock(returncode=0, stdout=json.dumps(raw_creds(900)))
        checked = Mock()
        checked.client.return_value.get_caller_identity.return_value = {
            "Account": c.ACCOUNT,
            "Arn": NABILA,
        }
        with (
            patch.object(cred.subprocess, "run", return_value=out) as run,
            patch("boto3.Session", return_value=checked),
            patch.object(cred, "refreshing", return_value=Mock()) as refreshing,
        ):
            base = cred.session("marathon-dev")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(refreshing.call_args.args[2], cred.BASE_MANDATORY_REFRESH)
        result = Mock()
        result.client.return_value.assume_role.return_value = {"Credentials": raw_creds(3600)}
        with (
            patch.object(cred, "session", side_effect=AssertionError("second export")),
            patch.object(cred, "DiagnosticSession", side_effect=lambda s: s),
        ):
            bound, _ = cred.operator_session("marathon-dev", (result, base[1], base[2]))
        result.client.return_value.assume_role.assert_called_once_with(
            RoleArn=c.OPERATOR, RoleSessionName="P6Phase4Approved", DurationSeconds=3600
        )
        self.assertIsNotNone(bound)

    def test_refresh_keeps_one_caller_and_floor_is_base_session_only(self):
        out = Mock(returncode=0, stdout=json.dumps(raw_creds(900)))
        checked = Mock()
        other = "arn:aws:iam::089296488629:user/synthetic"
        checked.client.return_value.get_caller_identity.side_effect = [
            {"Account": c.ACCOUNT, "Arn": NABILA},
            {"Account": c.ACCOUNT, "Arn": NABILA},
            {"Account": c.ACCOUNT, "Arn": other},
        ]
        with (
            patch.object(cred.subprocess, "run", return_value=out),
            patch("boto3.Session", return_value=checked),
            patch.object(cred, "refreshing", return_value=Mock()) as refreshing,
        ):
            cred.session("marathon-dev")
            renew = refreshing.call_args.args[0]
            self.assertEqual(renew()["access_key"], "synthetic-key")
            with self.assertRaisesRegex(ValueError, "credential_identity_changed"):
                renew()
        operator = f"arn:aws:sts::{c.ACCOUNT}:assumed-role/MarathonPhotoDevDeploymentOperator/s"
        checked.client.return_value.get_caller_identity.side_effect = None
        checked.client.return_value.get_caller_identity.return_value = {
            "Account": c.ACCOUNT,
            "Arn": operator,
        }
        with (
            patch.object(cred.subprocess, "run", return_value=out),
            patch("boto3.Session", return_value=checked),
            patch.object(cred, "refreshing", return_value=Mock()) as refreshing,
        ):
            cred.session("marathon-dev", operator_only=True)
        self.assertIsNone(refreshing.call_args.args[2])

    def test_deploy_imported_operator_session_passes_the_base_session_through(self):
        """The wrapper phase4_deploy actually calls (phase4_contract) must accept the base."""
        self.assertIs(d.operator_session, c.operator_session)
        base = (Mock(), Mock(), {"Arn": NABILA})
        with patch.object(cred, "operator_session", return_value=("bound", "cfg")) as create:
            self.assertEqual(d.operator_session("marathon-dev", base), ("bound", "cfg"))
            create.assert_called_once_with("marathon-dev", base)
            self.assertEqual(d.operator_session("marathon-dev"), ("bound", "cfg"))
            create.assert_called_with("marathon-dev", None)

    def test_deploy_exports_once_per_stage(self):
        source = (c.DIRECTORY / "phase4_deploy.py").read_text()
        self.assertEqual(source.count("session(args.profile)"), 1)
        self.assertEqual(source.count("operator_session(args.profile, base)"), 1)


def r11_state():
    return {
        "manifest": "f" * 64,
        "completed": ["prerequisites", "publish-api", "dormant"],
        "attempting": "migrate",
        "failure": dict(r12.FAILURE),
        "dormantApplied": ["synthetic"],
        "apiTaskArn": r12.TASK_DEFINITION,
        "publicationAttempts": 2,
        "privateRuns": 1,
        "privateTaskArn": r12.TASK,
        "privateTaskMode": "migrate",
        "r9FinalGrantAttempted": True,
        "r10TrustAttempted": True,
        "r10Failure": dict(r12.r11.READBACK_FAILURE),
        "r11TrustVerified": True,
        **{
            k: {"synthetic": k}
            for k in ["reconciliation", *(f"reconciliationR{n}" for n in range(2, 12))]
        },
    }


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.tools = self.root / "infra/.tools"
        self.tools.mkdir(parents=True)
        self.password = "synthetic-password"
        self.source = self.tools / r12.OLD_STATE
        self.approval = self.tools / "phase4-approval-r11.json"
        self.approval.write_bytes(c.canonical(r12.OLD_APPROVAL) + b"\n")
        self.addCleanup(patch.stopall)
        patch.object(r12, "ROOT", self.root).start()
        patch.object(r12, "OLD_HASH", "f" * 64).start()
        patch.object(r12, "OLD_APPROVAL_HASH", c.sha(self.approval.read_bytes())).start()
        patch.object(r12, "r11_manifest", return_value={"synthetic": True}).start()
        self.r11_check = patch.object(r12.r11, "require_reconciled").start()
        self.write_source(r11_state())
        self.record = {"reference": r12.REFERENCE, "approvedHead": "a" * 40}

    def write_source(self, state):
        key = r12.r11.r10.r9.r7.r6.r4.r1.journal_key(self.password, "f" * 64)
        d.save(self.source, state, key)
        patch.object(r12, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()

    def recover(self, check=lambda s: None):
        return r12.reconcile(self.tools, self.password, "e" * 64, self.record, check)

    def test_new_journal_records_migrate_exactly_like_a_completed_stage(self):
        before = {p: p.read_bytes() for p in self.tools.glob("*.json")}
        state = self.recover()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(self.r11_check.call_args.args[3], r12.OLD_APPROVAL)
        expected = r11_state()
        expected["completed"] = [*expected["completed"], "migrate"]
        expected.pop("attempting")
        expected.pop("failure")
        self.assertEqual(
            {k: v for k, v in state.items() if k not in {"manifest", "reconciliationR12"}},
            {k: v for k, v in expected.items() if k != "manifest"},
        )
        self.assertEqual(state["privateRuns"], 1)
        key = r12.r11.r10.r9.r7.r6.r4.r1.journal_key(self.password, "e" * 64)
        self.assertEqual(d.journal(self.tools / r12.NEW_STATE, "e" * 64, key), state)
        manifest = {"amendmentR12": r12.AMENDMENT}
        path = self.tools / r12.NEW_STATE
        self.r11_check.reset_mock()
        r12.require_reconciled(manifest, path, state, self.record)
        args = self.r11_check.call_args.args
        self.assertEqual(args[1], self.root / "infra/.tools" / r12.OLD_STATE)
        self.assertEqual(args[3], r12.OLD_APPROVAL)
        # A later stage (api) may append further stages and private runs.
        later = {**state, "completed": [*state["completed"], "api"], "privateRuns": 2}
        r12.require_reconciled(manifest, path, later, self.record)
        self.r11_check.side_effect = ValueError("embedded_r11_rejected")
        with self.assertRaises(ValueError):
            r12.require_reconciled(manifest, path, state, self.record)
        self.r11_check.side_effect = None
        with self.assertRaises(ValueError):
            r12.require_reconciled(manifest, self.tools / "other.json", state, self.record)
        for field, value in [
            ("completed", ["prerequisites", "publish-api", "dormant"]),
            ("privateRuns", 0),
            ("r11TrustVerified", None),
            ("reconciliationR11", None),
            ("publicationAttempts", 3),
        ]:
            with self.assertRaises(ValueError):
                r12.require_reconciled(manifest, path, {**state, field: value}, self.record)
        for record in [
            {**self.record, "approvedHead": "b" * 40},
            {**self.record, "reference": r12.r11.REFERENCE},
        ]:
            with self.assertRaises(ValueError):
                r12.require_reconciled(manifest, path, state, record)
        bad = copy.deepcopy(state)
        bad["reconciliationR12"]["completionRecord"]["migration_committed"] = False
        with self.assertRaises(ValueError):
            r12.require_reconciled(manifest, path, bad, self.record)
        with self.assertRaises(ValueError):
            self.recover()

    def test_only_the_exact_r11_migrate_abort_is_recoverable(self):
        for field, value in [
            ("failure", {"errorCode": "AccessDenied", "operation": "ecs.run_task"}),
            ("attempting", "api"),
            ("privateRuns", 2),
            ("privateTaskArn", "arn:aws:ecs:us-east-1:089296488629:task/x/synthetic"),
            ("privateTaskMode", "forwarding"),
            ("r11TrustVerified", None),
            ("otpChallengeRequested", True),
            ("completed", ["prerequisites", "publish-api"]),
        ]:
            state = r11_state()
            state[field] = value
            self.write_source(state)
            with self.assertRaises(ValueError):
                self.recover()
            self.assertFalse((self.tools / r12.NEW_STATE).exists())
        self.write_source(r11_state())
        self.record["reference"] = r12.r11.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r12.REFERENCE
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.approval.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r12.NEW_STATE).exists())

    def test_hashed_bytes_are_the_authenticated_bytes(self):
        wrapper = json.loads(self.source.read_bytes())
        wrapper["state"]["privateRuns"] = 0
        with self.assertRaises(ValueError):
            r12.authenticate(c.canonical(wrapper) + b"\n", self.password)
        self.assertEqual(r12.authenticate(self.source.read_bytes(), self.password), r11_state())


class LivePreflightTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        self.event = {
            "eventID": r12.RUN_EVENT["eventId"],
            "requestID": r12.RUN_EVENT["requestID"],
            "eventTime": r12.RUN_EVENT["eventTime"],
            "eventSource": "ecs.amazonaws.com",
            "userIdentity": {"arn": r12.OPERATOR_SESSION},
            "responseElements": {
                "tasks": [
                    {
                        "taskArn": r12.TASK,
                        "taskDefinitionArn": r12.TASK_DEFINITION,
                        "startedBy": r12.RUN_EVENT["startedBy"],
                    }
                ]
            },
        }
        self.events = [self.event]
        self.task = {
            "lastStatus": "STOPPED",
            "containers": [{"exitCode": 0}],
            "taskDefinitionArn": r12.TASK_DEFINITION,
        }
        self.described = {"tasks": [self.task], "failures": []}
        self.records = [r12.COMPLETION]
        self.pages = None
        self.service = self.manifest["rollback"]["apiTaskArn"]
        self.grant = r12.r11.r10.r9.grant(self.manifest, SENDER)
        self.trust = r12.r11.r10.TRUST
        self.addCleanup(patch.stopall)
        self.pipeline = patch.object(d, "pipeline").start()
        patch.object(r12.r11.r10, "trust", side_effect=lambda r, cfg: self.trust).start()

    def read(self):
        trail, ecs, logs, iam = Mock(), Mock(), Mock(), Mock()
        trail.get_paginator.return_value.paginate.side_effect = lambda **kw: [
            {"Events": [{"CloudTrailEvent": json.dumps(e)} for e in self.events]}
        ]
        ecs.describe_tasks.side_effect = lambda **kw: self.described
        ecs.describe_services.side_effect = lambda **kw: {
            "services": [{"taskDefinition": self.service}],
            "failures": [],
        }

        def log_page(**kw):
            if self.pages is not None:
                return self.pages[kw.get("nextToken")]
            if kw.get("nextToken"):
                # CloudWatch's end of stream: no events, the same forward token again.
                return {"events": [], "nextForwardToken": kw["nextToken"]}
            return {
                "events": [{"message": "not json"}]
                + [{"message": json.dumps(r)} for r in self.records],
                "nextForwardToken": "f/end",
            }

        logs.get_log_events.side_effect = log_page
        iam.get_role_policy.side_effect = lambda **kw: {"PolicyDocument": self.grant}
        clients = {"cloudtrail": trail, "ecs": ecs, "logs": logs, "iam": iam}
        read = Mock()
        read.client.side_effect = lambda name, **kw: clients[name]
        return read

    def run_preflight(self):
        r12.live_preflight(self.read(), None, self.manifest, SENDER)

    def test_exact_evidence_passes_and_runs_the_launchers_post_stage_check(self):
        self.run_preflight()
        self.pipeline.assert_called_once()
        # ECS forgets stopped tasks after about an hour; MISSING is accepted, nothing else.
        self.described = {"tasks": [], "failures": [{"reason": "MISSING"}]}
        self.run_preflight()

    def test_log_readback_reads_every_page(self):
        record = {"message": json.dumps(r12.COMPLETION)}
        self.pages = {
            None: {"events": [{"message": "start"}], "nextForwardToken": "f/1"},
            "f/1": {"events": [record], "nextForwardToken": "f/2"},
            "f/2": {"events": [], "nextForwardToken": "f/2"},
        }
        self.run_preflight()
        self.pages["f/2"] = {"events": [record], "nextForwardToken": "f/3"}
        self.pages["f/3"] = {"events": [], "nextForwardToken": "f/3"}
        with self.assertRaisesRegex(ValueError, "private_task_completion_changed"):
            self.run_preflight()

    def test_any_changed_evidence_or_stack_denies(self):
        def changed_event(**kw):
            return [{**self.event, **kw}]

        cases = [
            ("events", []),
            ("events", [self.event, self.event]),
            ("events", changed_event(errorCode="AccessDenied")),
            ("events", changed_event(userIdentity={"arn": NABILA})),
            ("events", changed_event(eventID="synthetic")),
            ("described", {"tasks": [{**self.task, "containers": [{"exitCode": 1}]}]}),
            ("described", {"tasks": [{**self.task, "lastStatus": "RUNNING"}]}),
            ("described", {"tasks": [], "failures": []}),
            ("records", []),
            ("records", [r12.COMPLETION, r12.COMPLETION]),
            ("records", [{**r12.COMPLETION, "migration_committed": False}]),
            ("service", r12.TASK_DEFINITION),
            ("grant", {"synthetic": True}),
            ("trust", r12.r11.r10.OLD_TRUST),
        ]
        for name, value in cases:
            saved = getattr(self, name)
            setattr(self, name, value)
            with self.assertRaises(ValueError, msg=name):
                self.run_preflight()
            setattr(self, name, saved)
        self.pipeline.side_effect = ValueError("pipeline_changed")
        with self.assertRaises(ValueError):
            self.run_preflight()


class LauncherTests(unittest.TestCase):
    def test_stage_launchers_reach_r12_and_offline_entrypoint_verifies(self):
        import phase4_reconcile_r3 as r3

        manifest = {
            "amendmentR4": {},
            "amendmentR7": {},
            "amendmentR11": r12.r11.AMENDMENT,
            "amendmentR12": r12.AMENDMENT,
        }
        with patch.object(r12, "require_reconciled") as target:
            r3.require_reconciled(manifest, Path("synthetic"), {}, {})
        target.assert_called_once_with(manifest, Path("synthetic"), {}, {})
        result = subprocess.run(
            [sys.executable, str(c.DIRECTORY / "phase4_reconcile_r12.py")],
            capture_output=True,
            text=True,
            cwd=c.ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        report = json.loads(result.stdout)
        self.assertTrue(report["amendmentVerified"])
        self.assertEqual(report["awsCalls"], 0)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(r12.OLD_APPROVAL, handle)
        self.addCleanup(Path(handle.name).unlink)
        with self.assertRaises(ValueError):
            c.approval(c.DIRECTORY / "phase4/operation.json", Path(handle.name))


if __name__ == "__main__":
    unittest.main()
