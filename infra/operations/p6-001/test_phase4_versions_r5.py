"""Exact observed version transition and approval-preserving recovery regressions."""

import copy
import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_deploy as deploy
import phase4_reconcile_r4 as r4
import phase4_reconcile_r5 as r5
import test_phase4_bootstrap_r4 as previous


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.retained, self.current = {"synthetic": "old"}, {"synthetic": "candidate"}
        self.old_hash = c.sha(c.canonical(self.retained))
        self.addCleanup(patch.stopall)
        patch.object(r5, "RETAINED_HASH", self.old_hash).start()
        patch.object(r5, "CURRENT_HASH", c.sha(c.canonical(self.current))).start()
        self.meta = {"DefaultVersionId": "v4"}
        self.versions = [
            {
                "VersionId": "v4",
                "IsDefaultVersion": True,
                "CreateDate": datetime(2026, 12, 8, 17, 3, 30, tzinfo=UTC),
            },
            {"VersionId": "v3", "IsDefaultVersion": False},
        ]

    def verify(self, **updates):
        args = {
            "arn": r5.ARN,
            "meta": self.meta,
            "versions": self.versions,
            "retained": self.retained,
            "old_hash": self.old_hash,
            "current": self.current,
            "candidate": self.current,
            **updates,
        }
        r5.verify_runtime_transition(**args)

    def test_exact_transition_with_candidate_and_retained_integrity_passes(self):
        self.verify()
        self.verify(versions=list(reversed(self.versions)))

    def test_wrong_policy_document_default_or_version_inventory_is_denied(self):
        variants = [
            {"arn": r5.ARN + "Other"},
            {"meta": {"DefaultVersionId": "v3"}},
            {"versions": self.versions + [{"VersionId": "v2", "IsDefaultVersion": False}]},
            {"versions": self.versions[:1]},
            {"versions": [self.versions[0]] * 2},
            {"retained": {"synthetic": "changed"}},
            {"current": {"synthetic": "changed"}},
            {"candidate": {"synthetic": "changed"}},
            {"old_hash": "0" * 64},
        ]
        for key, value in [
            ("IsDefaultVersion", False),
            ("CreateDate", datetime(2026, 12, 8, 17, 3, 31, tzinfo=UTC)),
        ]:
            versions = copy.deepcopy(self.versions)
            versions[0][key] = value
            variants.append({"versions": versions})
        for variant in variants:
            with self.subTest(variant=list(variant)), self.assertRaises(ValueError):
                self.verify(**variant)

    def test_scope_rejects_policy_artifact_template_or_budget_changes(self):
        old = r5.previous_manifest()
        manifest = copy.deepcopy(old)
        manifest["amendmentR5"] = r5.AMENDMENT
        manifest["filesSha256"].update({r4.PREFIX + n: "d" * 64 for n in r5.ADDED})
        with patch.object(r5, "previous_manifest", return_value=old):
            r5.verify_revision(manifest)
            for key in ["artifacts", "privateTasks", "amendmentR4"]:
                bad = copy.deepcopy(manifest)
                bad[key] = None
                with self.assertRaises(ValueError):
                    r5.verify_revision(bad)
            for name in [
                "operator.policy.template.json",
                "SecurityFoundation.candidate.template.json",
            ]:
                bad = copy.deepcopy(manifest)
                bad["filesSha256"][r4.PREFIX + "phase4/" + name] = "0" * 64
                with self.assertRaises(ValueError):
                    r5.verify_revision(bad)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = previous.RecoveryTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.tools = self.base.tools
        self.approval = self.tools / "phase4-approval-r4.json"
        self.approval.write_bytes(c.canonical(r5.OLD_APPROVAL) + b"\n")
        self.approval_raw = self.approval.read_bytes()
        patch.object(r5, "OLD_APPROVAL_HASH", c.sha(self.approval_raw)).start()
        self.record = {"reference": r5.REFERENCE, "approvedHead": "f" * 40}
        self.target = self.tools / r5.NEW_STATE

    def recover(self, check=lambda: None):
        return r5.reconcile(
            self.tools,
            self.approval,
            self.base.base.base.password,
            self.base.digest,
            self.record,
            check,
        )

    def test_new_signed_state_preserves_four_journals_r4_approval_and_all_progress(self):
        before = [p.read_bytes() for p in self.base.paths]
        state = self.recover()
        self.assertEqual([p.read_bytes() for p in self.base.paths], before)
        self.assertEqual(self.approval.read_bytes(), self.approval_raw)
        self.assertFalse((self.tools / r4.NEW_STATE).exists())
        self.assertEqual(state["completed"], ["prerequisites", "publish-api"])
        self.assertEqual(state["dormantApplied"], r4.APPLIED)
        self.assertEqual(state["publicationAttempts"], 2)
        self.assertEqual(state["reconciliationR5"]["supersededApproval"], r5.OLD_APPROVAL)
        self.assertEqual(
            deploy.journal(
                self.target,
                self.base.digest,
                r4.r1.journal_key(self.base.base.base.password, self.base.digest),
            ),
            state,
        )
        r4.require_reconciled(
            {"amendmentR4": r4.AMENDMENT, "amendmentR5": r5.AMENDMENT},
            self.target,
            state,
            self.record,
        )
        with self.assertRaises(ValueError):
            self.recover()

    def test_failed_guard_preserves_every_original_and_creates_no_journal(self):
        before = [p.read_bytes() for p in self.base.paths] + [self.approval_raw]
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.recover(Mock(side_effect=ValueError("blocked")))
        self.assertEqual(
            [p.read_bytes() for p in self.base.paths] + [self.approval.read_bytes()], before
        )
        self.assertFalse(self.target.exists())
        self.assertFalse((self.tools / r4.NEW_STATE).exists())

    def test_existing_r4_continuation_changed_approval_or_racing_source_is_denied(self):
        r4_state = self.tools / r4.NEW_STATE
        with self.assertRaises(ValueError):
            self.recover(lambda: r4_state.write_bytes(b"synthetic"))
        self.assertFalse(self.target.exists())
        r4_state.unlink()
        with self.assertRaises(ValueError):
            self.recover(lambda: self.approval.write_bytes(b"synthetic"))
        self.assertFalse(self.target.exists())
        with self.assertRaises(ValueError):
            self.recover()

    def test_old_approval_and_altered_history_cannot_authorize_new_state(self):
        self.record["reference"] = r4.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r5.REFERENCE
        state = self.recover()
        bad = copy.deepcopy(state)
        bad["reconciliationR5"]["supersededApprovalSha256"] = "0" * 64
        with self.assertRaises(ValueError):
            r5.require_history({"amendmentR5": r5.AMENDMENT}, bad)
        with self.assertRaises(ValueError):
            r4.require_reconciled(
                {"amendmentR4": r4.AMENDMENT, "amendmentR5": r5.AMENDMENT},
                self.tools / r4.NEW_STATE,
                state,
                self.record,
            )


if __name__ == "__main__":
    unittest.main()
