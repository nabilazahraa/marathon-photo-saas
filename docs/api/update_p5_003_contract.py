"""Generate the next OpenAPI version with live P5-003 downloads, organizer sales and refunds.

Per the P4-P6 shared contract, run at the last rebase before merge, after the P5-002
version exists: it reads the highest existing marathon_photo_openapi_v0_N.yaml and writes
v0_(N+1).
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api import entitlements_routes

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = (
    "EntitlementView",
    "EntitlementList",
    "DownloadLink",
    "RefundCreate",
    "RefundView",
    "SalesLineView",
    "SalesOrderView",
    "SalesTotal",
    "PlatformUsage",
    "EventSales",
)
STAFF_SCOPE = (
    "Verified Cognito subject -> active server membership/organization -> required same-event "
    "assignment; selectors never grant permission."
)
PARTICIPANT_SCOPE = (
    "Verified S1 session -> active server-bound event and registration; never request "
    "identity fields."
)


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


def _errors(*codes: str) -> dict[str, Any]:
    names = {
        "400": "InvalidRequest",
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "409": "Conflict",
        "422": "Unprocessable",
        "503": "FeatureUnavailable",
    }
    return {code: _ref("responses", names[code]) for code in codes}


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-003 implements entitled downloads, organizer sales and refunds. Downloads last "
        "until the gallery closes (event published); the all-event package covers photos "
        "matched later. Refunds are confirmed only by the verified provider webhook."
    )
    app = FastAPI()
    app.include_router(entitlements_routes.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in LIVE_SCHEMAS:
        spec["components"]["schemas"][name] = live[name]
    paths = spec["paths"]

    paths["/participant/entitlements"]["get"] = {
        "x-runtime-status": "implemented",
        "tags": ["ParticipantGallery"],
        "summary": "Read own live photo and package entitlements",
        "operationId": "listMyEntitlements",
        "security": [{"ParticipantSession": []}],
        "description": (
            "Only the server-bound event and registration. Lists live (not revoked, within "
            "valid_from/valid_until) entitlements and whether the gallery is open. A row "
            "never authorizes a download by itself; the download endpoint checks again."
        ),
        "responses": {
            "200": _json("Live entitlements.", "EntitlementList"),
            **_errors("401", "403", "503"),
        },
        "x-scope-source": PARTICIPANT_SCOPE,
    }

    paths["/participant/photos/{photoId}/download"]["post"] = {
        "x-runtime-status": "implemented",
        "tags": ["ParticipantGallery"],
        "summary": "Issue a short-lived signed link to a purchased original",
        "operationId": "createAuthorizedDownload",
        "security": [{"ParticipantSession": []}],
        "description": (
            "Rechecks the live session, an open gallery (event published; owner decision, "
            "7 December 2026: downloads last until the gallery closes), that the photo is "
            "published and purchasable for this registration, and a live photo or event_all "
            "entitlement (event_all also covers photos matched after purchase). Records a "
            "download event (database guard repeats the checks) and an audit entry, then "
            "returns a link valid for 120 seconds. The link, object key and URL are never "
            "logged, stored or audited. 409 gallery_closed when the event is not published; "
            "404 when the photo is not the runner's or not entitled; 503 while signed "
            "original delivery is not configured."
        ),
        "parameters": [_ref("parameters", "PhotoId")],
        "responses": {
            "200": _json("Signed link and its expiry.", "DownloadLink"),
            **_errors("401", "403", "404", "409", "422", "503"),
        },
        "x-scope-source": PARTICIPANT_SCOPE,
    }

    orders = paths["/organizer/events/{eventId}/orders"]["get"]
    paths["/organizer/events/{eventId}/orders"]["get"] = {
        "x-runtime-status": "implemented",
        "tags": ["Organizer"],
        "summary": "Event photo sales, refunds and platform usage",
        "operationId": "listOrganizerOrders",
        "security": [{"StaffJwt": []}],
        "description": (
            "Billing capability on the event. Totals per currency (gross, refunded, net over "
            "every paid and refunded order), the most recent 500 orders with their lines and "
            "refunds (ordersTruncated when more exist), and platform usage (accepted original "
            "photos) reported apart from sales."
        ),
        "parameters": [_ref("parameters", "EventId")],
        "responses": {
            "200": _json("Event sales.", "EventSales"),
            **_errors("401", "403", "404", "422", "503"),
        },
        "x-required-roles": orders["x-required-roles"],
        "x-scope-source": STAFF_SCOPE,
    }

    paths["/organizer/events/{eventId}/orders/{orderId}/refunds"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["Organizer"],
            "summary": "Request a full or partial refund of a paid order",
            "operationId": "createOrderRefund",
            "security": [{"StaffJwt": []}],
            "description": (
                "Billing capability on the event. Refunds the listed order lines, or every line "
                "not already in a live refund. Asks the provider through the payment adapter and "
                "records the refund as pending; only the verified refund webhook marks it "
                "succeeded (order becomes partially_refunded or refunded and the refunded lines' "
                "entitlements are revoked) or failed. 409 order_not_refundable unless the order "
                "is paid or partially refunded; 409 nothing_to_refund when every listed line is "
                "already refunded or not in this order; 409 payments_not_ready without an adapter."
            ),
            "parameters": [_ref("parameters", "EventId"), _ref("parameters", "OrderId")],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": _ref("schemas", "RefundCreate")}},
            },
            "responses": {
                "201": _json("Refund requested.", "RefundView"),
                **_errors("401", "403", "404", "409", "422", "503"),
            },
            "x-required-roles": orders["x-required-roles"],
            "x-scope-source": STAFF_SCOPE,
        }
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
