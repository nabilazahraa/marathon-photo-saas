"""Additive P3-011 contract, bounded redacted payloads and stale-write inputs."""

from pathlib import Path

import yaml
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator

from marathon_api.routers import matches

API = Path(__file__).resolve().parents[3] / "docs/api"
SPEC = yaml.safe_load((API / "marathon_photo_openapi_v0_9.yaml").read_text(encoding="utf-8"))


def test_match_review_contract_preserves_all_previous_implemented_operations():
    previous = yaml.safe_load(
        (API / "marathon_photo_openapi_v0_8.yaml").read_text(encoding="utf-8")
    )
    for path, item in previous["paths"].items():
        for method, operation in item.items():
            if (
                method in {"get", "post", "put", "patch", "delete"}
                and operation["x-runtime-status"] == "implemented"
            ):
                assert SPEC["paths"][path][method] == operation
    for schema, value in previous["components"]["schemas"].items():
        assert SPEC["components"]["schemas"][schema] == value
    for schema in SPEC["components"]["schemas"].values():
        OAS30Validator.check_schema(schema)


def test_match_review_contract_rejects_missing_tokens_and_private_mutation_fields():
    schema = SPEC["components"]["schemas"]["MatchReviewRequest"]
    validator = OAS30Validator(schema)
    valid = {"expectedDecision": "candidate", "reason": "Visual review", "reviewToken": "a" * 64}
    assert validator.is_valid(valid)
    for field in ("expectedDecision", "reason", "reviewToken"):
        assert not validator.is_valid({k: v for k, v in valid.items() if k != field})
    for field in ("isActive", "reviewedByMembershipId", "organizationId", "confidence"):
        assert not validator.is_valid({**valid, field: "forged"})


def test_match_review_runtime_and_documented_bounded_queries_agree():
    app = FastAPI()
    app.include_router(matches.router)
    generated = app.openapi()
    for runtime, documented in [
        ("/events/{event_id}/matches", "/organizer/events/{eventId}/matches"),
        (
            "/events/{event_id}/matches/{match_id}/history",
            "/organizer/events/{eventId}/matches/{matchId}/history",
        ),
    ]:
        actual = {p["name"]: p["schema"] for p in generated["paths"][runtime]["get"]["parameters"]}
        expected = {p["name"]: p["schema"] for p in SPEC["paths"][documented]["get"]["parameters"]}
        for constraint in ("minimum", "maximum", "default"):
            assert actual["limit"][constraint] == expected["limit"][constraint]


def test_match_review_correction_contract_represents_pending_discovery():
    validator = OAS30Validator(SPEC["components"]["schemas"]["BibCorrectionView"])
    pending = {
        "detectedBibId": "00000000-0000-4000-8000-000000000001",
        "match": None,
        "rematchPending": True,
        "correctedAt": "2026-11-21T12:00:00Z",
    }
    assert validator.is_valid(pending)
    assert not validator.is_valid({k: v for k, v in pending.items() if k != "rematchPending"})
    assert not validator.is_valid({**pending, "match": {"decision": "approved"}})


def test_match_review_bib_search_filters_are_documented_in_v0_16():
    current = yaml.safe_load(
        (API / "marathon_photo_openapi_v0_16.yaml").read_text(encoding="utf-8")
    )
    app = FastAPI()
    app.include_router(matches.router)
    runtime = {
        p["name"] for p in app.openapi()["paths"]["/events/{event_id}/matches"]["get"]["parameters"]
    }
    documented = {
        p.get("name")
        for p in current["paths"]["/organizer/events/{eventId}/matches"]["get"]["parameters"]
    }
    assert {"photoId", "registrationId"} <= runtime & documented
