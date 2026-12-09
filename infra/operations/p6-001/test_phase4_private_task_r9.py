"""Focused R9 tests: exact ECS Exec operator correction and final-grant-only recovery."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import boto3
import phase4_contract as c
import phase4_deploy as d
import phase4_diagnostics as diag
import phase4_reconcile_r9 as r9

SENDER = "sender@example.invalid"


def old_template():
    return json.loads(r9.blob(r9.PREFIX + r9.TEMPLATE))


class PolicyTests(unittest.TestCase):
    def test_only_ecs_exec_key_moves_to_existing_string_equals(self):
        old = old_template()
        new = json.loads((c.DIRECTORY / r9.TEMPLATE).read_bytes())
        self.assertEqual(new, r9.correct(old))
        self.assertEqual(
            (c.DIRECTORY / r9.TEMPLATE).read_bytes(), c.canonical(r9.correct(old)) + b"\n"
        )
        changed = [
            i
            for i, (a, b) in enumerate(zip(old["Statement"], new["Statement"], strict=True))
            if a != b
        ]
        self.assertEqual(len(old["Statement"]), len(new["Statement"]))
        self.assertEqual([new["Statement"][i]["Sid"] for i in changed], ["PrivateTaskRun"])
        run = new["Statement"][changed[0]]
        self.assertEqual(
            run["Condition"],
            {
                "ArnEquals": {"ecs:cluster": r9.CLUSTER},
                "StringEquals": {
                    "aws:RequestedRegion": "us-east-1",
                    "ecs:enable-execute-command": "false",
                },
            },
        )
        self.assertEqual(
            {k: v for k, v in run.items() if k != "Condition"},
            {k: v for k, v in old["Statement"][changed[0]].items() if k != "Condition"},
        )
        # Every explicit deny is untouched.
        self.assertEqual(
            [s for s in old["Statement"] if s["Effect"] == "Deny"],
            [s for s in new["Statement"] if s["Effect"] == "Deny"],
        )

    def test_pre_task_policy_is_byte_identical_and_task_grant_is_exact(self):
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        with patch.object(d, "PHASE4", Path(tempfile.mkdtemp())):
            (d.PHASE4 / "operator.policy.template.json").write_bytes(
                c.canonical(old_template()) + b"\n"
            )
            old_pre = d.policy(manifest, SENDER)
            old_task = d.policy(manifest, SENDER, r9.TASK)
        self.assertEqual(c.canonical(d.policy(manifest, SENDER)), c.canonical(old_pre))
        new_task = r9.grant(manifest, SENDER)
        self.assertEqual(len(old_task["Statement"]), len(new_task["Statement"]))
        differ = [
            (a, b)
            for a, b in zip(old_task["Statement"], new_task["Statement"], strict=True)
            if a != b
        ]
        self.assertEqual(len(differ), 1)
        before, after = differ[0]
        self.assertEqual(after["Sid"], "PrivateTaskRun")
        self.assertEqual(after["Condition"], json.loads(r9.CORRECTED))
        self.assertEqual(before["Condition"]["Bool"], {"ecs:enable-execute-command": "false"})
        self.assertEqual(
            {k: v for k, v in before.items() if k != "Condition"},
            {k: v for k, v in after.items() if k != "Condition"},
        )
        run = [s for s in new_task["Statement"] if s["Sid"] == "PrivateTaskRun"][0]
        self.assertEqual(run["Resource"], r9.TASK)

    def test_correction_rejects_any_other_baseline(self):
        old = old_template()
        for change in [
            lambda s: s["Condition"].pop("Bool"),
            lambda s: s["Condition"]["Bool"].update({"ecs:enable-execute-command": "true"}),
            lambda s: s["Condition"]["ArnEquals"].update({"ecs:cluster": "*"}),
            lambda s: s.update({"Resource": "*"}),
        ]:
            bad = copy.deepcopy(old)
            change([s for s in bad["Statement"] if s.get("Sid") == "PrivateTaskRun"][0])
            with self.assertRaises(ValueError):
                r9.correct(bad)

    def test_r7_change_is_exactly_the_two_dispatch_insertions(self):
        # R10 later added its own dispatch; R9's rule is checked against R9's merged head.
        import phase4_reconcile_r10 as r10

        self.assertEqual(r10.blob(r9.PREFIX + "phase4_reconcile_r7.py"), r9.r7_dispatch())

    def test_frozen_revision_is_bound_and_scope_changes_deny(self):
        # Later revisions verify through the R7 dispatch, which reaches R10 and then R9's file.
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        r9.r7.verify_revision(manifest)
        for mutate in [
            lambda m: m["filesSha256"].update(
                {r9.PREFIX + "phase4/hosted-execution-read.policy.json": "0" * 64}
            ),
            lambda m: m["filesSha256"].update({r9.PREFIX + r9.TEMPLATE: "0" * 64}),
            lambda m: m["amendmentR9"].update({"apiTaskArn": "synthetic"}),
            lambda m: m.update({"cost": None}),
        ]:
            bad = copy.deepcopy(manifest)
            mutate(bad)
            with self.assertRaises(ValueError):
                r9.r7.verify_revision(bad)


def r8_state():
    return {
        "manifest": "f" * 64,
        "completed": ["prerequisites", "publish-api"],
        "dormantApplied": list(r9.APPLIED),
        "apiTaskArn": r9.TASK,
        "attempting": "dormant",
        "failure": dict(r9.FAILURE),
        "logsPermissionApplied": True,
        "bootstrapPermissionApplied": True,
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
            ]
        },
    }


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.tools = self.root / "infra/.tools"
        self.tools.mkdir(parents=True)
        self.password = "synthetic-password"
        self.source = self.tools / r9.OLD_STATE
        self.write_source(r8_state())
        self.approval = self.tools / "phase4-approval-r8.json"
        self.approval.write_bytes(c.canonical(r9.OLD_APPROVAL) + b"\n")
        (self.tools / "phase4-approval-r7.json").write_bytes(b"{}")
        self.addCleanup(patch.stopall)
        patch.object(r9, "ROOT", self.root).start()
        patch.object(r9, "OLD_HASH", "f" * 64).start()
        patch.object(r9, "OLD_APPROVAL_HASH", c.sha(self.approval.read_bytes())).start()
        patch.object(r9, "previous_manifest", return_value={"synthetic": True}).start()
        self.r7_check = patch.object(r9.r7, "require_reconciled").start()
        self.record = {"reference": r9.REFERENCE, "approvedHead": "a" * 40}

    def write_source(self, state):
        d.save(self.source, state, r9.r7.r6.r4.r1.journal_key(self.password, "f" * 64))
        patch.object(r9, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()

    def recover(self, check=lambda s: None):
        return r9.reconcile(self.tools, self.password, "e" * 64, self.record, check)

    def test_new_journal_preserves_checkpoint_history_and_failed_attempt(self):
        before = {p: p.read_bytes() for p in self.tools.glob("*.json")}
        state = self.recover()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.r7_check.assert_called_once()
        self.assertEqual(self.r7_check.call_args.args[3], r9.OLD_APPROVAL)
        self.assertEqual(state["attempting"], "dormant")
        self.assertEqual(state["failure"], r9.FAILURE)
        self.assertEqual(state["completed"], ["prerequisites", "publish-api"])
        self.assertEqual(state["publicationAttempts"], 2)
        self.assertEqual(state["dormantApplied"], r9.APPLIED)
        self.assertEqual(state["manifest"], "e" * 64)
        history = state["reconciliationR9"]
        self.assertEqual(history["previousJournal"], json.loads(before[self.source]))
        self.assertEqual(
            history["preservedFilesSha256"], {p.name: c.sha(raw) for p, raw in before.items()}
        )
        key = r9.r7.r6.r4.r1.journal_key(self.password, "e" * 64)
        self.assertEqual(d.journal(self.tools / r9.NEW_STATE, "e" * 64, key), state)
        manifest = {"amendmentR9": r9.AMENDMENT}
        r9.require_reconciled(manifest, self.tools / r9.NEW_STATE, state, self.record)
        for field, value in [
            ("publicationAttempts", 0),
            ("apiTaskArn", "synthetic"),
            ("reconciliationR8", None),
        ]:
            bad = copy.deepcopy(state)
            bad[field] = value
            with self.assertRaises(ValueError):
                r9.require_reconciled(manifest, self.tools / r9.NEW_STATE, bad, self.record)
        for record in [
            {**self.record, "approvedHead": "b" * 40},
            {**self.record, "reference": r9.OLD_APPROVAL["reference"]},
        ]:
            with self.assertRaises(ValueError):
                r9.require_reconciled(manifest, self.tools / r9.NEW_STATE, state, record)
        for field, value in [
            ("previousApproval", {**r9.OLD_APPROVAL, "approvedBy": "synthetic"}),
            ("previousApprovalSha256", "0" * 64),
            ("previousJournalSha256", "0" * 64),
            ("failedGrantNotApplied", False),
        ]:
            bad = copy.deepcopy(state)
            bad["reconciliationR9"][field] = value
            with self.assertRaises(ValueError):
                r9.require_reconciled(manifest, self.tools / r9.NEW_STATE, bad, self.record)
        with self.assertRaises(ValueError):
            r9.require_reconciled(manifest, self.tools / "other.json", state, self.record)
        # The embedded R8 checkpoint is rechecked under the R8 approval, not R9's.
        self.r7_check.reset_mock()
        r9.require_reconciled(manifest, self.tools / r9.NEW_STATE, state, self.record)
        args = self.r7_check.call_args.args
        self.assertNotIn("amendmentR9", args[0])
        self.assertEqual(args[1], self.root / "infra/.tools" / r9.OLD_STATE)
        self.assertEqual(args[3], r9.OLD_APPROVAL)
        with self.assertRaises(ValueError):
            self.recover()

    def test_only_exact_r8_failure_and_r8_approval_are_recoverable(self):
        for field, value in [
            ("failure", {"errorCode": "LimitExceeded", "operation": "iam.put_role_policy"}),
            ("attempting", None),
            ("privateRuns", 1),
            ("otpChallengeRequested", True),
            ("dormantApplied", r9.APPLIED[:4]),
            ("publicationAttempts", 3),
        ]:
            state = r8_state()
            state[field] = value
            self.write_source(state)
            with self.assertRaises(ValueError):
                self.recover()
            self.assertFalse((self.tools / r9.NEW_STATE).exists())
        self.write_source(r8_state())
        self.record["reference"] = r9.OLD_APPROVAL["reference"]
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r9.REFERENCE
        self.approval.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.recover()
        self.assertFalse((self.tools / r9.NEW_STATE).exists())

    def test_hashed_bytes_are_the_authenticated_bytes(self):
        wrapper = json.loads(self.source.read_bytes())
        wrapper["state"]["publicationAttempts"] = 0
        forged = c.canonical(wrapper) + b"\n"
        with self.assertRaises(ValueError):
            r9.authenticate(forged, self.password)
        with self.assertRaises(ValueError):
            r9.authenticate(self.source.read_bytes(), "wrong-password")
        self.assertEqual(r9.authenticate(self.source.read_bytes(), self.password), r8_state())

    def test_guard_failure_or_concurrent_change_writes_nothing(self):
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.approval.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r9.NEW_STATE).exists())


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / r9.NEW_STATE
        self.key = b"k" * 32
        self.state = r8_state()
        self.events = []
        self.addCleanup(patch.stopall)
        self.live = patch.object(
            r9,
            "live_preflight",
            side_effect=lambda *a, granted=False: self.events.append(("preflight", granted)),
        ).start()
        self.install = patch.object(
            d,
            "install",
            side_effect=lambda *a: self.events.append(
                (
                    "install",
                    a[-1],
                    d.journal(self.path, "f" * 64, self.key)["r9FinalGrantAttempted"],
                )
            ),
        ).start()

    def complete(self):
        r9.complete_dormant(None, None, {}, self.state, self.path, self.key, SENDER)

    def test_attempt_is_durable_before_single_write_then_readback_completes(self):
        self.complete()
        self.assertEqual(
            self.events, [("preflight", False), ("install", r9.TASK, True), ("preflight", True)]
        )
        saved = d.journal(self.path, "f" * 64, self.key)
        self.assertEqual(saved["completed"], ["prerequisites", "publish-api", "dormant"])
        self.assertNotIn("attempting", saved)
        self.assertNotIn("failure", saved)
        self.assertTrue(saved["r9FinalGrantAttempted"])

    def test_ambiguous_attempt_permits_readback_only(self):
        self.state["r9FinalGrantAttempted"] = True
        self.live.side_effect = ValueError("r9_operator_grant_state")
        with self.assertRaises(ValueError):
            self.complete()
        self.install.assert_not_called()
        self.assertNotIn("dormant", self.state["completed"])
        self.live.side_effect = lambda *a, granted=False: self.events.append(("preflight", granted))
        self.complete()
        self.install.assert_not_called()
        self.assertEqual(self.events, [("preflight", True)])
        self.assertIn("dormant", self.state["completed"])

    def test_changed_failure_or_completed_stage_denies_before_any_call(self):
        for field, value in [
            ("failure", {"errorCode": "AccessDenied", "operation": "iam.put_role_policy"}),
            ("attempting", None),
            ("completed", ["prerequisites", "publish-api", "dormant"]),
        ]:
            self.state = r8_state()
            self.state[field] = value
            with self.assertRaises(ValueError):
                self.complete()
        self.live.assert_not_called()
        self.install.assert_not_called()


class LivePreflightTests(unittest.TestCase):
    """Real DiagnosticSession allowlist and launcher helpers over synthetic transports."""

    def setUp(self):
        self.manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        self.sdk = boto3.Session(
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        self.clients = {
            s: Mock(name=s) for s in ["cloudformation", "ecs", "sesv2", "iam", "lambda"]
        }
        self.addCleanup(patch.stopall)
        patch.object(self.sdk, "client", side_effect=lambda s, **kw: self.clients[s]).start()
        diag.set_stage("recovery")
        self.addCleanup(diag.set_stage, "offline")
        self.session = diag.DiagnosticSession(self.sdk)
        self.validated = patch.object(d, "validate_policies").start()
        patch.object(d, "dormant_pending", return_value=[]).start()
        patch.object(d, "pipeline").start()
        self.clients["cloudformation"].list_stack_resources.return_value = {
            "StackResourceSummaries": [
                {"LogicalResourceId": "ApiTask", "PhysicalResourceId": r9.TASK}
            ]
        }
        self.clients["ecs"].describe_task_definition.return_value = {
            "taskDefinition": {
                "taskDefinitionArn": r9.TASK,
                "status": "ACTIVE",
                "containerDefinitions": [{"image": "repository@" + c.IMAGE}],
            }
        }
        self.clients["ecs"].describe_services.return_value = {
            "services": [{"taskDefinition": self.manifest["rollback"]["apiTaskArn"]}],
            "failures": [],
        }
        self.clients["sesv2"].get_configuration_set.return_value = {
            "SendingOptions": {"SendingEnabled": False}
        }
        existing = self.manifest["prerequisites"]["existingOperatorPolicies"]
        self.docs = {n: {"synthetic": n} for n in existing}
        # Synthetic inline documents with their exact baseline hashes.
        existing.update({n: c.sha(c.canonical(doc)) for n, doc in self.docs.items()})
        iam = self.clients["iam"]
        iam.list_role_policies.return_value = {
            "PolicyNames": [*existing, d.POLICY],
            "IsTruncated": False,
        }
        iam.list_attached_role_policies.return_value = {
            "AttachedPolicies": [],
            "IsTruncated": False,
        }
        self.installed = d.policy(self.manifest, SENDER)
        iam.get_role_policy.side_effect = lambda RoleName, PolicyName: {
            "PolicyDocument": self.docs.get(PolicyName, self.installed)
        }
        self.state = r8_state()

    def run_preflight(self, granted=False):
        r9.live_preflight(self.session, None, self.manifest, self.state, SENDER, granted=granted)

    def test_exact_checkpoint_passes_and_validates_task_specific_policies(self):
        self.run_preflight()
        self.validated.assert_called_once_with(self.session, None, self.manifest, SENDER, r9.TASK)
        self.clients["iam"].put_role_policy.assert_not_called()
        with self.assertRaises(ValueError):
            self.run_preflight(granted=True)
        self.installed = r9.grant(self.manifest, SENDER)
        self.run_preflight(granted=True)
        with self.assertRaises(ValueError):
            self.run_preflight()

    def test_moved_service_enabled_sending_or_extra_policy_denies(self):
        for client, method, value in [
            ("ecs", "describe_services", {"services": [{"taskDefinition": r9.TASK}]}),
            ("sesv2", "get_configuration_set", {"SendingOptions": {"SendingEnabled": True}}),
            (
                "iam",
                "list_role_policies",
                {"PolicyNames": [d.POLICY, "Extra"], "IsTruncated": False},
            ),
            (
                "cloudformation",
                "list_stack_resources",
                {
                    "StackResourceSummaries": [
                        {"LogicalResourceId": "ApiTask", "PhysicalResourceId": "x"}
                    ]
                },
            ),
        ]:
            original = getattr(self.clients[client], method).return_value
            getattr(self.clients[client], method).return_value = value
            with self.assertRaises(ValueError):
                self.run_preflight()
            getattr(self.clients[client], method).return_value = original
        self.run_preflight()

    def test_old_bool_grant_installed_is_not_accepted_as_complete(self):
        with patch.object(d, "PHASE4", Path(tempfile.mkdtemp())):
            (d.PHASE4 / "operator.policy.template.json").write_bytes(
                c.canonical(old_template()) + b"\n"
            )
            self.installed = d.policy(self.manifest, SENDER, r9.TASK)
        with self.assertRaises(ValueError):
            self.run_preflight(granted=True)


class LauncherTests(unittest.TestCase):
    def test_stage_launchers_reach_r9_binding_and_dormant_stage_cannot_rerun(self):
        import phase4_reconcile_r3 as r3

        manifest = {"amendmentR4": {}, "amendmentR7": {}, "amendmentR9": r9.AMENDMENT}
        with patch.object(r9, "require_reconciled") as target:
            r3.require_reconciled(manifest, Path("synthetic"), {}, {})
        target.assert_called_once_with(manifest, Path("synthetic"), {}, {})
        with self.assertRaises(ValueError):
            d.begin_stage(r8_state(), "dormant")

    def test_r9_entrypoint_refuses_later_manifest_and_old_r8_approval_cannot_drive(self):
        import subprocess
        import sys

        result = subprocess.run(
            [sys.executable, str(c.DIRECTORY / "phase4_reconcile_r9.py")],
            capture_output=True,
            text=True,
            cwd=c.ROOT,
        )
        # R10 supersedes R9: the R9 entrypoint must not run against the R10 manifest.
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertFalse(json.loads(result.stdout)["completed"])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(r9.OLD_APPROVAL, handle)
        with self.assertRaises(ValueError):
            c.approval(c.DIRECTORY / "phase4/operation.json", Path(handle.name))


if __name__ == "__main__":
    unittest.main()
