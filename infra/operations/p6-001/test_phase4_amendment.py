"""Only the warning/recovery delta: synthetic inputs, no AWS or database calls."""

import copy
import hmac
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import phase4_contract as contract
import phase4_deploy as deploy
import phase4_policy_validation as validation
import phase4_reconcile as recovery


class PolicyValidationTests(unittest.TestCase):
    def setUp(self):
        self.document = {
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": "Deny", "Action": "iam:*", "Resource": "*"},
                copy.deepcopy(validation.REVIEWED_STATEMENT),
            ],
        }
        self.result = {
            "findings": [
                {
                    "findingType": "WARNING",
                    "issueCode": "WILDCARD_WITHOUT_LIKE_OPERATOR",
                    "locations": [validation.reviewed_location(self.document)],
                    "findingDetails": "Synthetic diagnostic",
                    "learnMoreLink": "https://example.invalid",
                }
            ]
        }

    def test_exact_warning_and_clean_results_pass(self):
        validation.validate_result(validation.RUNTIME_ID, self.document, self.result)
        validation.validate_result(validation.RUNTIME_ID, self.document, {"findings": []})
        validation.validate_result(("other", "policy"), {}, {"findings": []})

    def test_identity_type_code_and_extra_findings_fail(self):
        for identity in [
            ("other", "policy"),
            validation.RUNTIME_ID[:2],
            (*validation.RUNTIME_ID[:2], "other-arn"),
        ]:
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                validation.validate_result(identity, self.document, self.result)
        for key, value in [
            ("findingType", "ERROR"),
            ("findingType", "SECURITY_WARNING"),
            ("findingType", "SUGGESTION"),
            ("findingType", "GENERAL_WARNING"),
            ("issueCode", "OTHER_WARNING"),
            ("unexpected", "value"),
        ]:
            result = copy.deepcopy(self.result)
            result["findings"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validation.validate_result(validation.RUNTIME_ID, self.document, result)
        result = copy.deepcopy(self.result)
        result["findings"].append(copy.deepcopy(result["findings"][0]))
        with self.assertRaises(ValueError):
            validation.validate_result(validation.RUNTIME_ID, self.document, result)

    def test_incomplete_paginated_and_malformed_results_fail(self):
        for result in [
            {},
            {"findings": None},
            {"findings": {}},
            None,
            {"findings": [], "nextToken": "more"},
            {"findings": [], "nextToken": ""},
            {"findings": [], "NextToken": "more"},
            {"findings": [None]},
            {"findings": [{}]},
        ]:
            with self.subTest(result=result), self.assertRaises(ValueError):
                validation.validate_result(validation.RUNTIME_ID, self.document, result)

    def test_ambiguous_wrong_or_missing_location_fails(self):
        expected = self.result["findings"][0]["locations"][0]
        cases = [None, [], [expected, expected], [{}]]
        for index in range(len(expected["path"])):
            location = copy.deepcopy(expected)
            location["path"][index] = {"value": "other"}
            cases.append([location])
        for end in ["start", "end"]:
            for key in ["line", "column", "offset"]:
                location = copy.deepcopy(expected)
                location["span"][end][key] += 1
                cases.append([location])
        location = copy.deepcopy(expected)
        del location["span"]
        cases.append([location])
        for locations in cases:
            result = copy.deepcopy(self.result)
            result["findings"][0]["locations"] = locations
            with self.subTest(locations=locations), self.assertRaises(ValueError):
                validation.validate_result(validation.RUNTIME_ID, self.document, result)

    def test_every_security_relevant_statement_change_fails_even_without_findings(self):
        statements = []
        for key, value in [
            ("Sid", "different"),
            ("Effect", "Deny"),
            ("Action", ["s3:DeleteObject", "s3:PutObject"]),
            ("Resource", "*"),
            ("NotAction", "iam:*"),
        ]:
            statement = copy.deepcopy(validation.REVIEWED_STATEMENT)
            statement[key] = value
            statements.append(statement)
        for key in ["Null", "StringNotEquals", "StringEquals"]:
            statement = copy.deepcopy(validation.REVIEWED_STATEMENT)
            del statement["Condition"][key]
            statements.append(statement)
        statement = copy.deepcopy(validation.REVIEWED_STATEMENT)
        statement["Condition"]["StringNotLike"] = statement["Condition"].pop("StringNotEquals")
        statements.append(statement)
        statement = copy.deepcopy(validation.REVIEWED_STATEMENT)
        statement["Condition"]["StringNotEquals"]["s3:if-match"] = "synthetic-etag"
        statements.append(statement)
        for statement in statements:
            document = copy.deepcopy(self.document)
            document["Statement"][1] = statement
            for result in [self.result, {"findings": []}]:
                with (
                    self.subTest(statement=statement, result=result),
                    self.assertRaises(ValueError),
                ):
                    validation.validate_result(validation.RUNTIME_ID, document, result)
        for document in [
            {"Statement": [validation.REVIEWED_STATEMENT]},
            {"Statement": self.document["Statement"] + [validation.REVIEWED_STATEMENT]},
            {"Statement": [None, validation.REVIEWED_STATEMENT]},
        ]:
            with self.assertRaises(ValueError):
                validation.validate_result(validation.RUNTIME_ID, document, self.result)

    def test_conditional_delete_literal_semantics_remain_unchanged(self):
        template = json.loads(
            (deploy.PHASE4 / "SecurityFoundation.candidate.template.json").read_bytes()
        )
        statement = deploy.resolve(
            template["Resources"]["RuntimeBoundary"]["Properties"]["PolicyDocument"]["Statement"][
                1
            ],
            {"AWS::AccountId": contract.ACCOUNT, "AWS::Partition": "aws"},
            {},
        )
        self.assertEqual(statement, validation.REVIEWED_STATEMENT)
        for header, permitted in [(None, False), ("*", False), ("synthetic-etag", True)]:
            condition = statement["Condition"]
            self.assertEqual(
                header is not None and header != condition["StringNotEquals"]["s3:if-match"],
                permitted,
            )

    def test_unexpected_validation_stops_before_any_iam_write(self):
        read = Mock()
        iam = read.client.return_value
        role = {"RoleName": "MarathonPhotoDevDeploymentOperator", "AssumeRolePolicyDocument": {}}
        iam.get_role.return_value = {"Role": role}
        iam.list_role_policies.return_value = {"PolicyNames": [], "IsTruncated": False}
        iam.list_attached_role_policies.return_value = {
            "AttachedPolicies": [],
            "IsTruncated": False,
        }
        manifest = {
            "prerequisites": {
                "operatorTrustSha256": contract.sha(contract.canonical({})),
                "existingOperatorPolicies": {},
            }
        }
        with (
            patch.object(deploy, "policy", return_value={}),
            patch.object(
                deploy,
                "validate_policies",
                side_effect=ValueError("unresolved_policy_validation_finding"),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "unresolved_policy_validation_finding"):
                deploy.install(read, None, manifest, "sender@example.invalid")
        for name in ["put_role_policy", "create_policy_version", "delete_policy_version"]:
            getattr(iam, name).assert_not_called()

    def test_validation_uses_named_identity_and_validates_every_policy(self):
        read = Mock()
        analyzer = read.client.return_value
        entries = [(("other", "policy"), {}), (validation.RUNTIME_ID, self.document)]
        analyzer.validate_policy.side_effect = [{"findings": []}, self.result]
        with patch.object(deploy, "resolved_policy_entries", return_value=entries):
            deploy.validate_policies(read, None, {}, "sender@example.invalid")
        self.assertEqual(analyzer.validate_policy.call_count, 2)
        self.assertEqual(
            analyzer.validate_policy.call_args.kwargs["policyDocument"],
            contract.canonical(self.document).decode(),
        )
        analyzer.validate_policy.side_effect = [self.result]
        with (
            patch.object(deploy, "resolved_policy_entries", return_value=entries),
            self.assertRaises(ValueError),
        ):
            deploy.validate_policies(read, None, {}, "sender@example.invalid")


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=contract.ROOT / "infra/.tools")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "infra/.tools").mkdir(parents=True)
        self.source = self.root / "infra/.tools/phase4-execution-state.json"
        self.target = self.source.with_name(recovery.NEW_STATE)
        self.password = "synthetic-test-password"
        self.digest = "d" * 64
        self.record = {"reference": "P6-001-PHASE4-20261208-R1", "approvedHead": "e" * 40}
        self.state = {
            "manifest": recovery.OLD_MANIFEST,
            "completed": [],
            "attempting": "prerequisites",
        }
        self.raw = self.signed(self.state)
        self.source.write_bytes(self.raw)
        self.addCleanup(patch.stopall)
        patch.object(recovery, "ROOT", self.root).start()
        patch.object(recovery, "OLD_JOURNAL", contract.sha(self.raw)).start()

    def signed(self, state):
        return (
            contract.canonical(
                {
                    "state": state,
                    "mac": hmac.digest(
                        recovery.journal_key(self.password, recovery.OLD_MANIFEST),
                        contract.canonical(state),
                        "sha256",
                    ).hex(),
                }
            )
            + b"\n"
        )

    def run_recovery(self, check=lambda: None):
        return recovery.reconcile(
            self.source, self.target, self.password, self.digest, self.record, check
        )

    def test_success_preserves_original_and_new_authenticated_history_and_rejects_replay(self):
        check = Mock()
        state = self.run_recovery(check)
        check.assert_called_once_with()
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(state["reconciliation"]["originalJournal"]["state"], self.state)
        key = recovery.journal_key(self.password, self.digest)
        self.assertEqual(deploy.journal(self.target, self.digest, key), state)
        recovery.require_reconciled(
            {"amendment": recovery.AMENDMENT}, self.target, state, self.record
        )
        with self.assertRaisesRegex(ValueError, "already_exists"):
            self.run_recovery()

    def test_changed_journal_wrong_key_or_mac_rejected(self):
        with self.assertRaisesRegex(ValueError, "authentication"):
            recovery.authenticate_failure(self.raw, "wrong-synthetic-password")
        with self.assertRaisesRegex(ValueError, "changed"):
            recovery.authenticate_failure(self.raw + b" ", self.password)
        wrapper = json.loads(self.raw)
        wrapper["mac"] = "0" * 64
        raw = contract.canonical(wrapper) + b"\n"
        with (
            patch.object(recovery, "OLD_JOURNAL", contract.sha(raw)),
            self.assertRaisesRegex(ValueError, "authentication"),
        ):
            recovery.authenticate_failure(raw, self.password)

    def test_only_exact_prerequisites_failure_recoverable(self):
        for update in [
            {"attempting": "migrate"},
            {"completed": ["prerequisites"]},
            {"manifest": "f" * 64},
            {"privateRuns": 1},
            {"attempting": None},
        ]:
            raw = self.signed({**self.state, **update})
            with (
                patch.object(recovery, "OLD_JOURNAL", contract.sha(raw)),
                self.assertRaises(ValueError),
            ):
                recovery.authenticate_failure(raw, self.password)

    def test_preflight_failure_or_source_race_cannot_create_continuation(self):
        with self.assertRaisesRegex(ValueError, "failed_check"):
            self.run_recovery(Mock(side_effect=ValueError("failed_check")))
        self.assertFalse(self.target.exists())
        with self.assertRaisesRegex(ValueError, "changed_during_preflight"):
            self.run_recovery(lambda: self.source.write_bytes(self.raw + b" "))
        self.assertFalse(self.target.exists())

    def test_old_approval_or_wrong_paths_rejected(self):
        for source, target in [
            (self.target, self.target),
            (self.source, self.source),
            (self.source, self.target.with_name("other.json")),
        ]:
            with self.assertRaises(ValueError):
                recovery.reconcile(
                    source, target, self.password, self.digest, self.record, lambda: None
                )
        self.record["reference"] = recovery.OLD_REFERENCE
        with self.assertRaisesRegex(ValueError, "amended_approval"):
            self.run_recovery()
        self.assertFalse(self.target.exists())

    def test_runtime_cannot_use_fresh_or_unreconciled_state_or_changed_approval(self):
        manifest = {"amendment": recovery.AMENDMENT}
        with self.assertRaisesRegex(ValueError, "reconciliation_required"):
            recovery.require_reconciled(manifest, self.target, {"completed": []}, self.record)
        state = self.run_recovery()
        for key, bad in [
            ("originalJournalSha256", "f" * 64),
            ("originalManifestSha256", "f" * 64),
            ("approvedHead", "f" * 40),
            ("approvalReference", recovery.OLD_REFERENCE),
            ("readOnlyPreflightsPassed", False),
            ("originalJournal", {}),
        ]:
            changed = copy.deepcopy(state)
            changed["reconciliation"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                recovery.require_reconciled(manifest, self.target, changed, self.record)

    def test_incomplete_iam_reads_fail_closed(self):
        for response in [
            {},
            {"PolicyNames": [], "IsTruncated": True},
            {"PolicyNames": []},
            {"PolicyNames": [], "IsTruncated": False, "Marker": "more"},
        ]:
            with self.assertRaises(ValueError):
                recovery.no_truncation(response, "PolicyNames")

    def test_role_or_managed_policy_changes_block_reconciliation(self):
        read = Mock()
        iam = read.client.return_value
        role = {"AssumeRolePolicyDocument": {}}
        iam.get_role.return_value = {"Role": role}
        iam.list_role_policies.return_value = {"PolicyNames": [], "IsTruncated": False}
        iam.list_attached_role_policies.return_value = {
            "AttachedPolicies": [],
            "IsTruncated": False,
        }
        baseline = {
            "roles": {
                "synthetic-role": {
                    "trustSha256": contract.sha(contract.canonical({})),
                    "boundaryArn": None,
                    "inline": {},
                    "attached": [],
                }
            },
            "managed": {},
        }
        recovery.verify_iam_baseline(read, None, baseline)
        iam.list_role_policies.return_value["PolicyNames"] = ["unexpected"]
        iam.get_role_policy.return_value = {"PolicyDocument": {}}
        with self.assertRaisesRegex(ValueError, "role_baseline_changed"):
            recovery.verify_iam_baseline(read, None, baseline)
        baseline = {
            "roles": {},
            "managed": {
                "synthetic-arn": {
                    "sha256": contract.sha(contract.canonical({})),
                    "defaultVersion": "v1",
                    "versions": ["v1"],
                }
            },
        }
        iam.get_policy.return_value = {"Policy": {"DefaultVersionId": "v1"}}
        iam.get_policy_version.return_value = {"PolicyVersion": {"Document": {}}}
        iam.list_policy_versions.return_value = {
            "Versions": [{"VersionId": "v1"}],
            "IsTruncated": False,
        }
        recovery.verify_iam_baseline(read, None, baseline)
        for response in [
            {"Versions": [{"VersionId": "v1"}, {"VersionId": "v2"}], "IsTruncated": False},
            {"Versions": [{"VersionId": "v1"}], "IsTruncated": True},
        ]:
            iam.list_policy_versions.return_value = response
            with self.assertRaises(ValueError):
                recovery.verify_iam_baseline(read, None, baseline)
        iam.list_policy_versions.return_value = {
            "Versions": [{"VersionId": "v1"}],
            "IsTruncated": False,
        }
        iam.get_policy_version.return_value = {"PolicyVersion": {"Document": {"Statement": []}}}
        with self.assertRaisesRegex(ValueError, "managed_baseline_changed"):
            recovery.verify_iam_baseline(read, None, baseline)

    def test_amendment_rejects_release_iam_artifact_and_unexpected_file_changes(self):
        old = {
            "applicationSourceSha": "a" * 40,
            "artifacts": {"digest": "b" * 64},
            "filesSha256": {"candidate.json": "c" * 64},
        }
        manifest = copy.deepcopy(old)
        manifest["amendment"] = recovery.AMENDMENT
        manifest["filesSha256"].update({name: "d" * 64 for name in recovery.ADDED_FILES})
        with patch.object(recovery, "original_manifest", return_value=old):
            recovery.verify_amendment(manifest)
            for path, value in [
                ("applicationSourceSha", "f" * 40),
                ("artifacts", {}),
                ("amendment", {}),
            ]:
                changed = copy.deepcopy(manifest)
                changed[path] = value
                with self.assertRaises(ValueError):
                    recovery.verify_amendment(changed)
            for path in ["candidate.json", "unexpected.py"]:
                changed = copy.deepcopy(manifest)
                changed["filesSha256"][path] = "f" * 64
                with self.assertRaises(ValueError):
                    recovery.verify_amendment(changed)


if __name__ == "__main__":
    unittest.main()
