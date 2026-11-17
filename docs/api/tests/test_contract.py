"""Contract regressions; these do not claim runtime authorization is implemented."""

import re
import unittest
from pathlib import Path

import yaml
from openapi_schema_validator import OAS30Validator

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "docs/api"
SPEC = yaml.safe_load((API / "marathon_photo_openapi_v0_2.yaml").read_text())
OLD = yaml.safe_load((API / "marathon_photo_openapi_v0_1.yaml").read_text())
SCHEMAS = SPEC["components"]["schemas"]
METHODS = {"get", "post", "put", "patch", "delete"}


def operations(spec=SPEC):
    return {
        op["operationId"]: (path, method, op)
        for path, item in spec["paths"].items()
        for method, op in item.items()
        if method in METHODS
    }


def expand(schema):
    """Resolve local schema refs for payload validation without remote network IO."""
    if isinstance(schema, list):
        return [expand(value) for value in schema]
    if isinstance(schema, dict):
        if "$ref" in schema:
            prefix = "#/components/schemas/"
            assert schema["$ref"].startswith(prefix)
            return expand(SCHEMAS[schema["$ref"][len(prefix) :]])
        return {key: expand(value) for key, value in schema.items()}
    return schema


class ContractTests(unittest.TestCase):
    def validate_payload(self, name, payload, valid=True):
        errors = list(OAS30Validator(expand(SCHEMAS[name])).iter_errors(payload))
        self.assertEqual(not errors, valid, [str(error) for error in errors])

    def test_bibs_preserve_text_and_reject_numeric_or_untrimmed_values(self):
        for value in ["0001", "A-001", "1", "1 2"]:
            with self.subTest(value=value):
                self.validate_payload("BibNumber", value)
        for value in [1, "", " ", " 0001", "0001 "]:
            with self.subTest(value=value):
                self.validate_payload("BibNumber", value, False)

    def test_currency_slug_and_confidence_boundaries(self):
        for name, good, bad in [
            ("Currency", ["PKR", "USD"], ["pkr", "PK", "PKRR", 123]),
            ("Slug", ["race-2026", "a"], ["Race", "race_1", "-race", "race--1"]),
            ("Confidence", [0, 99.25, 100], [-1, 100.01, 0.001, "99.25"]),
        ]:
            for value in good:
                self.validate_payload(name, value)
            for value in bad:
                self.validate_payload(name, value, False)

    def test_challenge_cannot_supply_participant_identity(self):
        payload = {
            "eventId": "10000000-0000-4000-8000-000000000001",
            "bibNumber": "0001",
            "registeredEmail": "runner@example.invalid",
        }
        self.validate_payload("MagicLinkRequest", payload)
        for field in ["registrationId", "organizationId", "verified", "sessionTokenHash"]:
            self.validate_payload("MagicLinkRequest", {**payload, field: "untrusted"}, False)
        self.validate_payload("MagicLinkRequest", {**payload, "bibNumber": 1}, False)
        self.validate_payload("MagicLinkRequest", {**payload, "purpose": "enrollment"}, False)

    def test_upload_batch_requires_client_id_and_valid_checksum_hint(self):
        file = {"filename": "synthetic.jpg", "byteSize": 1, "sha256Hex": "a" * 64}
        batch = {"batchId": "10000000-0000-4000-8000-000000000001", "files": [file]}
        self.validate_payload("CreateUploadBatch", batch)
        self.validate_payload("CreateUploadBatch", {"files": [file]}, False)
        self.validate_payload("CreateUploadBatch", {**batch, "organizationId": "forged"}, False)
        for changed in [{**file, "byteSize": 0}, {**file, "sha256Hex": "g" * 64}]:
            self.validate_payload("CreateUploadBatch", {**batch, "files": [changed]}, False)

    def test_review_requires_concurrency_token_and_server_owned_actor(self):
        payload = {
            "decision": "candidate",
            "reviewReason": "Recheck evidence",
            "expectedReviewToken": "opaque-state-token",
        }
        self.validate_payload("ReviewMatch", payload)
        self.validate_payload("ReviewMatch", {"decision": "approved"}, False)
        self.validate_payload("ReviewMatch", {**payload, "reviewedByMembershipId": "forged"}, False)
        self.validate_payload("ReviewMatch", {**payload, "reviewedAt": "forged"}, False)

    def test_initial_match_history_accepts_null_previous_decision(self):
        payload = {
            "reviewId": "10000000-0000-4000-8000-000000000001",
            "fromDecision": None,
            "toDecision": "candidate",
            "recordedAt": "2026-11-17T00:00:00Z",
        }
        self.validate_payload("MatchReview", payload)
        self.validate_payload("MatchReview", {**payload, "fromDecision": "unknown"}, False)
        self.validate_payload("MatchReview", {**payload, "toDecision": None}, False)

    def test_event_patch_rejects_unapproved_lifecycle_and_timestamp_fields(self):
        patch = operations()["updateOrganizerEvent"][2]
        schema = patch["requestBody"]["content"]["application/json"]["schema"]
        validator = OAS30Validator(expand(schema))
        self.assertTrue(validator.is_valid({"name": "Test event"}))
        for payload in [
            {},
            {"status": "published"},
            {"galleryMode": "free"},
            {"publishedAt": "2026-11-17T00:00:00Z"},
            {"organizationId": "forged"},
        ]:
            self.assertFalse(validator.is_valid(payload), payload)

    def test_protected_operations_have_explicit_identity_and_scope_metadata(self):
        for operation_id, (path, method, op) in operations().items():
            with self.subTest(operation=operation_id):
                if path.startswith(("/organizer/", "/admin/")):
                    self.assertEqual(op["security"], [{"StaffJwt": []}])
                    self.assertIn("x-required-roles", op)
                    self.assertIn("x-scope-source", op)
                    for status in ["401", "403", "404"]:
                        self.assertIn(status, op["responses"])
                elif path.startswith("/participant/") and not path.startswith("/participant/auth/"):
                    self.assertEqual(op["security"], [{"ParticipantSession": []}])
                    self.assertIn("x-scope-source", op)

    def test_photographer_has_no_roster_review_or_commerce_routes(self):
        restricted = [
            "createRosterImport",
            "finalizeRosterImport",
            "getRosterImportStatus",
            "listPhotoMatches",
            "reviewPhotoMatch",
            "listPhotoMatchReviews",
            "correctDetectedBib",
            "createManualPhotoMatch",
            "listOrganizerPhotos",
            "setEventPhotoPricing",
            "getEventUsage",
            "listOrganizerOrders",
        ]
        for operation_id in restricted:
            roles = operations()[operation_id][2]["x-required-roles"]
            self.assertNotIn("photographer", roles["organization"], operation_id)
            self.assertNotIn("viewer", roles["organization"], operation_id)
        roles = operations()["createPhotoUploadBatch"][2]["x-required-roles"]
        self.assertIn("photographer", roles["organization"])
        self.assertIn("photographer", roles["assignmentRequiredFor"])
        self.assertIn("photographer", roles["event"])
        self.assertIn("own", roles["uploaderScope"])

    def test_gated_features_have_no_success_or_upload_payload(self):
        for operation_id, (_, _, op) in operations().items():
            if "x-gated" in op:
                with self.subTest(operation=operation_id):
                    self.assertIn("503", op["responses"])
                    self.assertFalse(any(status.startswith("2") for status in op["responses"]))
                    self.assertNotIn("requestBody", op)
                    self.assertEqual(op["x-gated"]["owner"], "nabilazahraa")
                    self.assertTrue(op["x-gated"]["requires"])
        for operation_id in [
            "createFaceSearchUpload",
            "executeVerifiedFaceSearch",
            "recordParticipantConsent",
            "createFaceEnrollment",
            "getFaceSearchRequest",
            "setEventAiConfiguration",
        ]:
            self.assertIn("biometric_policy", operations()[operation_id][2]["x-gated"]["requires"])

    def test_public_events_cannot_be_archived_and_private_keys_are_not_payload_fields(self):
        event = {
            "id": "10000000-0000-4000-8000-000000000001",
            "name": "Synthetic event",
            "status": "published",
            "galleryMode": "free",
        }
        self.validate_payload("PublicEvent", event)
        self.validate_payload("PublicEvent", {**event, "status": "archived"}, False)
        forbidden = {
            "originalObjectKey",
            "privateObjectKey",
            "queryObjectKey",
            "tokenHash",
            "sessionTokenHash",
            "providerFaceReference",
            "providerMerchantReference",
        }

        def inspect(value):
            if isinstance(value, dict):
                self.assertFalse(forbidden.intersection(value.get("properties", {})))
                for child in value.values():
                    inspect(child)
            elif isinstance(value, list):
                for child in value:
                    inspect(child)

        inspect(SPEC)
        self.assertNotIn("entitlementsActive", SCHEMAS["Order"]["properties"])
        self.assertNotIn(
            "Idempotency-Key",
            (API / "marathon_photo_openapi_v0_2.yaml").read_text().split("components:")[1],
        )

    def test_all_legacy_operations_and_decisions_have_a_gap_disposition(self):
        ledger = (API / "openapi-v0.2-reconciliation.md").read_text()
        recorded = re.findall(r"^\| (\d+) \| ([A-Za-z]+) \|", ledger, re.MULTILINE)
        self.assertEqual([int(number) for number, _ in recorded], list(range(1, 34)))
        self.assertEqual({name for _, name in recorded}, set(operations(OLD)))
        self.assertTrue(set(operations(OLD)).issubset(operations()))
        for prefix, count in [("X", 6), ("S", 12)]:
            for number in range(1, count + 1):
                self.assertRegex(ledger, rf"(?m)^\| {prefix}{number} \|")


if __name__ == "__main__":
    unittest.main()
