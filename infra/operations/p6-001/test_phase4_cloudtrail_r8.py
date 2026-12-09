"""Exercise real diagnostic client/paginator with botocore transport stubs."""

import json
import unittest
from unittest.mock import patch

import boto3
import phase4_contract as c
import phase4_diagnostics as diag
import phase4_reconcile_r8 as r8
import test_phase4_compact_r7 as prior
from botocore.stub import Stubber


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.sdk = boto3.Session(
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        self.client = self.sdk.client("cloudtrail")
        self.stub = Stubber(self.client)
        self.addCleanup(self.stub.deactivate)
        self.stub.activate()
        # Only transport construction is supplied; both real wrappers and real SDK paginator run.
        self.patch = patch.object(self.sdk, "client", return_value=self.client)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        diag.set_stage("recovery")
        self.addCleanup(diag.set_stage, "offline")
        self.session = diag.DiagnosticSession(self.sdk)

    def test_direct_lookup_and_multipage_paginator_are_allowlisted_and_labelled(self):
        self.assertEqual(diag.METHODS["cloudtrail"], {"lookup_events"})
        self.assertIn("cloudtrail.lookup_events", diag.LABELS)
        self.stub.add_response("lookup_events", {"Events": []}, {})
        self.assertEqual(self.session.client("cloudtrail").lookup_events()["Events"], [])
        self.stub.add_response("lookup_events", {"Events": [], "NextToken": "synthetic"}, {})
        self.stub.add_response("lookup_events", {"Events": []}, {"NextToken": "synthetic"})
        self.assertEqual(
            len(list(self.session.client("cloudtrail").get_paginator("lookup_events").paginate())),
            2,
        )
        self.stub.assert_no_pending_responses()

    def test_paginator_error_is_sanitized_and_other_cloudtrail_operations_denied(self):
        self.stub.add_client_error(
            "lookup_events",
            service_error_code="AccessDeniedException",
            service_message="synthetic-private-do-not-emit",
            expected_params={},
        )
        with self.assertRaises(Exception) as error:
            list(self.session.client("cloudtrail").get_paginator("lookup_events").paginate())
        report = diag.failure_report(error.exception)
        self.assertEqual(report["operation"], "cloudtrail.lookup_events")
        self.assertEqual(report["errorCode"], "AccessDeniedException")
        self.assertNotIn("synthetic-private", json.dumps(report))
        with self.assertRaises(ValueError):
            self.session.client("cloudtrail").start_logging()
        with self.assertRaises(ValueError):
            self.session.client("cloudtrail").get_paginator("describe_trails")

    def test_real_failed_write_preflight_reaches_lookup_through_diagnostic_session(self):
        # The exact preflight uses a real DiagnosticSession for its CloudTrail leg.
        from phase4_reconcile_r7 import failed_write_preflight

        m = json.loads((c.DIRECTORY / "phase4/operation.json").read_bytes())

        arn = m["prerequisites"]["hostedBoundaryArn"]
        baseline = r8.r7.r6.baseline()["managed"][arn]
        document = json.loads(
            r8.r7.r6.old_blob(r8.r7.r6.r4.PREFIX + "phase4/hosted-execution-boundary.policy.json")
        )
        # Installed baseline predates R6: fetch the exact frozen original document.
        import subprocess

        document = json.loads(
            subprocess.run(
                [
                    "git",
                    "show",
                    r8.r7.r6.OLD_HEAD
                    + ":"
                    + r8.r7.r6.r4.PREFIX
                    + "phase4/hosted-execution-boundary.policy.json",
                ],
                cwd=c.ROOT,
                capture_output=True,
                check=True,
            ).stdout
        )
        # IAM schema stubs are supplied via the real SDK; hash baseline must match this document.
        self.assertEqual(c.sha(c.canonical(document)), baseline["sha256"])
        from unittest.mock import Mock

        # Keep unrelated IAM transport synthetic; CloudTrail uses the real wrapper.
        metadata = Mock()
        metadata.get_policy.return_value = {
            "Policy": {"DefaultVersionId": baseline["defaultVersion"]}
        }
        metadata.list_policy_versions.return_value = {
            "Versions": [{"VersionId": v} for v in baseline["versions"]],
            "IsTruncated": False,
        }
        metadata.get_policy_version.return_value = {"PolicyVersion": {"Document": document}}
        metadata.get_role_policy.return_value = {
            "PolicyDocument": json.loads(
                r8.r7.r6.old_blob(r8.r7.r6.r4.PREFIX + "phase4/hosted-execution-read.policy.json")
            )
        }
        self.patch.stop()
        with patch.object(
            self.sdk,
            "client",
            side_effect=lambda service, **kw: metadata if service == "iam" else self.client,
        ):
            event = {
                "eventSource": "iam.amazonaws.com",
                "eventName": "CreatePolicyVersion",
                "errorCode": "LimitExceededException",
                "requestID": "b8ff156a-63e1-4c68-8b6d-3636b4dc2b4e",
                "recipientAccountId": c.ACCOUNT,
                "requestParameters": {"policyArn": arn},
            }
            self.stub.add_response(
                "lookup_events",
                {
                    "Events": [
                        {
                            "EventId": r8.r7.AMENDMENT["cloudTrailEventId"],
                            "CloudTrailEvent": json.dumps(event),
                        }
                    ]
                },
                {
                    "LookupAttributes": [
                        {
                            "AttributeKey": "EventId",
                            "AttributeValue": r8.r7.AMENDMENT["cloudTrailEventId"],
                        }
                    ]
                },
            )
            failed_write_preflight(self.session, None, m)


class HistoryTests(unittest.TestCase):
    def test_r7_approval_preserved_and_absent_continuation_required(self):
        base = prior.RecoveryTests()
        base.setUp()
        self.addCleanup(base.doCleanups)
        file = base.tools / "phase4-approval-r7.json"
        raw = c.canonical(r8.OLD_APPROVAL) + b"\n"
        file.write_bytes(raw)
        with patch.object(r8, "OLD_APPROVAL_HASH", c.sha(raw)):
            state = r8.reconcile(
                base.tools,
                base.password,
                "e" * 64,
                {"reference": r8.REFERENCE, "approvedHead": "b" * 40},
                lambda s: None,
            )
            self.assertEqual(file.read_bytes(), raw)
            self.assertEqual(state["reconciliationR8"], r8.HISTORY)
            self.assertFalse((base.tools / r8.r7.NEW_STATE).exists())
            r8.r7.require_reconciled(
                {"amendmentR7": r8.r7.AMENDMENT, "amendmentR8": r8.AMENDMENT},
                base.tools / r8.NEW_STATE,
                state,
                {"reference": r8.REFERENCE, "approvedHead": "b" * 40},
            )
            (base.tools / r8.r7.NEW_STATE).write_bytes(b"synthetic")
            with self.assertRaises(ValueError):
                r8.reconcile(
                    base.tools,
                    base.password,
                    "e" * 64,
                    {"reference": r8.REFERENCE, "approvedHead": "b" * 40},
                    lambda s: None,
                )


if __name__ == "__main__":
    unittest.main()
