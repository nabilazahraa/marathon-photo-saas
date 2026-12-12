"""Checks for the P4-007 branding release templates (no AWS calls)."""

from __future__ import annotations

import copy
import json
import unittest

import branding_templates as bt


class BrandingTemplates(unittest.TestCase):
    def test_committed_outputs_are_current(self) -> None:
        for name, data in bt.build().items():
            self.assertEqual(bt.output_path(name).read_bytes(), data, name)

    def test_only_branding_statements_are_added(self) -> None:
        bases = bt.load_bases()
        outputs = bt.prepare(bases)
        bt.verify(bases, outputs)
        self.assertEqual(outputs["HostedRuntime"], bases["HostedRuntime"])
        boundary = bt.statements(outputs["SecurityFoundation"]["Resources"]["RuntimeBoundary"])
        branding = [s for s in boundary if s.get("Sid") == bt.SID]
        self.assertEqual(branding, [bt.BOUNDARY_BRANDING])
        api = bt.statements(outputs["Application"]["Resources"][bt.API_POLICY])
        self.assertEqual([s for s in api if s.get("Sid") == bt.SID], [bt.API_BRANDING])

    def test_branding_grants_never_reach_originals_or_other_actions(self) -> None:
        for statement in (bt.BOUNDARY_BRANDING, bt.API_BRANDING):
            text = json.dumps(statement)
            self.assertEqual(statement["Effect"], "Allow")
            self.assertEqual(sorted(statement["Action"]), ["s3:GetObject", "s3:PutObject"])
            self.assertIn("/branding/*", text)
            self.assertNotIn("originals/*", text.replace("originals*/branding", ""))
            self.assertNotIn("previews", text)
        self.assertEqual(bt.BOUNDARY_BRANDING["Condition"], bt.OWN_BUCKETS)

    def test_api_original_read_deny_is_kept(self) -> None:
        outputs = bt.prepare(bt.load_bases())
        api = bt.statements(outputs["Application"]["Resources"][bt.API_POLICY])
        self.assertIn(bt.ORIGINALS_READ_DENY, api)

    def test_extra_change_is_refused(self) -> None:
        bases = bt.load_bases()
        outputs = bt.prepare(bases)
        tampered = copy.deepcopy(outputs)
        bt.statements(tampered["Application"]["Resources"][bt.API_POLICY])[-1]["Effect"] = "Deny"
        with self.assertRaises(AssertionError):
            bt.verify(bases, tampered)
        tampered = copy.deepcopy(outputs)
        tampered["HostedRuntime"]["Resources"]["Extra"] = {"Type": "AWS::SQS::Queue"}
        with self.assertRaises(AssertionError):
            bt.verify(bases, tampered)

    def test_runtime_boundary_keeps_quota_room(self) -> None:
        outputs = bt.prepare(bt.load_bases())
        used = bt.boundary_characters(outputs["SecurityFoundation"])
        self.assertLessEqual(used + bt.ADDRESS_RESERVE, bt.POLICY_QUOTA)

    def test_p4_012_person_labels_are_kept(self) -> None:
        outputs = bt.prepare(bt.load_bases())
        boundary = bt.statements(outputs["SecurityFoundation"]["Resources"]["RuntimeBoundary"])
        self.assertEqual([s["Sid"] for s in boundary].count("PersonLabels"), 1)

    def test_changed_base_is_refused(self) -> None:
        original = dict(bt.BASES)
        try:
            bt.BASES["Application"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "base_hash_mismatch:Application"):
                bt.load_bases()
        finally:
            bt.BASES.clear()
            bt.BASES.update(original)


if __name__ == "__main__":
    unittest.main()
