"""Generate the next OpenAPI version for P5-013 organizer coupons.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- organizer coupon routes (list, create, turn on/off, list codes);
- the runner's coupon check;
- couponCode on order creation, and the coupon and discount on order and sales views.
Schemas are taken from the live application.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import entitlements, orders

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = (
    "CouponCreate",
    "CouponUpdate",
    "CouponView",
    "CouponList",
    "CouponCodeView",
    "CouponCodeList",
    "CouponCheck",
    "CouponQuote",
    "OrderCreate",
    "OrderCoupon",
    "OrderView",
    "SalesOrderView",
)
STAFF_SCOPE = (
    "Verified Cognito subject -> active server membership/organization -> required same-event "
    "assignment; selectors never grant permission."
)
PARTICIPANT_SCOPE = (
    "Verified S1 session -> active server-bound event and registration; never request "
    "identity fields."
)
BILLING_ROLES = ["owner", "admin", "billing"]


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def _ref(kind: str, name: str) -> dict[str, str]:
    return {"$ref": f"#/components/{kind}/{name}"}


def _json(description: str, schema: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": _ref("schemas", schema)}},
    }


def _body(schema: str) -> dict[str, Any]:
    return {"required": True, "content": {"application/json": {"schema": _ref("schemas", schema)}}}


def _errors(*codes: str) -> dict[str, Any]:
    names = {
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "409": "Conflict",
        "422": "Unprocessable",
        "503": "FeatureUnavailable",
    }
    return {code: _ref("responses", names[code]) for code in codes}


def _staff(
    summary: str, operation_id: str, description: str, ok: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    return {
        "x-runtime-status": "implemented",
        "tags": ["Organizer"],
        "summary": summary,
        "operationId": operation_id,
        "security": [{"StaffJwt": []}],
        "description": "Billing capability on the event (owners, admins, assigned billing "
        "members). " + description,
        **extra,
        "responses": {**ok, **_errors("401", "403", "404", "409", "422", "503")},
        "x-required-roles": BILLING_ROLES,
        "x-scope-source": STAFF_SCOPE,
    }


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-013 adds organizer coupons: 10% to 100% off, shared codes or single-use batches, "
        "for single photos, the package or both, with an optional expiry and use cap; each "
        "runner uses a coupon once and a 100% coupon unlocks the photos with no payment."
    )
    app = FastAPI()
    app.include_router(orders.router)
    app.include_router(entitlements.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in LIVE_SCHEMAS:
        spec["components"]["schemas"][name] = live[name]
    spec["components"]["parameters"]["CouponId"] = {
        "in": "path",
        "name": "couponId",
        "required": True,
        "schema": {"type": "string", "format": "uuid"},
    }
    paths = spec["paths"]
    event = [_ref("parameters", "EventId")]
    coupon = [*event, _ref("parameters", "CouponId")]
    paths["/organizer/events/{eventId}/coupons"] = {
        "get": _staff(
            "List the event's coupons",
            "listEventCoupons",
            "Newest first, at most 200. A shared coupon shows its code; used counts orders "
            "paid (or later refunded) with it, reserved counts unpaid orders still holding a "
            "use.",
            {"200": _json("Coupons.", "CouponList")},
            parameters=event,
        ),
        "post": _staff(
            "Create a coupon",
            "createEventCoupon",
            "percentOff is 10, 20, ... or 100. A shared coupon has one code (typed, or "
            "generated when code is left out); a single-use coupon is a batch of count "
            "generated codes (1 to 1000), each usable once. Codes are case-insensitive "
            "(spaces and hyphens are dropped) and unique in the event; 409 when a typed code "
            "is taken. Codes are never written to audit records.",
            {"201": _json("Created.", "CouponView")},
            parameters=event,
            requestBody=_body("CouponCreate"),
        ),
    }
    paths["/organizer/events/{eventId}/coupons/{couponId}"] = {
        "put": _staff(
            "Turn a coupon on or off",
            "updateEventCoupon",
            "Only the on/off switch changes after creation. Orders already placed keep their "
            "discount.",
            {"200": _json("Coupon.", "CouponView")},
            parameters=coupon,
            requestBody=_body("CouponUpdate"),
        )
    }
    paths["/organizer/events/{eventId}/coupons/{couponId}/codes"] = {
        "get": _staff(
            "List a coupon's codes",
            "listEventCouponCodes",
            "Each code with its status: unused, reserved (an unpaid order holds it) or used.",
            {"200": _json("Codes.", "CouponCodeList")},
            parameters=coupon,
        )
    }
    paths["/participant/coupons/check"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["ParticipantGallery"],
            "summary": "Check what a coupon code gives this runner",
            "operationId": "checkCoupon",
            "security": [{"ParticipantSession": []}],
            "description": (
                "Rechecks the live session and the site Origin; paid galleries only. Nothing "
                "is reserved: the order prices the coupon again. 409 reasons: coupon_invalid "
                "(unknown or turned off; counts against the runner's limit of 10 wrong codes "
                "an hour), coupon_rate_limited, coupon_expired, coupon_used_up, "
                "coupon_already_used, gallery_closed, gallery_mode_changed."
            ),
            "requestBody": _body("CouponCheck"),
            "responses": {
                "200": _json("What the coupon gives.", "CouponQuote"),
                **_errors("401", "403", "409", "422", "503"),
            },
            "x-scope-source": PARTICIPANT_SCOPE,
        }
    }
    create = paths["/participant/orders"]["post"]
    create["description"] = (
        create.get("description", "").rstrip()
        + " P5-013: couponCode applies an organizer coupon (one per order, once per runner) to "
        "the lines it covers; totalMinor is what the runner pays and the discount rounds "
        "down. A coupon that covers the whole order makes it paid at once with no payment "
        "(accessGranted true). 409 reasons add coupon_invalid, coupon_rate_limited, "
        "coupon_expired, coupon_used_up, coupon_already_used and coupon_not_applicable."
    ).strip()
    checkout = paths["/participant/orders/{orderId}/checkout"]["post"]
    checkout["description"] = (
        checkout.get("description", "").rstrip()
        + " P5-013: 409 coupon_hold_expired when a coupon order was placed more than 30 "
        "minutes ago and never started checkout; placing the order again replaces it."
    ).strip()
    refunds = paths["/organizer/events/{eventId}/orders/{orderId}/refunds"]["post"]
    refunds["description"] = (
        refunds.get("description", "").rstrip()
        + " P5-013: a coupon order is refunded in full only, for what was paid (409 "
        "coupon_full_refund_only)."
    ).strip()
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
