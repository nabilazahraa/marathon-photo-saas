"""Phase 2 runtime assertions against the current additive contract (P3-014).

The route test needs no database: every implemented /v1 route must appear in
the current additive OpenAPI contract with the same method. The payload test runs through the
harness and validates real Phase 2 responses against the documented response schemas.
"""

import re
from pathlib import Path
from typing import Any

import yaml
from conftest import EVENT_A, ORG_A
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator
from test_tenant_matrix import (  # noqa: F401 - fixture import
    OWNER_A_MEMBERSHIP,
    PHOTOGRAPHER_MEMBERSHIP,
    auth,
    build_tenant,
    matrix_client,
    sql,
)

from marathon_api.routers import (
    admin,
    entitlements,
    events,
    merchant_accounts,
    onboarding,
    orders,
    organizer,
    participant,
    participant_gallery,
    payment_webhooks,
    photo_emails,
    pricing,
    privacy_staff,
    public,
    roster,
    staff,
    statistics,
    support,
)

SPEC = yaml.safe_load(
    (Path(__file__).resolve().parents[3] / "docs/api/marathon_photo_openapi_v0_44.yaml").read_text()
)
COMPONENTS = SPEC["components"]


def contract_path(runtime_path: str) -> str:
    """/v1/organizer/events/{event_id} -> /organizer/events/{eventId}"""
    path = runtime_path.removeprefix("/v1")
    return re.sub(r"\{([a-z_]+)\}", lambda m: "{" + _camel(m.group(1)) + "}", path)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.title() for part in rest)


def runtime_routes() -> set[tuple[str, str]]:
    modules = (
        admin,
        entitlements,
        events,
        merchant_accounts,
        orders,
        organizer,
        onboarding,
        participant,
        participant_gallery,
        payment_webhooks,
        photo_emails,
        pricing,
        privacy_staff,
        public,
        roster,
        staff,
        statistics,
        support,
    )
    app = FastAPI()
    for module in modules:
        app.include_router(module.router)
    return {
        (method, contract_path(path))
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }


def test_every_runtime_route_is_in_the_v0_4_contract():
    documented = {
        (method, path)
        for path, item in SPEC["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }
    assert runtime_routes() - documented == set()


def test_operation_availability_matches_actual_route_inventory():
    actual = runtime_routes() | {("get", "/health/live"), ("get", "/health/ready")}
    # P5-003 replaced the last placeholder (organizer orders) with the real sales route.
    placeholders: set[tuple[str, str]] = set()
    # P4-001: participant sign-in is real, so no participant operation is test-only now.
    # P5-005: the test-mode checkout route exists only while the free test adapter runs.
    # P5-012: the PayFast simulation's pages and admin switch exist only while it runs.
    synthetic: set[tuple[str, str]] = {
        ("post", "/participant/orders/{orderId}/test-payment"),
        ("post", "/payment-simulator/Ecommerce/api/Transaction/PostTransaction"),
        ("post", "/payment-simulator/decision"),
        ("get", "/admin/payment-simulator/next-refund"),
        ("put", "/admin/payment-simulator/next-refund"),
    }
    for path, item in SPEC["paths"].items():
        for method, operation in item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            pair = (method, path)
            expected = (
                "future-phase"
                if pair not in actual
                else "placeholder"
                if pair in placeholders
                else "test-only"
                if pair in synthetic
                else "implemented"
            )
            assert operation["x-runtime-status"] == expected, pair


def test_implemented_query_parameter_schemas_match_runtime_bounds():
    # All currently bounded query parameters, plus the two UUID keyset cursors.
    from fastapi import FastAPI

    app = FastAPI()
    for module in (organizer, public, roster):
        app.include_router(module.router)
    generated = app.openapi()
    for route, method, name in [
        ("/events", "get", "name"),
        ("/events", "get", "cursor"),
        ("/events", "get", "limit"),
        ("/organizer/events", "get", "cursor"),
        ("/organizer/events/{event_id}/registrations", "get", "cursor"),
        ("/organizer/events/{event_id}/registrations", "get", "q"),
    ]:
        runtime = next(
            p["schema"]
            for p in generated["paths"][f"/v1{route}"][method]["parameters"]
            if p["name"] == name
        )
        runtime = next((s for s in runtime.get("anyOf", []) if s.get("type") != "null"), runtime)
        documented = next(
            p["schema"]
            for p in expand(SPEC["paths"][contract_path(route)][method]["parameters"])
            if p["name"] == name
        )
        for constraint in (
            "type",
            "format",
            "minLength",
            "maxLength",
            "minimum",
            "maximum",
            "default",
        ):
            assert documented.get(constraint) == runtime.get(constraint), (route, name, constraint)


def test_public_query_boundaries_match_documented_behavior(client):
    assert client.get("/v1/events", params={"name": "x" * 100}).status_code == 200
    for params in ({"name": "x" * 101}, {"cursor": "x" * 201}, {"limit": 0}, {"limit": 51}):
        response = client.get("/v1/events", params=params)
        assert response.status_code == 422
        assert set(response.json()) == {"status", "title", "code", "requestId"}


def test_contract_references_resolve_and_operation_ids_are_unique():
    def walk(value):
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                assert ref.startswith("#/"), "Contract references must stay local"
                target = SPEC
                for part in ref[2:].split("/"):
                    target = target[part.replace("~1", "/").replace("~0", "~")]
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(SPEC)
    operation_ids = [
        operation["operationId"]
        for item in SPEC["paths"].values()
        for method, operation in item.items()
        if method in {"get", "post", "put", "patch", "delete"}
    ]
    assert len(operation_ids) == len(set(operation_ids))


def test_gated_finalize_placeholder_was_replaced_by_commit_and_discard():
    paths = SPEC["paths"]
    imports = "/organizer/events/{eventId}/registrations/imports"
    assert f"{imports}/{{importId}}/finalize" not in paths
    assert "post" in paths[f"{imports}/{{importId}}/commit"]
    assert "post" in paths[f"{imports}/{{importId}}/discard"]
    assert "x-gated" not in paths[imports]["post"]


def expand(schema: Any) -> Any:
    if isinstance(schema, list):
        return [expand(value) for value in schema]
    if isinstance(schema, dict):
        if "$ref" in schema:
            kind, name = schema["$ref"].removeprefix("#/components/").split("/")
            return expand(COMPONENTS[kind][name])
        return {key: expand(value) for key, value in schema.items()}
    return schema


def response_schema(method: str, path: str, status: int) -> Any:
    operation = SPEC["paths"][path][method]
    response = expand(operation["responses"][str(status)])
    return response["content"]["application/json"]["schema"]


def request_schema(method: str, path: str) -> Any:
    operation = SPEC["paths"][path][method]
    return expand(operation["requestBody"]["content"]["application/json"]["schema"])


def assert_valid(schema: Any, payload: Any) -> None:
    errors = [str(error) for error in OAS30Validator(schema).iter_errors(payload)]
    assert errors == []


def test_request_schemas_reject_empty_and_unknown_bodies():
    for method, path in [
        ("patch", "/organizer/events/{eventId}"),
        ("patch", "/organizer/events/{eventId}/races/{raceId}"),
        ("patch", "/organizer/events/{eventId}/checkpoints/{checkpointId}"),
        ("patch", "/organizer/organizations/{organizationId}/members/{membershipId}"),
        ("put", "/organizer/events/{eventId}/pricing"),
    ]:
        validator = OAS30Validator(request_schema(method, path))
        assert not validator.is_valid({}), path
        assert not validator.is_valid({"organizationId": str(ORG_A)}), path
    pricing_schema = OAS30Validator(request_schema("put", "/organizer/events/{eventId}/pricing"))
    assert pricing_schema.is_valid({"singlePhoto": None})
    assert pricing_schema.is_valid({"allEventPhotos": {"priceMinor": 0, "currency": "PKR"}})
    assert not pricing_schema.is_valid({"singlePhoto": {"priceMinor": 1, "currency": "pkr"}})
    invite = OAS30Validator(
        request_schema("post", "/organizer/organizations/{organizationId}/invitations")
    )
    assert invite.is_valid({"email": "x@example.invalid", "role": "viewer"})
    assert not invite.is_valid({"email": "x@example.invalid", "role": "superuser"})
    runner = OAS30Validator(request_schema("post", "/organizer/events/{eventId}/registrations"))
    assert runner.is_valid({"bibNumber": "0007", "email": "x@example.invalid"})
    assert not runner.is_valid({})
    assert not runner.is_valid({"bibNumber": "1", "email": "x@example.invalid", "extra": 1})
    assert not runner.is_valid(
        {"bibNumber": "1", "email": "x@example.invalid", "status": "deleted"}
    )


def test_phase_2_payloads_match_v0_4(matrix_client):  # noqa: F811 - fixture
    try:
        _exercise_phase_2_routes(matrix_client)
    finally:
        sql("UPDATE marathon.events SET brand_primary_color=NULL WHERE id=%s", (EVENT_A,))
        sql("DELETE FROM marathon.photo_products WHERE event_id=%s", (EVENT_A,))


def _exercise_phase_2_routes(matrix_client):  # noqa: F811 - fixture
    tenant = build_tenant(matrix_client, ORG_A, EVENT_A, "owner-a", OWNER_A_MEMBERSHIP)
    e = f"/v1/organizer/events/{EVENT_A}"
    et = "/organizer/events/{eventId}"
    o = f"/v1/organizer/organizations/{ORG_A}"
    ot = "/organizer/organizations/{organizationId}"
    owner = auth("owner-a")

    def check(method, path, template, status=200, headers=owner, **kwargs):
        response = matrix_client.request(method, path, headers=headers, **kwargs)
        assert response.status_code == status, (method, template, response.status_code)
        assert_valid(response_schema(method.lower(), template, status), response.json())
        return response.json()

    check("GET", e, et)
    check("PATCH", e, et, json={"brandPrimaryColor": "#a1b2c3"})
    check("GET", f"{e}/races", f"{et}/races")
    check("PATCH", f"{e}/races/{tenant.race}", f"{et}/races/{{raceId}}", json={"sortOrder": 2})
    check(
        "PATCH",
        f"{e}/checkpoints/{tenant.checkpoint}",
        f"{et}/checkpoints/{{checkpointId}}",
        json={"distanceM": 500},
    )
    imports = f"{e}/registrations/imports"
    it = f"{et}/registrations/imports"
    check("GET", f"{imports}/{tenant.batch}", f"{it}/{{importId}}")
    check("POST", f"{imports}/{tenant.batch}/discard", f"{it}/{{importId}}/discard")
    failed = check(
        "POST",
        imports,
        it,
        status=201,
        content=b"bib,email,status,unexpected\n1,x@example.invalid,active,1\n",
        headers={**owner, "Content-Type": "text/csv"},
    )
    assert failed["status"] == "failed" and failed["errors"]
    check("GET", f"{e}/registrations", f"{et}/registrations")
    check(
        "PUT",
        f"{e}/pricing",
        f"{et}/pricing",
        json={"singlePhoto": {"priceMinor": 15000, "currency": "PKR"}},
    )
    check("GET", f"{e}/pricing", f"{et}/pricing")
    check("GET", f"{e}/usage", f"{et}/usage")
    check("GET", f"{o}/members", f"{ot}/members")
    check("GET", f"{e}/staff", f"{et}/staff")
    check(
        "PUT",
        f"{e}/staff/{PHOTOGRAPHER_MEMBERSHIP}",
        f"{et}/staff/{{membershipId}}",
        json={"eventRole": "photographer"},
    )
