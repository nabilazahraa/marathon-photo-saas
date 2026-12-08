"""Focused R2 diagnostics/recovery regressions; synthetic inputs, no AWS."""

import copy
import hmac
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import phase4_contract as c
import phase4_deploy as deploy
import phase4_diagnostics as diag
import phase4_reconcile as r1
import phase4_reconcile_r2 as r2
from botocore.exceptions import ClientError, ReadTimeoutError


class DiagnosticsTests(unittest.TestCase):
    def test_known_service_code_only_no_message_request_policy_or_input(self):
        client = Mock()
        client.create_policy_version.side_effect = ClientError(
            {
                "Error": {"Code": "AccessDenied", "Message": "private-synthetic-message"},
                "ResponseMetadata": {"private": "private-synthetic-data"},
            },
            "CreatePolicyVersion",
        )
        wrapped = diag.DiagnosticClient(client, "iam")
        output = io.StringIO()
        with patch("sys.stdout", output), self.assertRaises(SystemExit):
            c.safe_main(
                lambda: wrapped.create_policy_version(PolicyDocument="private-synthetic-policy")
            )
        value = json.loads(output.getvalue())
        self.assertEqual(
            value,
            {
                "completed": False,
                "label": "prerequisites_operation_failed",
                "operation": "iam.create_policy_version",
                "errorCode": "AccessDenied",
            },
        )
        self.assertNotIn("private-synthetic", output.getvalue())
        self.assertEqual(client.create_policy_version.call_count, 1)

    def test_unknown_service_code_local_errors_and_transport_are_sanitized(self):
        for error, code in [
            (
                ClientError({"Error": {"Code": "private-synthetic-value"}}, "Private"),
                "UnrecognizedAwsError",
            ),
            (KeyError("private-synthetic-value"), "LocalKeyError"),
            (RuntimeError("private-synthetic-value"), "UnrecognizedLocalError"),
            (ReadTimeoutError(endpoint_url="https://private.invalid"), "ReadTimeoutError"),
        ]:
            with self.subTest(code=code), self.assertRaises(diag.DiagnosticFailure) as caught:
                with diag.operation("prerequisites.install"):
                    raise error
            self.assertEqual(
                caught.exception.report(), {"operation": "prerequisites.install", "errorCode": code}
            )

    def test_guard_labels_preserved_and_unreviewed_operations_denied(self):
        with self.assertRaisesRegex(ValueError, "existing_guard"):
            with diag.operation("prerequisites.install"):
                raise ValueError("existing_guard")
        with self.assertRaises(ValueError):
            with diag.operation("private-synthetic-operation"):
                pass
        with self.assertRaises(ValueError):
            diag.DiagnosticClient(Mock(), "iam").delete_role()

    def test_paginated_read_errors_and_client_construction_have_safe_operations(self):
        client = Mock()
        client.get_paginator.return_value.paginate.side_effect = ReadTimeoutError(
            endpoint_url="https://private.invalid"
        )
        with self.assertRaises(diag.DiagnosticFailure) as caught:
            list(
                diag.DiagnosticClient(client, "cloudformation")
                .get_paginator("list_exports")
                .paginate()
            )
        self.assertEqual(caught.exception.label, "cloudformation.list_exports")
        session = Mock()
        session.client.side_effect = RuntimeError("private-synthetic")
        with self.assertRaises(diag.DiagnosticFailure) as caught:
            diag.DiagnosticSession(session).client("iam")
        self.assertEqual(caught.exception.label, "prerequisites.session")

    def test_pipeline_failure_persisted_without_install_or_retry(self):
        state = {"completed": [], "attempting": "prerequisites", "privateRuns": 0}
        with (
            patch.object(deploy, "pipeline", side_effect=KeyError("private-synthetic")),
            patch.object(deploy, "install") as install,
            patch.object(deploy, "save") as save,
        ):
            with self.assertRaises(diag.DiagnosticFailure):
                deploy.run_prerequisites(
                    None, None, {}, "sender@example.invalid", state, None, b"synthetic"
                )
        install.assert_not_called()
        save.assert_called_once()
        self.assertEqual(
            state["failure"], {"operation": "prerequisites.pipeline", "errorCode": "LocalKeyError"}
        )
        self.assertEqual(state["privateRuns"], 0)

    def test_journal_write_failure_does_not_mask_original_operation(self):
        error = diag.DiagnosticFailure(
            "iam.create_policy_version", ReadTimeoutError(endpoint_url="https://private.invalid")
        )
        with (
            patch.object(deploy, "pipeline"),
            patch.object(deploy, "install", side_effect=error),
            patch.object(deploy, "save", side_effect=OSError("private-synthetic")),
        ):
            with self.assertRaises(diag.DiagnosticFailure) as caught:
                deploy.run_prerequisites(
                    None, None, {}, "sender@example.invalid", {}, None, b"synthetic"
                )
        self.assertIs(caught.exception, error)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=c.ROOT / "infra/.tools")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        tools = self.root / "infra/.tools"
        tools.mkdir(parents=True)
        self.password = "synthetic-test-password"
        self.first = self.sign(
            {"manifest": r1.OLD_MANIFEST, "completed": [], "attempting": "prerequisites"},
            r1.OLD_MANIFEST,
        )
        self.addCleanup(patch.stopall)
        patch.object(r1, "OLD_JOURNAL", c.sha(self.first)).start()
        patch.object(r1, "ROOT", self.root).start()
        patch.object(r2, "ROOT", self.root).start()
        self.state = {
            "manifest": r2.OLD_HASH,
            "completed": [],
            "attempting": "prerequisites",
            "reconciliation": {
                "originalManifestSha256": r1.OLD_MANIFEST,
                "originalJournalSha256": c.sha(self.first),
                "originalJournal": json.loads(self.first),
                "approvedHead": r2.OLD_HEAD,
                "approvalReference": r2.OLD_APPROVAL["reference"],
                "readOnlyPreflightsPassed": True,
            },
        }
        self.raw = self.sign(self.state, r2.OLD_HASH)
        patch.object(r2, "OLD_JOURNAL", c.sha(self.raw)).start()
        self.source, self.original, self.target = (
            tools / r1.NEW_STATE,
            tools / "phase4-execution-state.json",
            tools / r2.NEW_STATE,
        )
        self.source.write_bytes(self.raw)
        self.original.write_bytes(self.first)
        self.record = {"reference": "P6-001-PHASE4-20261208-R2", "approvedHead": "d" * 40}

    def sign(self, state, digest):
        return (
            c.canonical(
                {
                    "state": state,
                    "mac": hmac.digest(
                        r1.journal_key(self.password, digest), c.canonical(state), "sha256"
                    ).hex(),
                }
            )
            + b"\n"
        )

    def recover(self, check=lambda: None):
        return r2.reconcile(
            self.source, self.original, self.target, self.password, "e" * 64, self.record, check
        )

    def test_both_journals_history_approvals_and_zero_used_budgets_preserved(self):
        state = self.recover()
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(self.original.read_bytes(), self.first)
        self.assertEqual(state["reconciliationR2"]["previousJournal"]["state"], self.state)
        self.assertEqual(state["reconciliation"], self.state["reconciliation"])
        self.assertEqual(state["completed"], [])
        self.assertNotIn("attempting", state)
        self.assertEqual(
            deploy.journal(self.target, "e" * 64, r1.journal_key(self.password, "e" * 64)), state
        )
        r2.require_reconciled({"amendmentR2": r2.AMENDMENT}, self.target, state, self.record)
        with self.assertRaisesRegex(ValueError, "already_exists"):
            self.recover()

    def test_changed_either_journal_wrong_password_and_used_budgets_rejected(self):
        for raw, first, password in [
            (self.raw + b" ", self.first, self.password),
            (self.raw, self.first + b" ", self.password),
            (self.raw, self.first, "wrong-synthetic"),
        ]:
            with self.assertRaises(ValueError):
                r2.authenticate_previous(raw, first, password)
        for extra in [
            {"privateRuns": 1},
            {"otpChallengeRequested": True},
            {"completed": ["prerequisites"]},
            {"attempting": "migrate"},
            {"manifest": "f" * 64},
        ]:
            raw = self.sign({**self.state, **extra}, r2.OLD_HASH)
            with patch.object(r2, "OLD_JOURNAL", c.sha(raw)), self.assertRaises(ValueError):
                r2.authenticate_previous(raw, self.first, self.password)

    def test_preflight_failure_source_races_and_old_approvals_do_not_create_journal(self):
        with self.assertRaisesRegex(ValueError, "failed_check"):
            self.recover(Mock(side_effect=ValueError("failed_check")))
        self.assertFalse(self.target.exists())
        with self.assertRaisesRegex(ValueError, "changed_during"):
            self.recover(lambda: self.original.write_bytes(self.first + b" "))
        self.assertFalse(self.target.exists())
        self.original.write_bytes(self.first)
        self.record["reference"] = r2.OLD_APPROVAL["reference"]
        with self.assertRaisesRegex(ValueError, "approval_required"):
            self.recover()

    def test_wrong_state_path_fresh_state_and_changed_new_approval_denied(self):
        with self.assertRaisesRegex(ValueError, "journal_paths"):
            r2.reconcile(
                self.source,
                self.original,
                self.source,
                self.password,
                "e" * 64,
                self.record,
                lambda: None,
            )
        with self.assertRaisesRegex(ValueError, "reconciliation_required"):
            r2.require_reconciled({"amendmentR2": r2.AMENDMENT}, self.target, {}, self.record)
        state = self.recover()
        for key in [
            "approvedHead",
            "approvalReference",
            "previousJournalSha256",
            "previousManifestSha256",
            "previousJournal",
        ]:
            changed = copy.deepcopy(state)
            changed["reconciliationR2"][key] = "bad-synthetic"
            with self.assertRaises(ValueError):
                r2.require_reconciled(
                    {"amendmentR2": r2.AMENDMENT}, self.target, changed, self.record
                )

    def test_scope_rejects_changed_release_iam_artifacts_and_extra_files(self):
        old = {
            "applicationSourceSha": "a" * 40,
            "artifacts": {"digest": "b" * 64},
            "filesSha256": {"candidate.json": "c" * 64},
        }
        manifest = copy.deepcopy(old)
        manifest["amendmentR2"] = r2.AMENDMENT
        manifest["filesSha256"].update({r2.PREFIX + n: "d" * 64 for n in r2.ADDED})
        with patch.object(r2, "previous_manifest", return_value=old):
            r2.verify_revision(manifest)
            for key in ["applicationSourceSha", "artifacts", "amendmentR2"]:
                bad = copy.deepcopy(manifest)
                bad[key] = None
                with self.assertRaises(ValueError):
                    r2.verify_revision(bad)
            bad = copy.deepcopy(manifest)
            bad["filesSha256"]["candidate.json"] = "f" * 64
            with self.assertRaises(ValueError):
                r2.verify_revision(bad)


if __name__ == "__main__":
    unittest.main()
