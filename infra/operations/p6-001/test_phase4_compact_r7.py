"""Focused R7 policy equivalence, quotas and failed-write recovery tests."""

import copy
import json
import unittest
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_deploy as d
import phase4_reconcile_r7 as r7
import test_phase4_consolidated_r6 as prior


class PolicyTests(unittest.TestCase):
    def test_compaction_preserves_each_effect_resource_condition_action_tuple(self):
        old = json.loads(
            r7.r6.old_blob(r7.r6.r4.PREFIX + "phase4/hosted-execution-boundary.policy.json")
        )
        # Historical helper is R5; use the exact R6 approved head for this comparison.
        import subprocess

        old = json.loads(
            subprocess.run(
                [
                    "git",
                    "show",
                    r7.OLD_HEAD
                    + ":"
                    + r7.r6.r4.PREFIX
                    + "phase4/hosted-execution-boundary.policy.json",
                ],
                cwd=c.ROOT,
                capture_output=True,
                check=True,
            ).stdout
        )
        actual = json.loads(
            (c.DIRECTORY / "phase4/hosted-execution-boundary.policy.json").read_bytes()
        )
        self.assertEqual(actual, r7.compact(old))

        def permissions(doc):
            return {
                (c.canonical({k: v for k, v in s.items() if k not in {"Sid", "Action"}}), a)
                for s in doc["Statement"]
                for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])
            }

        self.assertEqual(permissions(old), permissions(actual))
        self.assertEqual(len(c.canonical(actual)), 5841)
        self.assertTrue(all("Sid" not in s for s in actual["Statement"]))

    def test_frozen_revision_and_unchanged_read_policy_are_bound(self):
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        r7.verify_revision(manifest)
        bad = copy.deepcopy(manifest)
        bad["filesSha256"][r7.r6.r4.PREFIX + "phase4/hosted-execution-read.policy.json"] = "0" * 64
        with self.assertRaises(ValueError):
            r7.verify_revision(bad)

    def test_different_deny_condition_resource_never_merge(self):
        doc = {
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": e, "Action": "synthetic:A", "Resource": r, "Condition": v}
                for e, r, v in [
                    ("Allow", "*", {}),
                    ("Deny", "*", {}),
                    ("Allow", "exact", {}),
                    ("Allow", "*", {"StringEquals": {"synthetic": "value"}}),
                ]
            ],
        }
        self.assertEqual(len(r7.compact(doc)["Statement"]), 4)

    def test_size_capacity_pagination_and_inline_aggregate_deny_before_writes(self):
        read = Mock()
        iam = read.client.return_value
        iam.list_policy_versions.return_value = {
            "Versions": [{"VersionId": str(i)} for i in range(4)],
            "IsTruncated": False,
        }
        iam.list_role_policies.return_value = {"PolicyNames": [], "IsTruncated": False}
        m = {"prerequisites": {"hostedBoundaryArn": "synthetic"}}
        r7.write_preflight(read, None, m, {})
        with patch.object(r7, "canonical", return_value=b"x" * 6145), self.assertRaises(ValueError):
            r7.write_preflight(read, None, m, {})
        for versions in [[], [{}] * 5]:
            iam.list_policy_versions.return_value = {"Versions": versions, "IsTruncated": False}
            with self.assertRaises(ValueError):
                r7.write_preflight(read, None, m, {})
        iam.list_policy_versions.return_value = {"Versions": [{}], "IsTruncated": True}
        with self.assertRaises(ValueError):
            r7.write_preflight(read, None, m, {})
        iam.list_role_policies.return_value = {"PolicyNames": ["Other"], "IsTruncated": False}
        iam.get_role_policy.return_value = {"PolicyDocument": {"synthetic": "x" * 11000}}
        with self.assertRaises(ValueError):
            r7.write_preflight(read, None, m, {"logsBoundaryAttempted": True})
        iam.create_policy_version.assert_not_called()
        iam.put_role_policy.assert_not_called()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = prior.RecoveryTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.tools = self.base.tools
        self.password = self.base.password
        state = self.base.recover()
        state["logsPermissionStarted"] = True
        state["logsBoundaryAttempted"] = True
        state["failure"] = {"errorCode": "LimitExceeded", "operation": "iam.create_policy_version"}
        self.source = self.tools / r7.r6.NEW_STATE
        d.save(self.source, state, r7.r6.r4.r1.journal_key(self.password, "f" * 64))
        (self.tools / "phase4-approval-r6.json").write_bytes(c.canonical(r7.OLD_APPROVAL) + b"\n")
        self.addCleanup(patch.stopall)
        patch.object(r7, "ROOT", self.tools.parents[1]).start()
        patch.object(r7, "OLD_HASH", "f" * 64).start()
        patch.object(r7, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()
        patch.object(r7, "previous_manifest", return_value={}).start()
        patch.object(r7.r6, "require_reconciled").start()
        self.record = {"reference": r7.REFERENCE, "approvedHead": "a" * 40}

    def recover(self, check=lambda s: None):
        return r7.reconcile(self.tools, self.password, "e" * 64, self.record, check)

    def test_only_failed_write_flags_reauthorized_in_new_authenticated_state(self):
        before = {p: p.read_bytes() for p in self.tools.glob("*.json")}
        state = self.recover()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertFalse(state["logsBoundaryAttempted"])
        self.assertFalse(state["logsPermissionStarted"])
        self.assertTrue(
            state["reconciliationR7"]["previousJournal"]["state"]["logsBoundaryAttempted"]
        )
        self.assertEqual(state["dormantApplied"], r7.r6.APPLIED)
        self.assertEqual(state["publicationAttempts"], 2)
        self.assertEqual(
            d.journal(
                self.tools / r7.NEW_STATE,
                "e" * 64,
                r7.r6.r4.r1.journal_key(self.password, "e" * 64),
            ),
            state,
        )
        r7.require_reconciled(
            {"amendmentR7": r7.AMENDMENT}, self.tools / r7.NEW_STATE, state, self.record
        )
        with self.assertRaises(ValueError):
            self.recover()

    def test_failed_guard_changed_source_or_wrong_approval_denies(self):
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        self.assertFalse((self.tools / r7.NEW_STATE).exists())
        self.record["reference"] = r7.r6.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r7.REFERENCE
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.source.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r7.NEW_STATE).exists())


if __name__ == "__main__":
    unittest.main()
