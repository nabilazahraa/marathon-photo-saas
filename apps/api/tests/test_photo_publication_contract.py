"""P3-012 additive contract, exact response compatibility and runtime input bounds."""

import runpy
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator

from marathon_api.routers import publication
from marathon_api.schemas import BulkPhotoPublicationRequest

API = Path(__file__).resolve().parents[3] / "docs/api"
SPEC = yaml.safe_load((API / "marathon_photo_openapi_v0_10.yaml").read_text(encoding="utf-8"))


def test_photo_publication_contract_preserves_previous_operations_and_schemas():
    previous = yaml.safe_load(
        (API / "marathon_photo_openapi_v0_9.yaml").read_text(encoding="utf-8")
    )
    for path, item in previous["paths"].items():
        for method, operation in item.items():
            if method in {"get", "post", "patch", "put", "delete"}:
                if operation["x-runtime-status"] == "implemented":
                    assert SPEC["paths"][path][method] == operation
                elif path != "/organizer/events/{eventId}/photos/{photoId}":
                    assert SPEC["paths"][path][method] == operation
    for name, schema in previous["components"]["schemas"].items():
        assert SPEC["components"]["schemas"][name] == schema
    for schema in SPEC["components"]["schemas"].values():
        OAS30Validator.check_schema(schema)
    individual = SPEC["paths"]["/organizer/events/{eventId}/photos/{photoId}"]["patch"]
    assert (
        individual["responses"]
        == previous["paths"]["/organizer/events/{eventId}/photos/{photoId}"]["patch"]["responses"]
    )
    assert set(individual["responses"]) >= {"204", "401", "403", "404", "409", "422", "503"}
    assert "content" not in individual["responses"]["204"]


def test_photo_publication_contract_is_reproducible_and_matches_runtime():
    assert runpy.run_path(str(API / "update_p3_012_contract.py"))["build"]() == SPEC
    app = FastAPI()
    app.include_router(publication.router)
    live = app.openapi()
    for item in live["paths"].values():
        assert "204" in item["patch"]["responses"]
        assert "content" not in item["patch"]["responses"]["204"]
    for name in ("PhotoPublicationRequest", "BulkPhotoPublicationRequest"):
        schema = dict(SPEC["components"]["schemas"][name])
        if name.startswith("Bulk"):
            schema = {**schema, "properties": {k: dict(v) for k, v in schema["properties"].items()}}
            assert schema["properties"]["photoIds"].pop("uniqueItems")
        assert schema == live["components"]["schemas"][name]


@pytest.mark.parametrize("status", ["hidden", "review", "published"])
def test_photo_publication_contract_valid_states_and_private_field_rejection(status):
    schema = SPEC["components"]["schemas"]["PhotoPublicationRequest"]
    validator = OAS30Validator(schema)
    payload = {"publicationStatus": status}
    assert validator.is_valid(payload)
    assert not validator.is_valid({})
    assert not validator.is_valid({"publicationStatus": "invalid"})
    for key in ("publishedAt", "organizationId", "actorUserId", "objectKey"):
        assert not validator.is_valid({**payload, key: "forged"})


def test_photo_publication_contract_bulk_bounds_and_duplicates():
    schema = SPEC["components"]["schemas"]["BulkPhotoPublicationRequest"]
    validator = OAS30Validator(schema)
    payload = {"publicationStatus": "review", "photoIds": [str(uuid4())]}
    assert validator.is_valid(payload)
    for ids in ([], payload["photoIds"] * 2, [str(uuid4()) for _ in range(101)]):
        assert not validator.is_valid({**payload, "photoIds": ids})
        with pytest.raises(ValueError):
            BulkPhotoPublicationRequest.model_validate({**payload, "photoIds": ids})


@pytest.mark.parametrize("suffix", ["/{photoId}", "/publication"])
def test_photo_publication_contract_owner_admin_scope(suffix):
    operation = SPEC["paths"][f"/organizer/events/{{eventId}}/photos{suffix}"]["patch"]
    assert operation["x-required-roles"] == {
        "organization": ["owner", "admin"],
        "event": [],
    }
    assert operation["x-scope-source"] == (
        "Verified Cognito subject -> active application user, organization and owner/admin "
        "membership -> organization-wide event review authority; no separate event assignment "
        "is required for owners/admins. Event and photo must belong to that organization; "
        "selectors never grant permission."
    )
