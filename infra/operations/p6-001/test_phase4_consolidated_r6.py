"""Focused R6 integrity, recovery and permission regressions."""

import copy
import json
import unittest
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_deploy as d
import phase4_reconcile_r6 as r6
import test_phase4_versions_r5 as prior


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = prior.RecoveryTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.tools = self.base.tools
        self.password = self.base.base.base.base.password
        state = self.base.recover()
        state["attempting"] = "dormant"
        state["dormantApplied"] = r6.APPLIED
        state["bootstrapPermissionApplied"] = True
        self.old_digest = self.base.base.digest
        self.source = self.tools / r6.r5.NEW_STATE
        d.save(self.source, state, r6.r4.r1.journal_key(self.password, self.old_digest))
        self.record = {"reference": r6.REFERENCE, "approvedHead": "e" * 40}
        (self.tools / "phase4-approval-r5.json").write_bytes(c.canonical(r6.OLD_APPROVAL) + b"\n")
        self.addCleanup(patch.stopall)
        patch.object(r6, "ROOT", self.tools.parents[1]).start()
        patch.object(r6, "OLD_HASH", self.old_digest).start()
        patch.object(r6, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()
        patch.object(r6, "previous_manifest", return_value={}).start()
        patch.object(r6.r4, "require_reconciled").start()

    def recover(self, check=lambda s: None):
        return r6.reconcile(self.tools, self.password, "f" * 64, self.record, check)

    def test_exclusive_authenticated_recovery_preserves_history_progress_and_budget(self):
        paths = list(self.tools.glob("*.json"))
        before = {p: p.read_bytes() for p in paths}
        state = self.recover()
        self.assertEqual({p: p.read_bytes() for p in paths}, before)
        self.assertEqual(state["dormantApplied"], r6.APPLIED)
        self.assertEqual(state["publicationAttempts"], 2)
        self.assertNotIn("attempting", state)
        self.assertEqual(
            d.journal(
                self.tools / r6.NEW_STATE, "f" * 64, r6.r4.r1.journal_key(self.password, "f" * 64)
            ),
            state,
        )
        with self.assertRaises(ValueError):
            self.recover()

    def test_changed_source_approval_or_failed_check_creates_nothing(self):
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        self.assertFalse((self.tools / r6.NEW_STATE).exists())
        self.record["reference"] = r6.r5.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r6.REFERENCE
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.source.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r6.NEW_STATE).exists())

    def test_signed_progress_guard_rejects_wrong_history_path_and_budget(self):
        state = self.recover()
        manifest = {"amendmentR6": r6.AMENDMENT}
        r6.require_reconciled(manifest, self.tools / r6.NEW_STATE, state, self.record)
        for change in [
            {"publicationAttempts": 0},
            {"reconciliationR6": {}},
            {"reconciliationR3": {}},
        ]:
            bad = copy.deepcopy(state)
            bad.update(change)
            with self.assertRaises(ValueError):
                r6.require_reconciled(manifest, self.tools / r6.NEW_STATE, bad, self.record)
        with self.assertRaises(ValueError):
            r6.require_reconciled(manifest, self.source, state, self.record)

    def test_permission_flags_prevent_duplicate_mutations_and_bad_stage_denies(self):
        manifest = {"prerequisites": {"hostedBoundaryArn": "synthetic"}}
        state = {
            "completed": ["prerequisites", "publish-api"],
            "dormantApplied": r6.APPLIED,
            "logsPermissionStarted": True,
            "logsBoundaryAttempted": True,
            "logsIdentityAttempted": True,
        }
        read = Mock()
        iam = read.client.return_value
        iam.get_policy.return_value = {"Policy": {"DefaultVersionId": "synthetic"}}
        iam.get_policy_version.return_value = {
            "PolicyVersion": {
                "Document": json.loads(
                    (c.DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes()
                )
            }
        }
        iam.get_role_policy.return_value = {
            "PolicyDocument": json.loads(
                (c.DIRECTORY / "phase4/hosted-execution-read.policy.json").read_bytes()
            )
        }
        with patch.object(r6, "live_preflight"), patch.object(d, "save"):
            r6.apply_permission(read, None, manifest, state, None, b"synthetic")
        iam.create_policy_version.assert_not_called()
        iam.put_role_policy.assert_not_called()
        self.assertTrue(state["logsPermissionApplied"])
        state["attempting"] = "dormant"
        read.reset_mock()
        with self.assertRaises(ValueError):
            r6.apply_permission(read, None, manifest, state, None, b"synthetic")
        read.client.assert_not_called()


class ScopeTests(unittest.TestCase):
    def test_only_exact_provider_permissions_added_and_regional_deregister(self):
        for name in ["hosted-execution-read.policy.json", "hosted-execution-boundary.policy.json"]:
            relative = r6.r4.PREFIX + "phase4/" + name
            before = json.loads(r6.old_blob(relative))
            after = json.loads((c.DIRECTORY / "phase4" / name).read_bytes())
            expected = {**before, "Statement": before["Statement"] + r6.LOGS}
            if name == "hosted-execution-boundary.policy.json":
                from phase4_reconcile_r7 import compact

                expected = compact(expected)
            self.assertEqual(after, expected)
            self.assertEqual(r6.LOGS[-1]["Action"], "ecs:DeregisterTaskDefinition")
            self.assertEqual(r6.LOGS[-1]["Resource"], "*")
            self.assertTrue(
                all(
                    s["Condition"]["StringEquals"]["aws:RequestedRegion"] == "us-east-1"
                    for s in r6.LOGS
                )
            )

    def test_manifest_rejects_changed_release_artifacts_budgets_or_unaffected_bytes(self):
        old = r6.previous_manifest()
        m = copy.deepcopy(old)
        m["amendmentR6"] = r6.AMENDMENT
        m["filesSha256"].update({r6.r4.PREFIX + n: "0" * 64 for n in r6.ADDED})
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            historical = Path(directory)
            (historical / "phase4").mkdir()
            for name in [
                "hosted-execution-read.policy.json",
                "hosted-execution-boundary.policy.json",
            ]:
                import subprocess

                raw = subprocess.run(
                    [
                        "git",
                        "show",
                        "92abc5aaa56d0ce47ac4d70bb9cb565b7598eee8:"
                        + r6.r4.PREFIX
                        + "phase4/"
                        + name,
                    ],
                    cwd=c.ROOT,
                    capture_output=True,
                    check=True,
                ).stdout
                (historical / "phase4" / name).write_bytes(raw)
            with (
                patch.object(r6, "DIRECTORY", historical),
                patch.object(r6, "previous_manifest", return_value=old),
            ):
                self.check_historical_manifest(m)

    def check_historical_manifest(self, m):
        r6.verify_revision(m)
        for key in ["artifacts", "rollback", "privateTasks"]:
            bad = copy.deepcopy(m)
            bad[key] = {}
            with self.assertRaises(ValueError):
                r6.verify_revision(bad)
        bad = copy.deepcopy(m)
        bad["filesSha256"][r6.r4.PREFIX + "phase4/operator.policy.template.json"] = "1" * 64
        with self.assertRaises(ValueError):
            r6.verify_revision(bad)

    def test_private_task_matches_frozen_candidate_and_retention_is_explicit(self):
        template = json.loads(
            (c.DIRECTORY / "phase4/HostedRuntime.candidate.template.json").read_bytes()
        )
        task = template["Resources"]["ApiTask"]
        self.assertEqual(str(task["Properties"]["Cpu"]), "512")
        self.assertEqual(str(task["Properties"]["Memory"]), "1024")
        self.assertNotIn("DeletionPolicy", task)
        self.assertEqual(task["UpdateReplacePolicy"], "Retain")
        source = (c.DIRECTORY / "phase4_launch.py").read_text()
        self.assertIn('task["cpu"] == "512"', source)
        self.assertIn('task["memory"] == "1024"', source)
        self.assertIn("RetainExceptOnCreate=False", (c.DIRECTORY / "phase4_deploy.py").read_text())


if __name__ == "__main__":
    unittest.main()
