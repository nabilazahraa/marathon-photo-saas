"""Focused R10 tests: exact operator trust addition and denied-migrate recovery."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import boto3
import phase4_contract as c
import phase4_deploy as d
import phase4_diagnostics as diag
import phase4_reconcile_r10 as r10
from botocore.stub import Stubber

SENDER = "sender@example.invalid"


class PolicyTests(unittest.TestCase):
    def test_trust_only_adds_nabila_and_keeps_shaheer(self):
        self.assertEqual(c.sha(c.canonical(r10.OLD_TRUST)), r10.OLD_TRUST_SHA)
        old, new = r10.OLD_TRUST["Statement"], r10.TRUST["Statement"]
        self.assertEqual(len(old), 1)
        self.assertEqual(len(new), 1)
        self.assertEqual(
            {k: v for k, v in new[0].items() if k != "Principal"},
            {k: v for k, v in old[0].items() if k != "Principal"},
        )
        self.assertEqual(new[0]["Principal"], {"AWS": [r10.NABILA, r10.SHAHEER]})
        self.assertEqual(new[0]["Action"], "sts:AssumeRole")
        self.assertNotIn("*", json.dumps(r10.TRUST))
        self.assertEqual(r10.AMENDMENT["trustSha256"], c.sha(c.canonical(r10.TRUST)))

    def test_manifest_changes_only_trust_binding_and_exact_patches(self):
        # R11 later added its own dispatch and trust binding; R10's rules are checked against
        # R10's merged head, and the live manifest verifies through the R7 dispatch.
        import phase4_reconcile_r11 as r11

        merged = r11.previous_manifest()
        self.assertEqual(merged["amendmentR10"], r10.AMENDMENT)
        old = r10.previous_manifest()
        self.assertEqual(
            {
                k
                for k in merged["prerequisites"]
                if merged["prerequisites"][k] != old["prerequisites"][k]
            },
            {"operatorTrustSha256"},
        )
        self.assertEqual(r11.blob(r10.PREFIX + "phase4_reconcile_r7.py"), r10.r7_dispatch())
        self.assertEqual(r11.blob(r10.PREFIX + "phase4_diagnostics.py"), r10.diagnostics())
        self.assertEqual((c.DIRECTORY / "phase4_diagnostics.py").read_bytes(), r10.diagnostics())
        self.assertIn("update_assume_role_policy", diag.METHODS["iam"])
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        r10.r9.r7.verify_revision(manifest)
        for mutate in [
            lambda m: m["prerequisites"].update({"operatorTrustSha256": r10.OLD_TRUST_SHA}),
            lambda m: m["prerequisites"].update({"hostedBoundaryArn": "synthetic"}),
            lambda m: m["filesSha256"].update({r10.PREFIX + "phase4_launch.py": "0" * 64}),
            lambda m: m["amendmentR10"].update({"addedPrincipal": "synthetic"}),
            lambda m: m.update({"cost": None}),
        ]:
            bad = copy.deepcopy(manifest)
            mutate(bad)
            with self.assertRaises(ValueError):
                r10.r9.r7.verify_revision(bad)


def r9_state():
    return {
        "manifest": "f" * 64,
        "completed": ["prerequisites", "publish-api", "dormant"],
        "dormantApplied": list(r10.r9.APPLIED),
        "apiTaskArn": r10.r9.TASK,
        "attempting": "migrate",
        "failure": dict(r10.FAILURE),
        "r9FinalGrantAttempted": True,
        "publicationAttempts": 2,
        **{
            k: {"synthetic": k}
            for k in [
                "reconciliation",
                "reconciliationR2",
                "reconciliationR3",
                "reconciliationR4",
                "reconciliationR5",
                "reconciliationR6",
                "reconciliationR7",
                "reconciliationR8",
                "reconciliationR9",
            ]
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
        self.source = self.tools / r10.OLD_STATE
        self.approval = self.tools / "phase4-approval-r9.json"
        self.approval.write_bytes(c.canonical(r10.OLD_APPROVAL) + b"\n")
        self.addCleanup(patch.stopall)
        patch.object(r10, "ROOT", self.root).start()
        patch.object(r10, "OLD_HASH", "f" * 64).start()
        patch.object(r10, "OLD_APPROVAL_HASH", c.sha(self.approval.read_bytes())).start()
        patch.object(r10, "previous_manifest", return_value={"synthetic": True}).start()
        self.r9_check = patch.object(r10.r9, "require_reconciled").start()
        self.write_source(r9_state())
        self.record = {"reference": r10.REFERENCE, "approvedHead": "a" * 40}

    def write_source(self, state):
        d.save(self.source, state, r10.r9.r7.r6.r4.r1.journal_key(self.password, "f" * 64))
        patch.object(r10, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()

    def recover(self, check=lambda s: None):
        return r10.reconcile(self.tools, self.password, "e" * 64, self.record, check)

    def test_new_journal_clears_only_the_denied_migrate_attempt(self):
        before = {p: p.read_bytes() for p in self.tools.glob("*.json")}
        state = self.recover()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(self.r9_check.call_args.args[3], r10.OLD_APPROVAL)
        expected = r9_state()
        expected.pop("attempting")
        expected.pop("failure")
        self.assertEqual(
            {k: v for k, v in state.items() if k not in {"manifest", "reconciliationR10"}},
            {k: v for k, v in expected.items() if k != "manifest"},
        )
        key = r10.r9.r7.r6.r4.r1.journal_key(self.password, "e" * 64)
        self.assertEqual(d.journal(self.tools / r10.NEW_STATE, "e" * 64, key), state)
        manifest = {"amendmentR10": r10.AMENDMENT}
        path = self.tools / r10.NEW_STATE
        self.r9_check.reset_mock()
        r10.require_history(manifest, path, state, self.record)
        self.r9_check.assert_called_once()
        args = self.r9_check.call_args.args
        self.assertNotIn("amendmentR10", args[0])
        self.assertEqual(args[1], self.root / "infra/.tools" / r10.OLD_STATE)
        self.assertEqual(args[3], r10.OLD_APPROVAL)
        self.r9_check.side_effect = ValueError("embedded_r9_rejected")
        with self.assertRaises(ValueError):
            r10.require_history(manifest, path, state, self.record)
        self.r9_check.side_effect = None
        with self.assertRaises(ValueError):
            r10.require_history(manifest, self.tools / "other.json", state, self.record)
        # Later stages need the applied, read-back trust.
        with self.assertRaises(ValueError):
            r10.require_reconciled(manifest, path, state, self.record)
        r10.require_reconciled(manifest, path, {**state, "r10TrustApplied": True}, self.record)
        for field, value in [("publicationAttempts", 3), ("reconciliationR9", None)]:
            with self.assertRaises(ValueError):
                r10.require_history(manifest, path, {**state, field: value}, self.record)
        for record in [
            {**self.record, "approvedHead": "b" * 40},
            {**self.record, "reference": r10.r9.REFERENCE},
        ]:
            with self.assertRaises(ValueError):
                r10.require_history(manifest, path, state, record)
        bad = copy.deepcopy(state)
        bad["reconciliationR10"]["previousApproval"]["approvedBy"] = "Shaheer Tariq"
        with self.assertRaises(ValueError):
            r10.require_history(manifest, path, bad, self.record)
        with self.assertRaises(ValueError):
            self.recover()

    def test_only_exact_r9_denial_is_recoverable(self):
        for field, value in [
            ("failure", {"errorCode": "AccessDenied", "operation": "ecs.run_task"}),
            ("attempting", "api"),
            ("privateRuns", 1),
            ("otpChallengeRequested", True),
            ("completed", ["prerequisites", "publish-api"]),
        ]:
            state = r9_state()
            state[field] = value
            self.write_source(state)
            with self.assertRaises(ValueError):
                self.recover()
            self.assertFalse((self.tools / r10.NEW_STATE).exists())
        self.write_source(r9_state())
        self.record["reference"] = r10.r9.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r10.REFERENCE
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.approval.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r10.NEW_STATE).exists())

    def test_hashed_bytes_are_the_authenticated_bytes(self):
        wrapper = json.loads(self.source.read_bytes())
        wrapper["state"]["privateRuns"] = 0
        with self.assertRaises(ValueError):
            r10.authenticate(c.canonical(wrapper) + b"\n", self.password)
        self.assertEqual(r10.authenticate(self.source.read_bytes(), self.password), r9_state())


class TrustTests(unittest.TestCase):
    """Real DiagnosticSession allowlist over a synthetic IAM transport."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / r10.NEW_STATE
        self.key = b"k" * 32
        state = r9_state()
        state.pop("attempting")
        state.pop("failure")
        self.state = state
        sdk = boto3.Session(
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        self.iam = Mock()
        self.live = r10.OLD_TRUST
        self.iam.get_role.side_effect = lambda RoleName: {
            "Role": {"AssumeRolePolicyDocument": self.live}
        }

        def update(RoleName, PolicyDocument):
            self.assertTrue(d.journal(self.path, "f" * 64, self.key)["r10TrustAttempted"])
            self.assertEqual(RoleName, r10.ROLE)
            self.live = json.loads(PolicyDocument)

        self.iam.update_assume_role_policy.side_effect = update
        self.sts = Mock()
        self.addCleanup(patch.stopall)
        patch.object(
            sdk, "client", side_effect=lambda s, **kw: self.sts if s == "sts" else self.iam
        ).start()
        patch("time.sleep").start()
        diag.set_stage("recovery")
        self.addCleanup(diag.set_stage, "offline")
        self.session = diag.DiagnosticSession(sdk)

    def apply(self):
        r10.apply_trust(self.session, None, self.state, self.path, self.key)

    def test_flag_is_durable_before_single_write_then_exact_readback(self):
        self.apply()
        self.iam.update_assume_role_policy.assert_called_once()
        self.sts.assume_role.assert_called_once_with(
            RoleArn=c.OPERATOR, RoleSessionName="P6Phase4R10Probe", DurationSeconds=900
        )
        self.assertEqual(self.live, r10.TRUST)
        saved = d.journal(self.path, "f" * 64, self.key)
        self.assertTrue(saved["r10TrustApplied"])
        with self.assertRaises(ValueError):
            self.apply()

    def test_ambiguous_attempt_is_readback_only(self):
        self.state["r10TrustAttempted"] = True
        with self.assertRaises(ValueError):
            self.apply()
        self.iam.update_assume_role_policy.assert_not_called()
        self.assertNotIn("r10TrustApplied", self.state)
        self.live = r10.TRUST
        self.apply()
        self.iam.update_assume_role_policy.assert_not_called()
        self.assertTrue(self.state["r10TrustApplied"])

    def test_propagation_probe_retries_then_blocks_applied_until_sts_honours_trust(self):
        self.sts.assume_role.side_effect = [ValueError("denied")] * 2 + [{}]
        self.apply()
        self.assertEqual(self.sts.assume_role.call_count, 3)
        self.assertTrue(self.state["r10TrustApplied"])
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / r10.NEW_STATE
        self.state = {k: v for k, v in self.state.items() if not k.startswith("r10Trust")}
        self.live = r10.OLD_TRUST
        self.sts.assume_role.side_effect = ValueError("denied")
        with self.assertRaises(ValueError):
            self.apply()
        self.assertTrue(self.state["r10TrustAttempted"])
        self.assertNotIn("r10TrustApplied", self.state)
        # A later run is readback-only and probes again; no second trust write.
        self.sts.assume_role.side_effect = None
        self.apply()
        self.assertEqual(self.iam.update_assume_role_policy.call_count, 2)
        self.assertTrue(self.state["r10TrustApplied"])

    def test_unexpected_baseline_or_unfinished_stage_writes_nothing(self):
        self.live = {**r10.OLD_TRUST, "Statement": []}
        with self.assertRaises(ValueError):
            self.apply()
        self.assertNotIn("r10TrustAttempted", self.state)
        self.live = r10.OLD_TRUST
        self.state["attempting"] = "migrate"
        with self.assertRaises(ValueError):
            self.apply()
        self.iam.update_assume_role_policy.assert_not_called()


class LivePreflightTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        sdk = boto3.Session(
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        self.trail = sdk.client("cloudtrail")
        self.stub = Stubber(self.trail)
        self.stub.activate()
        self.addCleanup(self.stub.deactivate)
        self.ecs, self.iam = Mock(), Mock()
        self.ecs.describe_services.return_value = {
            "services": [{"taskDefinition": self.manifest["rollback"]["apiTaskArn"]}],
            "failures": [],
        }
        self.iam.get_role_policy.return_value = {
            "PolicyDocument": r10.r9.grant(self.manifest, SENDER)
        }
        clients = {"cloudtrail": self.trail, "ecs": self.ecs, "iam": self.iam}
        self.addCleanup(patch.stopall)
        patch.object(sdk, "client", side_effect=lambda s, **kw: clients[s]).start()
        diag.set_stage("recovery")
        self.addCleanup(diag.set_stage, "offline")
        self.session = diag.DiagnosticSession(sdk)
        self.event = {
            "eventSource": "sts.amazonaws.com",
            "eventName": "AssumeRole",
            "errorCode": "AccessDenied",
            "requestID": r10.EVENT["requestID"],
            "eventTime": r10.EVENT["eventTime"],
            "recipientAccountId": c.ACCOUNT,
            "userIdentity": {"arn": r10.NABILA},
        }

    def respond(self, event, runs):
        self.stub.add_response(
            "lookup_events",
            {"Events": [{"EventId": r10.EVENT["eventId"], "CloudTrailEvent": json.dumps(event)}]},
            {
                "LookupAttributes": [
                    {"AttributeKey": "EventId", "AttributeValue": r10.EVENT["eventId"]}
                ]
            },
        )
        if runs is not None:
            self.stub.add_response(
                "lookup_events",
                {"Events": runs},
                {
                    "LookupAttributes": [
                        {"AttributeKey": "EventName", "AttributeValue": "RunTask"}
                    ],
                    "StartTime": datetime.fromisoformat("2026-12-09T04:30:00+00:00"),
                },
            )

    def run_preflight(self):
        r10.live_preflight(self.session, None, self.manifest, SENDER)

    def test_exact_denied_event_and_no_private_task_pass(self):
        self.respond(self.event, [])
        self.run_preflight()
        self.stub.assert_no_pending_responses()

    def test_changed_r9_final_grant_denies(self):
        self.iam.get_role_policy.return_value = {"PolicyDocument": {"synthetic": True}}
        self.respond(self.event, [])
        with self.assertRaises(ValueError):
            self.run_preflight()

    def test_changed_event_any_run_task_or_moved_service_denies(self):
        self.respond({**self.event, "userIdentity": {"arn": r10.SHAHEER}}, None)
        with self.assertRaises(ValueError):
            self.run_preflight()
        self.respond(self.event, [{"EventId": "synthetic", "CloudTrailEvent": "{}"}])
        with self.assertRaises(ValueError):
            self.run_preflight()
        self.ecs.describe_services.return_value = {
            "services": [{"taskDefinition": r10.r9.TASK}],
            "failures": [],
        }
        self.respond(self.event, [])
        with self.assertRaises(ValueError):
            self.run_preflight()


class LauncherTests(unittest.TestCase):
    def test_stage_launchers_reach_r10_and_r10_entrypoint_refuses_later_manifest(self):
        import phase4_reconcile_r3 as r3

        manifest = {"amendmentR4": {}, "amendmentR7": {}, "amendmentR10": r10.AMENDMENT}
        with patch.object(r10, "require_reconciled") as target:
            r3.require_reconciled(manifest, Path("synthetic"), {}, {})
        target.assert_called_once_with(manifest, Path("synthetic"), {}, {})
        result = subprocess.run(
            [sys.executable, str(c.DIRECTORY / "phase4_reconcile_r10.py")],
            capture_output=True,
            text=True,
            cwd=c.ROOT,
        )
        # R11 supersedes R10: the R10 entrypoint must not run against the R11 manifest.
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertFalse(json.loads(result.stdout)["completed"])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(r10.OLD_APPROVAL, handle)
        self.addCleanup(Path(handle.name).unlink)
        with self.assertRaises(ValueError):
            c.approval(c.DIRECTORY / "phase4/operation.json", Path(handle.name))


if __name__ == "__main__":
    unittest.main()
