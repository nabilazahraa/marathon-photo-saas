"""Focused bootstrap permission, partial-dormant recovery and no-replay checks."""

import copy
import json
import unittest
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_deploy as deploy
import phase4_reconcile_r3 as r3
import phase4_reconcile_r4 as r4
import test_phase4_release_r3 as previous


class PermissionTests(unittest.TestCase):
    def test_amendment_rejects_changed_release_artifacts_and_unaffected_files(self):
        old = r4.previous_manifest()
        manifest = copy.deepcopy(old)
        manifest["amendmentR4"] = r4.AMENDMENT
        manifest["filesSha256"].update({r4.PREFIX + n: "d" * 64 for n in r4.ADDED})
        # R4's exact template rule is checked against the pre-R9 template bytes from Git.
        import tempfile
        from pathlib import Path

        from phase4_reconcile_r9 import PREFIX, TEMPLATE, blob

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        historical = Path(scratch.name)
        (historical / "phase4").mkdir()
        (historical / TEMPLATE).write_bytes(blob(PREFIX + TEMPLATE))
        with (
            patch.object(r4, "previous_manifest", return_value=old),
            patch.object(r4, "DIRECTORY", historical),
        ):
            r4.verify_revision(manifest)
            for key in ["applicationSourceSha", "artifacts", "privateTasks", "rollback"]:
                changed = copy.deepcopy(manifest)
                changed[key] = None
                with self.assertRaises(ValueError):
                    r4.verify_revision(changed)
            changed = copy.deepcopy(manifest)
            changed["filesSha256"][r4.PREFIX + "phase4/HostedRuntime.candidate.template.json"] = (
                "e" * 64
            )
            with self.assertRaises(ValueError):
                r4.verify_revision(changed)

    def test_only_exact_parameter_read_is_added(self):
        before = json.loads(r4.old_blob(r4.PREFIX + "phase4/operator.policy.template.json"))
        after = json.loads((deploy.PHASE4 / "operator.policy.template.json").read_bytes())
        expected = copy.deepcopy(before)
        expected["Statement"].insert(1, r4.SSM_STATEMENT)
        # R9 later moved only the ECS Exec key from Bool to StringEquals.
        from phase4_reconcile_r9 import correct

        self.assertEqual(after, correct(expected))
        self.assertEqual(r4.SSM_STATEMENT["Action"], "ssm:GetParameters")
        self.assertEqual(
            r4.SSM_STATEMENT["Resource"],
            "arn:aws:ssm:us-east-1:089296488629:parameter/cdk-bootstrap/hnb659fds/version",
        )
        self.assertNotIn("*", r4.SSM_STATEMENT["Resource"])
        resolved = deploy.policy({}, "sender@example.invalid")
        self.assertIn(r4.SSM_STATEMENT, resolved["Statement"])
        self.assertFalse(any(s["Sid"] == "PrivateTaskRun" for s in resolved["Statement"]))

    def test_permission_write_is_single_exact_document_and_preserves_budgets(self):
        state = {
            "completed": ["prerequisites", "publish-api"],
            "dormantApplied": r4.APPLIED,
            "publicationAttempts": 2,
            "privateRuns": 0,
        }
        before = copy.deepcopy(state)
        read = Mock()
        with (
            patch.object(r4, "installed_baseline") as baseline,
            patch.object(r4, "verify_permission") as verified,
            patch.object(deploy, "validate_policies") as validation,
            patch.object(deploy, "save") as saved,
        ):
            r4.apply_permission(
                read,
                None,
                {"prerequisites": {"existingOperatorPolicies": {}}},
                state,
                None,
                b"synthetic",
                "sender@example.invalid",
            )
            baseline.assert_called_once()
            validation.assert_called_once()
            verified.assert_called_once()
            self.assertEqual(saved.call_count, 2)
        self.assertEqual(read.client.return_value.put_role_policy.call_count, 1)
        args = read.client.return_value.put_role_policy.call_args.kwargs
        self.assertEqual(args["RoleName"], "MarathonPhotoDevDeploymentOperator")
        self.assertEqual(args["PolicyName"], "P6Phase4Release")
        self.assertEqual(
            json.loads(args["PolicyDocument"]), deploy.policy({}, "sender@example.invalid")
        )
        self.assertTrue(state["bootstrapPermissionApplied"])
        for k, v in before.items():
            self.assertEqual(state[k], v)

    def test_lost_policy_ack_allows_only_readback_never_resubmission(self):
        state = {"completed": ["prerequisites", "publish-api"], "dormantApplied": r4.APPLIED}
        read = Mock()
        read.client.return_value.put_role_policy.side_effect = RuntimeError("synthetic-lost-ack")
        with (
            patch.object(r4, "installed_baseline"),
            patch.object(deploy, "validate_policies"),
            patch.object(deploy, "save"),
            self.assertRaises(RuntimeError),
        ):
            r4.apply_permission(
                read,
                None,
                {"prerequisites": {"existingOperatorPolicies": {}}},
                state,
                None,
                b"synthetic",
                "sender@example.invalid",
            )
        self.assertTrue(state["bootstrapPermissionAttempted"])
        self.assertNotIn("bootstrapPermissionApplied", state)
        read.reset_mock()
        with patch.object(r4, "verify_permission"), patch.object(deploy, "save"):
            r4.apply_permission(
                read,
                None,
                {"prerequisites": {"existingOperatorPolicies": {}}},
                state,
                None,
                b"synthetic",
                "sender@example.invalid",
            )
        read.client.return_value.put_role_policy.assert_not_called()
        self.assertTrue(state["bootstrapPermissionApplied"])
        with (
            patch.object(r4, "verify_permission", side_effect=ValueError("mismatch")),
            patch.object(deploy, "save"),
            self.assertRaises(ValueError),
        ):
            r4.apply_permission(
                read,
                None,
                {"prerequisites": {"existingOperatorPolicies": {}}},
                state,
                None,
                b"synthetic",
                "sender@example.invalid",
            )
        read.client.return_value.put_role_policy.assert_not_called()

    def test_rollback_restriction_or_wrong_progress_denies_permission_write(self):
        for update in [
            {"attempting": "dormant"},
            {"completed": ["prerequisites"]},
            {"recoveryRestriction": "rollback-only"},
            {"dormantApplied": []},
        ]:
            state = {
                "completed": ["prerequisites", "publish-api"],
                "dormantApplied": r4.APPLIED,
                **update,
            }
            read = Mock()
            with self.assertRaises(ValueError):
                r4.apply_permission(
                    read,
                    None,
                    {"prerequisites": {"existingOperatorPolicies": {}}},
                    state,
                    None,
                    b"synthetic",
                    "sender@example.invalid",
                )
            read.client.assert_not_called()

    def test_aggregate_policy_quota_or_changed_original_policy_stops_before_write(self):
        for document, digest in [({"synthetic": "x" * 11000}, None), ({"synthetic": 1}, "0" * 64)]:
            state = {"completed": ["prerequisites", "publish-api"], "dormantApplied": r4.APPLIED}
            read = Mock()
            read.client.return_value.get_role_policy.return_value = {"PolicyDocument": document}
            manifest = {
                "prerequisites": {
                    "existingOperatorPolicies": {"original": digest or c.sha(c.canonical(document))}
                }
            }
            with (
                patch.object(r4, "installed_baseline"),
                patch.object(deploy, "validate_policies"),
                patch.object(deploy, "save") as saved,
                self.assertRaises(ValueError),
            ):
                r4.apply_permission(
                    read, None, manifest, state, None, b"synthetic", "sender@example.invalid"
                )
            saved.assert_not_called()
            read.client.return_value.put_role_policy.assert_not_called()


class DormantTests(unittest.TestCase):
    def fixture(self):
        manifest = {"stacks": {n: {"id": n, "roleArn": None} for n in deploy.DORMANT_STACKS}}
        client = Mock()
        client.describe_stacks.return_value = {
            "Stacks": [
                {
                    "StackStatus": "UPDATE_COMPLETE",
                    "Parameters": [{"ParameterKey": "SenderAddress", "ParameterValue": "****"}],
                }
            ]
        }
        return manifest, client

    def test_completed_stack_readback_skips_both_and_resumes_hosted_security(self):
        manifest, client = self.fixture()
        with patch.object(deploy, "candidate_applied", return_value=True) as applied:
            pending = deploy.dormant_pending(
                client, manifest, {"dormantApplied": r4.APPLIED}, "sender@example.invalid"
            )
        self.assertEqual(pending, ["HostedSecurity", "Ses", "HostedRuntime", "HostedWebSessions"])
        self.assertEqual(applied.call_count, 2)
        client.create_change_set.assert_not_called()
        client.execute_change_set.assert_not_called()

    def test_changed_status_template_role_parameter_or_prefix_stops(self):
        for update in [
            {"StackStatus": "UPDATE_IN_PROGRESS"},
            {"RoleARN": "unexpected"},
            {"Parameters": []},
        ]:
            manifest, client = self.fixture()
            client.describe_stacks.return_value["Stacks"][0].update(update)
            with (
                patch.object(deploy, "candidate_applied", return_value=True),
                self.assertRaises(ValueError),
            ):
                deploy.dormant_pending(
                    client, manifest, {"dormantApplied": r4.APPLIED}, "synthetic"
                )
        manifest, client = self.fixture()
        with (
            patch.object(deploy, "candidate_applied", return_value=False),
            self.assertRaises(ValueError),
        ):
            deploy.dormant_pending(client, manifest, {"dormantApplied": r4.APPLIED}, "synthetic")
        for bad in [["Application"], r4.APPLIED * 2, "SecurityFoundation"]:
            with self.assertRaises(ValueError):
                deploy.dormant_pending(client, manifest, {"dormantApplied": bad}, "synthetic")

    def test_completed_ecr_image_and_all_blobs_are_required(self):
        for publication in [
            {"identicalTagPresent": False, "verifiedAvailableBlobs": 17, "totalBlobs": 17},
            {"identicalTagPresent": True, "verifiedAvailableBlobs": 16, "totalBlobs": 17},
        ]:
            with (
                patch.object(
                    deploy,
                    "sender_settings",
                    return_value={"MARATHON_EMAIL_SENDER_ADDRESS": "sender@example.invalid"},
                ),
                patch.object(r4, "installed_baseline"),
                patch.object(r4.r1, "live_preflights"),
                patch.object(deploy, "dormant_pending"),
                patch.object(r3, "publication_preflight", return_value=publication),
                self.assertRaisesRegex(ValueError, "completed_publication_changed"),
            ):
                r4.live_preflight(Mock(), None, {}, None)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = previous.RecoveryTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        state = self.base.recover()
        state.update(
            completed=["prerequisites", "publish-api"],
            attempting="dormant",
            dormantApplied=list(r4.APPLIED),
            publicationAttempts=2,
        )
        self.raw = self.base.base.sign(state, self.base.digest)
        self.base.target.write_bytes(self.raw)
        self.tools = self.base.target.parent
        patch.object(r4, "ROOT", self.base.base.root).start()
        patch.object(r4, "OLD_HASH", self.base.digest).start()
        patch.object(r4, "OLD_JOURNAL", c.sha(self.raw)).start()
        patch.object(r4, "OLD_APPROVAL", self.base.record).start()
        self.record = {"reference": r4.REFERENCE, "approvedHead": "b" * 40}
        self.digest = "c" * 64
        self.target = self.tools / r4.NEW_STATE
        self.paths = [
            self.tools / n
            for n in ["phase4-execution-state.json", r4.r1.NEW_STATE, r3.r2.NEW_STATE, r3.NEW_STATE]
        ]

    def recover(self, check=lambda: None):
        return r4.reconcile(self.tools, self.base.base.password, self.digest, self.record, check)

    def test_four_journals_progress_and_budgets_preserved_in_new_authenticated_state(self):
        before = [p.read_bytes() for p in self.paths]
        state = self.recover()
        self.assertEqual([p.read_bytes() for p in self.paths], before)
        self.assertEqual(state["completed"], ["prerequisites", "publish-api"])
        self.assertEqual(state["dormantApplied"], r4.APPLIED)
        self.assertEqual(state["publicationAttempts"], 2)
        self.assertNotIn("attempting", state)
        self.assertEqual(state["reconciliationR4"]["previousJournal"], json.loads(self.raw))
        self.assertEqual(
            deploy.journal(
                self.target, self.digest, r4.r1.journal_key(self.base.base.password, self.digest)
            ),
            state,
        )
        r4.require_reconciled({"amendmentR4": r4.AMENDMENT}, self.target, state, self.record)
        with self.assertRaises(ValueError):
            self.recover()

    def test_old_approval_failed_preflight_and_source_race_cannot_create_recovery(self):
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.recover(Mock(side_effect=ValueError("blocked")))
        self.assertFalse(self.target.exists())
        with self.assertRaisesRegex(ValueError, "changed_during"):
            self.recover(lambda: self.paths[0].write_bytes(b"synthetic-changed"))
        self.assertFalse(self.target.exists())
        self.record["reference"] = r4.OLD_APPROVAL["reference"]
        with self.assertRaises(ValueError):
            self.recover()

    def test_bad_mac_altered_progress_and_broken_history_are_denied(self):
        state = json.loads(self.raw)["state"]
        for change in [
            {"completed": []},
            {"privateRuns": 1},
            {"publicationAttempts": 0},
            {"dormantApplied": ["SecurityFoundation"]},
            {"otpChallengeRequested": True},
        ]:
            raw = self.base.base.sign({**state, **change}, self.base.digest)
            self.base.target.write_bytes(raw)
            with patch.object(r4, "OLD_JOURNAL", c.sha(raw)), self.assertRaises(ValueError):
                self.recover()
        bad = json.loads(self.raw)
        bad["mac"] = "0" * 64
        raw = c.canonical(bad) + b"\n"
        self.base.target.write_bytes(raw)
        with patch.object(r4, "OLD_JOURNAL", c.sha(raw)), self.assertRaises(ValueError):
            self.recover()
        self.base.target.write_bytes(self.raw)
        self.paths[2].write_bytes(b"synthetic-changed")
        with self.assertRaises(ValueError):
            self.recover()

    def test_changed_provenance_approval_path_or_budget_is_denied(self):
        state = self.recover()
        manifest = {"amendmentR4": r4.AMENDMENT}
        for change in [
            {"publicationAttempts": 0},
            {"reconciliationR3": {}},
            {"reconciliationR4": {}},
            {"reconciliationR2": {}},
        ]:
            with self.assertRaises(ValueError):
                r4.require_reconciled(manifest, self.target, {**state, **change}, self.record)
        with self.assertRaises(ValueError):
            r4.require_reconciled(manifest, self.base.target, state, self.record)
        with self.assertRaises(ValueError):
            r4.require_reconciled(
                manifest, self.target, state, {**self.record, "approvedHead": "d" * 40}
            )


if __name__ == "__main__":
    unittest.main()
