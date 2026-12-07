"""Generate the next OpenAPI version with the live P5-001 orders and gallery-mode schemas.

Per the P4-P6 shared contract, run at the last rebase before merge: it reads the highest
existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1), so two PRs never claim the
same version.
"""

import copy
import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api import orders_routes

HERE = Path(__file__).resolve().parent
PARTICIPANT_SCOPE = (
    "Verified participant session cookie -> live server session bound to organization, "
    "event and registration; no request field names a registration, event or price."
)
STAFF_SCOPE = (
    "Verified Cognito subject -> active server membership/organization -> required same-event "
    "assignment; selectors never grant permission."
)
REASONS = (
    "409 problem bodies carry a fixed reason code: already_owned, in_open_order, "
    "prepaid_gallery, gallery_closed, payments_not_ready, price_unavailable, "
    "order_id_reused or gallery_mode_changed."
)
SCHEMAS = (
    "OrderCreate",
    "SinglePhotoItem",
    "AllEventPhotosItem",
    "OrderCreated",
    "OrderView",
    "OrderItemView",
    "OrderList",
    "CatalogPrice",
    "CheckoutView",
    "GalleryModeUpdate",
    "GalleryModeView",
)


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def _ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def _json(name: str, description: str) -> dict:
    return {"description": description, "content": {"application/json": {"schema": _ref(name)}}}


def _errors(*codes: str) -> dict:
    names = {
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "409": "Conflict",
        "422": "Unprocessable",
        "503": "FeatureUnavailable",
    }
    return {code: {"$ref": f"#/components/responses/{names[code]}"} for code in codes}


def _participant(op: dict, **changes: object) -> dict:
    updated = {
        key: value for key, value in op.items() if key not in {"x-gated", "x-runtime-status"}
    }
    updated["x-runtime-status"] = "implemented"
    updated["security"] = [{"ParticipantSession": []}]
    updated["x-scope-source"] = PARTICIPANT_SCOPE
    updated.update(changes)
    return updated


def build() -> tuple[int, dict]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-001 implements participant orders and checkout (price, item and merchant "
        "snapshots; explicit idempotent states; duplicate-purchase prevention) and the "
        "organizer's free, prepaid or paid gallery mode. Paid mode grants nothing until a "
        "verified provider callback (P5-002)."
    )
    app = FastAPI()
    app.include_router(orders_routes.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in SCHEMAS:
        spec["components"]["schemas"][name] = live[name]

    paths = spec["paths"]
    create = paths["/participant/orders"]["post"]
    paths["/participant/orders"] = {
        "get": {
            "x-runtime-status": "implemented",
            "tags": copy.deepcopy(create["tags"]),
            "summary": "Gallery mode, prices and the participant's own orders",
            "operationId": "listParticipantOrders",
            "security": [{"ParticipantSession": []}],
            "responses": {
                "200": _json("OrderList", "Mode, active prices, ownership and own orders."),
                **_errors("401", "503"),
            },
            "description": "Read-only. Lists at most 100 own orders, newest first; never "
            "merchant or provider references.",
            "x-scope-source": PARTICIPANT_SCOPE,
        },
        "post": _participant(
            create,
            summary="Create a paid order, or claim free access in a free gallery",
            requestBody={
                "required": True,
                "content": {"application/json": {"schema": _ref("OrderCreate")}},
            },
            responses={
                "201": _json("OrderCreated", "Pending order created."),
                "200": _json(
                    "OrderCreated",
                    "Exact retry of the same orderId (same order), or free access granted.",
                ),
                **_errors("401", "403", "404", "409", "422", "503"),
            },
            description=(
                "Requires an Origin header equal to the configured web origin. The client "
                "supplies a UUIDv4 orderId (P0-007 S3): an exact retry returns 200 with the "
                "same order; changed items return 409 order_id_reused, and an id used by "
                "another runner returns a plain 409. Paid mode: prices, currency and the "
                "verified merchant account come from the organizer and are snapshotted with "
                "the item ids; the order is pending and grants nothing. Free mode: grants "
                "the free all-event entitlement once and returns no order. Prepaid mode: "
                "409 prepaid_gallery. Single photos must be published and matched to the "
                "runner by bib or face without a staff rejection; otherwise 404. Owned "
                "items are refused (already_owned); an item already in an open order is "
                "refused (in_open_order); a package over owned single photos is allowed "
                "and flagged in ownedPhotoOverlap. " + REASONS
            ),
        ),
    }
    get = paths["/participant/orders/{orderId}"]["get"]
    get["x-runtime-status"] = "implemented"
    get["responses"]["200"] = _json("OrderView", "Order owned by the current participant session.")
    get["description"] = (
        "Scoped to the session event and registration; other runners' and tenants' orders "
        "are 404. Immutable line items, orderReference and paidAt; never merchant or provider "
        "references. Entitlements are listed by P5-003."
    )
    get["x-scope-source"] = PARTICIPANT_SCOPE
    checkout = paths["/participant/orders/{orderId}/checkout"]["post"]
    paths["/participant/orders/{orderId}/checkout"]["post"] = _participant(
        checkout,
        summary="Start checkout for a pending order",
        responses={
            "200": _json("CheckoutView", "Checkout started, or its existing state."),
            **_errors("401", "403", "404", "409", "503"),
        },
        description=(
            "Requires the web Origin header. Idempotent: a started or finished checkout "
            "returns its state and changes nothing. Starting rechecks paid mode, the same "
            "verified merchant account and ownership, then records checkout as "
            "awaiting_payment. Payment instructions come from the P5-002 provider adapter; "
            "browser returns never grant access. " + REASONS
        ),
    )

    pricing = paths["/organizer/events/{eventId}/pricing"]["put"]
    staff = {
        "tags": copy.deepcopy(pricing["tags"]),
        "security": [{"StaffJwt": []}],
        "parameters": [{"$ref": "#/components/parameters/EventId"}],
        "x-required-roles": copy.deepcopy(pricing["x-required-roles"]),
        "x-scope-source": STAFF_SCOPE,
        "x-runtime-status": "implemented",
    }
    paths["/organizer/events/{eventId}/gallery-mode"] = {
        "get": {
            **copy.deepcopy(staff),
            "summary": "Read the event's gallery mode",
            "operationId": "getEventGalleryMode",
            "responses": {
                "200": _json("GalleryModeView", "Current mode."),
                **_errors("401", "403", "404", "503"),
            },
            "description": "Owners, admins and assigned billing members (FR-PAY-01).",
        },
        "put": {
            **copy.deepcopy(staff),
            "summary": "Set the event's gallery mode: free, prepaid or paid",
            "operationId": "setEventGalleryMode",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": _ref("GalleryModeUpdate")}},
            },
            "responses": {
                "200": _json("GalleryModeView", "Mode after the change."),
                **_errors("401", "403", "404", "422", "503"),
            },
            "description": (
                "Owners, admins and assigned billing members (FR-PAY-01). A change writes one "
                "event.gallery_mode_changed audit event; an unchanged mode writes nothing. "
                "Prepaid is stored as a paid event with the prepaid flag, so free grants stay "
                "impossible; switching to free clears the flag. Pending orders recheck the "
                "mode at checkout."
            ),
        },
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
