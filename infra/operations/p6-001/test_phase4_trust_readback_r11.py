"""Focused R11 tests: stored-order trust readback, no trust write, R10 journal recovery."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import boto3
import phase4_contract as c
import phase4_deploy as d
import phase4_diagnostics as diag
import phase4_reconcile_r11 as r11

SENDER = "sender@example.invalid"
SHAHEER, NABILA = r11.r10.SHAHEER, r11.r10.NABILA


def trust_with(principals, **extra):
    doc = copy.deepcopy(r11.r10.TRUST)
    doc["Statement"][0]["Principal"]["AWS"] = list(principals)
    doc["Statement"][0].update(extra)
    return doc


IAM_ORDERS = [[SHAHEER, NABILA], [NABILA, SHAHEER]]


class PolicyTests(unittest.TestCase):
    def test_either_iam_order_means_the_r10_trust(self):
        for order in IAM_ORDERS:
            self.assertTrue(r11.same_meaning(trust_with(order)))
            self.assertEqual(
                c.sha(c.canonical(d.principal_order(trust_with(order)))),
                r11.r10.AMENDMENT["trustSha256"],
            )
        self.assertEqual(r11.AMENDMENT["trustSha256"], c.sha(c.canonical(r11.r10.TRUST)))
        self.assertEqual(r11.AMENDMENT["trustWrites"], 0)

    def test_same_meaning_is_strict_except_principal_order(self):
        for bad in [
            trust_with([SHAHEER]),
            trust_with([NABILA]),
            trust_with([SHAHEER, NABILA, "arn:aws:iam::089296488629:user/synthetic"]),
            trust_with([SHAHEER, NABILA, NABILA]),
            trust_with([SHAHEER, NABILA], Condition={"Bool": {"aws:SecureTransport": "true"}}),
            trust_with([SHAHEER, NABILA], Action="sts:*"),
            trust_with([SHAHEER, NABILA], Effect="Deny"),
            r11.r10.OLD_TRUST,
            {**r11.r10.TRUST, "Statement": r11.r10.TRUST["Statement"] * 2},
            {**r11.r10.TRUST, "Version": "2008-10-17"},
            {**r11.r10.TRUST, "Statement": r11.r10.TRUST["Statement"][0]},
            {"Version": "2012-10-17", "Statement": []},
            {},
        ]:
            self.assertFalse(r11.same_meaning(bad), bad)

    def test_deploy_baseline_accepts_either_order_and_nothing_else(self):
        """install() hashes the sorted live trust; the manifest hash is R10's, unchanged."""
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        expected = manifest["prerequisites"]["operatorTrustSha256"]
        self.assertEqual(expected, r11.r10.AMENDMENT["trustSha256"])
        for order in IAM_ORDERS:
            self.assertEqual(c.sha(c.canonical(d.principal_order(trust_with(order)))), expected)
        for bad in [trust_with([NABILA]), r11.r10.OLD_TRUST, trust_with([SHAHEER, NABILA, NABILA])]:
            self.assertNotEqual(c.sha(c.canonical(d.principal_order(bad))), expected)
        original = trust_with([SHAHEER, NABILA])
        d.principal_order(original)
        self.assertEqual(original, trust_with([SHAHEER, NABILA]))

    def test_install_operator_baseline_with_either_order(self):
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        for order, ok in [*((o, True) for o in IAM_ORDERS), ([NABILA], False)]:
            iam = Mock()
            iam.get_role.return_value = {
                "Role": {
                    "RoleName": r11.ROLE,
                    "AssumeRolePolicyDocument": trust_with(order),
                }
            }
            iam.list_role_policies.side_effect = RuntimeError("past baseline")
            read = Mock()
            read.client.return_value = iam
            with self.assertRaises((RuntimeError, ValueError)) as caught:
                d.install(read, None, manifest, SENDER)
            self.assertEqual(isinstance(caught.exception, RuntimeError), ok, order)

    def test_manifest_changes_only_files_amendment_and_exact_patches(self):
        # R12 later added its own patches; R11's rules are checked against R11's merged head,
        # and the live manifest verifies through the R7 dispatch.
        import phase4_reconcile_r12 as r12

        merged = r12.previous_manifest()
        old = r11.previous_manifest()
        self.assertEqual(merged["amendmentR11"], r11.AMENDMENT)
        self.assertEqual(
            {k for k in merged if merged[k] != old.get(k)}, {"filesSha256", "amendmentR11"}
        )
        self.assertEqual(
            {
                k
                for k in merged["filesSha256"]
                if merged["filesSha256"][k] != old["filesSha256"].get(k)
            },
            {r11.PREFIX + n for n in r11.ADDED | r11.CHANGED},
        )
        self.assertEqual(r12.blob(r11.PREFIX + "phase4_reconcile_r7.py"), r11.r7_dispatch())
        self.assertEqual(r12.blob(r11.PREFIX + "phase4_deploy.py"), r11.deploy_patch())
        manifest = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())
        r11.r10.r9.r7.verify_revision(manifest)
        for mutate in [
            lambda m: m["prerequisites"].update({"operatorTrustSha256": r11.r10.OLD_TRUST_SHA}),
            lambda m: m["prerequisites"].update({"hostedBoundaryArn": "synthetic"}),
            lambda m: m["filesSha256"].update({r11.PREFIX + "phase4_launch.py": "0" * 64}),
            lambda m: m["filesSha256"].update({r11.PREFIX + "phase4_diagnostics.py": "0" * 64}),
            lambda m: m["amendmentR11"].update({"trustWrites": 1}),
            lambda m: m["amendmentR10"].update({"addedPrincipal": "synthetic"}),
            lambda m: m.update({"cost": None}),
        ]:
            bad = copy.deepcopy(manifest)
            mutate(bad)
            with self.assertRaises(ValueError):
                r11.r10.r9.r7.verify_revision(bad)

    def test_module_never_writes_the_trust_policy(self):
        source = (c.DIRECTORY / "phase4_reconcile_r11.py").read_text()
        self.assertNotIn("update_assume_role_policy", source)
        self.assertNotIn("put_role_policy", source)


def r10_state():
    return {
        "manifest": "f" * 64,
        "completed": ["prerequisites", "publish-api", "dormant"],
        "dormantApplied": list(r11.r10.r9.APPLIED),
        "apiTaskArn": r11.r10.r9.TASK,
        "r9FinalGrantAttempted": True,
        "r10TrustAttempted": True,
        "r10Failure": dict(r11.READBACK_FAILURE),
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
                "reconciliationR10",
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
        self.source = self.tools / r11.OLD_STATE
        self.approval = self.tools / "phase4-approval-r10.json"
        self.approval.write_bytes(c.canonical(r11.OLD_APPROVAL) + b"\n")
        self.addCleanup(patch.stopall)
        patch.object(r11, "ROOT", self.root).start()
        patch.object(r11, "OLD_HASH", "f" * 64).start()
        patch.object(r11, "OLD_APPROVAL_HASH", c.sha(self.approval.read_bytes())).start()
        patch.object(r11, "previous_manifest", return_value={"synthetic": True}).start()
        self.r10_check = patch.object(r11.r10, "require_history").start()
        self.write_source(r10_state())
        self.record = {"reference": r11.REFERENCE, "approvedHead": "a" * 40}

    def write_source(self, state):
        d.save(self.source, state, r11.r10.r9.r7.r6.r4.r1.journal_key(self.password, "f" * 64))
        patch.object(r11, "OLD_JOURNAL", c.sha(self.source.read_bytes())).start()

    def recover(self, check=lambda s: None):
        return r11.reconcile(self.tools, self.password, "e" * 64, self.record, check)

    def test_new_journal_keeps_r10_evidence_and_clears_nothing(self):
        before = {p: p.read_bytes() for p in self.tools.glob("*.json")}
        state = self.recover()
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(self.r10_check.call_args.args[3], r11.OLD_APPROVAL)
        self.assertEqual(
            {k: v for k, v in state.items() if k not in {"manifest", "reconciliationR11"}},
            {k: v for k, v in r10_state().items() if k != "manifest"},
        )
        self.assertTrue(state["reconciliationR11"]["trustWriteAlreadyAttempted"])
        key = r11.r10.r9.r7.r6.r4.r1.journal_key(self.password, "e" * 64)
        self.assertEqual(d.journal(self.tools / r11.NEW_STATE, "e" * 64, key), state)
        manifest = {"amendmentR11": r11.AMENDMENT}
        path = self.tools / r11.NEW_STATE
        self.r10_check.reset_mock()
        r11.require_history(manifest, path, state, self.record)
        self.r10_check.assert_called_once()
        args = self.r10_check.call_args.args
        self.assertEqual(args[0], {"synthetic": True})
        self.assertEqual(args[1], self.root / "infra/.tools" / r11.OLD_STATE)
        self.assertEqual(args[3], r11.OLD_APPROVAL)
        self.r10_check.side_effect = ValueError("embedded_r10_rejected")
        with self.assertRaises(ValueError):
            r11.require_history(manifest, path, state, self.record)
        self.r10_check.side_effect = None
        with self.assertRaises(ValueError):
            r11.require_history(manifest, self.tools / "other.json", state, self.record)
        # Later stages need the read-back, STS-proven trust.
        with self.assertRaises(ValueError):
            r11.require_reconciled(manifest, path, state, self.record)
        r11.require_reconciled(manifest, path, {**state, "r11TrustVerified": True}, self.record)
        for field, value in [
            ("publicationAttempts", 3),
            ("reconciliationR10", None),
            ("r10TrustAttempted", None),
            ("r10Failure", None),
        ]:
            with self.assertRaises(ValueError):
                r11.require_history(manifest, path, {**state, field: value}, self.record)
        for record in [
            {**self.record, "approvedHead": "b" * 40},
            {**self.record, "reference": r11.r10.REFERENCE},
        ]:
            with self.assertRaises(ValueError):
                r11.require_history(manifest, path, state, record)
        bad = copy.deepcopy(state)
        bad["reconciliationR11"]["previousApproval"]["approvedBy"] = "Shaheer Tariq"
        with self.assertRaises(ValueError):
            r11.require_history(manifest, path, bad, self.record)
        with self.assertRaises(ValueError):
            self.recover()

    def test_only_exact_r10_readback_failure_is_recoverable(self):
        for field, value in [
            ("r10Failure", {"errorCode": "AccessDenied", "operation": "sts.assume_role"}),
            ("r10TrustAttempted", None),
            ("r10TrustApplied", True),
            ("attempting", "migrate"),
            ("failure", {"errorCode": "AccessDenied", "operation": "sts.assume_role"}),
            ("privateRuns", 1),
            ("otpChallengeRequested", True),
            ("completed", ["prerequisites", "publish-api"]),
        ]:
            state = r10_state()
            state[field] = value
            self.write_source(state)
            with self.assertRaises(ValueError):
                self.recover()
            self.assertFalse((self.tools / r11.NEW_STATE).exists())
        self.write_source(r10_state())
        self.record["reference"] = r11.r10.REFERENCE
        with self.assertRaises(ValueError):
            self.recover()
        self.record["reference"] = r11.REFERENCE
        with self.assertRaises(ValueError):
            self.recover(Mock(side_effect=ValueError("blocked")))
        with self.assertRaises(ValueError):
            self.recover(lambda s: self.approval.write_bytes(b"synthetic"))
        self.assertFalse((self.tools / r11.NEW_STATE).exists())

    def test_hashed_bytes_are_the_authenticated_bytes(self):
        wrapper = json.loads(self.source.read_bytes())
        wrapper["state"]["privateRuns"] = 0
        with self.assertRaises(ValueError):
            r11.authenticate(c.canonical(wrapper) + b"\n", self.password)
        self.assertEqual(r11.authenticate(self.source.read_bytes(), self.password), r10_state())


class VerifyTrustTests(unittest.TestCase):
    """Real DiagnosticSession allowlist over a synthetic IAM/STS transport."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / r11.NEW_STATE
        self.key = b"k" * 32
        self.state = r10_state()
        sdk = boto3.Session(
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        self.iam = Mock()
        self.live = trust_with([SHAHEER, NABILA])
        self.iam.get_role.side_effect = lambda RoleName: {
            "Role": {"AssumeRolePolicyDocument": self.live}
        }
        self.sts = Mock()
        self.sleep = Mock()
        self.addCleanup(patch.stopall)
        patch.object(
            sdk, "client", side_effect=lambda s, **kw: self.sts if s == "sts" else self.iam
        ).start()
        diag.set_stage("recovery")
        self.addCleanup(diag.set_stage, "offline")
        self.session = diag.DiagnosticSession(sdk)

    def verify(self):
        r11.verify_trust(
            self.session, None, self.state, self.path, self.key, NABILA, sleep=self.sleep
        )

    def test_either_order_and_probe_mark_verified_without_any_write(self):
        for order in IAM_ORDERS:
            self.state = r10_state()
            self.sts.reset_mock()
            self.live = trust_with(order)
            self.verify()
            self.iam.update_assume_role_policy.assert_not_called()
            self.iam.put_role_policy.assert_not_called()
            self.sts.assume_role.assert_called_once_with(
                RoleArn=c.OPERATOR, RoleSessionName="P6Phase4R11Probe", DurationSeconds=900
            )
            self.assertTrue(d.journal(self.path, "f" * 64, self.key)["r11TrustVerified"])
            with self.assertRaises(ValueError):
                self.verify()

    def test_different_meaning_stops_before_probe(self):
        for live in [
            r11.r10.OLD_TRUST,
            trust_with([SHAHEER, NABILA, "arn:aws:iam::089296488629:user/synthetic"]),
            trust_with([NABILA]),
        ]:
            self.live = live
            with self.assertRaises(ValueError):
                self.verify()
            self.sts.assume_role.assert_not_called()
            self.assertNotIn("r11TrustVerified", self.state)

    def test_slow_propagation_probe_retries_then_blocks(self):
        self.sts.assume_role.side_effect = [ValueError("denied")] * 20 + [{}]
        self.verify()
        self.assertEqual(self.sts.assume_role.call_count, 21)
        self.assertEqual(self.sleep.call_count, 20)
        self.assertTrue(self.state["r11TrustVerified"])
        self.state.pop("r11TrustVerified")
        self.sts.assume_role.reset_mock()
        self.sts.assume_role.side_effect = ValueError("denied")
        with self.assertRaises(ValueError):
            self.verify()
        self.assertEqual(self.sts.assume_role.call_count, r11.PROBE_ATTEMPTS)
        self.assertNotIn("r11TrustVerified", self.state)

    def test_probe_requires_the_newly_trusted_caller(self):
        for caller in [SHAHEER, "arn:aws:sts::089296488629:assumed-role/synthetic/x", None]:
            with self.assertRaises(ValueError):
                r11.verify_trust(
                    self.session, None, self.state, self.path, self.key, caller, sleep=self.sleep
                )
        self.iam.get_role.assert_not_called()
        self.sts.assume_role.assert_not_called()
        self.assertNotIn("r11TrustVerified", self.state)

    def test_unfinished_stage_or_missing_r10_attempt_blocks(self):
        for field, value in [("attempting", "migrate"), ("r10TrustAttempted", None)]:
            state = r10_state()
            state[field] = value
            with self.assertRaises(ValueError):
                r11.verify_trust(
                    self.session, None, state, self.path, self.key, NABILA, sleep=self.sleep
                )
        self.iam.get_role.assert_not_called()


class LivePreflightTests(unittest.TestCase):
    def test_r10_checks_then_live_trust_meaning(self):
        read, manifest = Mock(), {"synthetic": True}
        with (
            patch.object(r11.r10, "live_preflight") as base,
            patch.object(r11.r10, "trust", return_value=trust_with([SHAHEER, NABILA])),
        ):
            r11.live_preflight(read, None, manifest, SENDER)
            base.assert_called_once_with(read, None, manifest, SENDER)
        for live in [r11.r10.OLD_TRUST, trust_with([NABILA])]:
            with (
                patch.object(r11.r10, "live_preflight"),
                patch.object(r11.r10, "trust", return_value=live),
                self.assertRaises(ValueError),
            ):
                r11.live_preflight(read, None, manifest, SENDER)
        with (
            patch.object(r11.r10, "live_preflight", side_effect=ValueError("moved")),
            self.assertRaises(ValueError),
        ):
            r11.live_preflight(read, None, manifest, SENDER)


class LauncherTests(unittest.TestCase):
    def test_stage_launchers_reach_r11_and_r11_entrypoint_refuses_later_manifest(self):
        import phase4_reconcile_r3 as r3

        manifest = {
            "amendmentR4": {},
            "amendmentR7": {},
            "amendmentR10": r11.r10.AMENDMENT,
            "amendmentR11": r11.AMENDMENT,
        }
        with patch.object(r11, "require_reconciled") as target:
            r3.require_reconciled(manifest, Path("synthetic"), {}, {})
        target.assert_called_once_with(manifest, Path("synthetic"), {}, {})
        result = subprocess.run(
            [sys.executable, str(c.DIRECTORY / "phase4_reconcile_r11.py")],
            capture_output=True,
            text=True,
            cwd=c.ROOT,
        )
        # R12 supersedes R11: the R11 entrypoint must not run against the R12 manifest.
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertFalse(json.loads(result.stdout)["completed"])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(r11.OLD_APPROVAL, handle)
        self.addCleanup(Path(handle.name).unlink)
        with self.assertRaises(ValueError):
            c.approval(c.DIRECTORY / "phase4/operation.json", Path(handle.name))


if __name__ == "__main__":
    unittest.main()
