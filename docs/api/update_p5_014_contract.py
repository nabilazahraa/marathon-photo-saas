"""Generate the next OpenAPI version for P5-014 organizer sales insights and orders.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- the event's sales summary for a date range;
- the searchable, paged order list;
- one order's details (runner, lines, payments, refunds).
Schemas are taken from the live application. No database change.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import entitlements

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = (
    "SalesRunner",
    "SalesDay",
    "SalesCurrencySummary",
    "SalesCouponSummary",
    "SalesStatusCount",
    "SalesSummary",
    "SalesOrderRow",
    "SalesOrderPage",
    "SalesOrderLine",
    "SalesPayment",
    "SalesOrderDetail",
)
STAFF_SCOPE = (
    "Verified Cognito subject -> active server membership/organization -> required same-event "
    "assignment; selectors never grant permission."
)
BILLING_ROLES = ["owner", "admin", "billing"]
EMAIL_RULE = (
    "Runner name and bib for every billing member; the runner's email only for owners and "
    "admins (null for billing members). "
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
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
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
        "members). Read only and not audited, like the roster list. " + description,
        **extra,
        "responses": {**ok, **_errors("401", "403", "404", "422", "503")},
        "x-required-roles": BILLING_ROLES,
        "x-scope-source": STAFF_SCOPE,
    }


def _date(name: str, description: str) -> dict[str, Any]:
    return {
        "name": name,
        "in": "query",
        "required": False,
        "schema": {"type": "string", "format": "date"},
        "description": description,
    }


RANGE = [
    _date("from", "First day included, in the event's time zone (2000-01-01 to 2100-12-31)."),
    _date(
        "to",
        "Last day included, in the event's time zone; 422 when before from or outside "
        "2000-01-01 to 2100-12-31.",
    ),
]


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-014 adds organizer sales insights for one event (sales, refunds, net, discounts, "
        "sales per day, coupons, buyers and unpaid checkouts, over a date range) and an order "
        "list that can be searched by runner name, bib, order number or (owners and admins) "
        "email, with each order's lines, payments and refunds."
    )
    app = FastAPI()
    app.include_router(entitlements.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in LIVE_SCHEMAS:
        spec["components"]["schemas"][name] = live[name]
    paths = spec["paths"]
    event = [_ref("parameters", "EventId")]
    paths["/organizer/events/{eventId}/sales/summary"] = {
        "get": _staff(
            "Sales insights for the event",
            "getEventSalesSummary",
            "Per currency: paid orders, sales (what runners paid), confirmed refunds of those "
            "orders (counted on the order's paid day), net, "
            "coupon discounts, average order, photos and packages sold with their list "
            "prices, and sales per day. Sales count by the day an order was paid, in the "
            "event's time zone. Also buyers (distinct runners with a paid order) against "
            "active registered runners, sales by coupon, and every order placed in the range "
            "by status, which shows unpaid checkouts.",
            {"200": _json("Sales summary.", "SalesSummary")},
            parameters=[*event, *RANGE],
        )
    }
    paths["/organizer/events/{eventId}/sales/orders"] = {
        "get": _staff(
            "Search the event's orders",
            "listEventSalesOrders",
            EMAIL_RULE + "q matches the start of the order number or bib, any part of the "
            "runner's name, or (owners and admins only) any part of the email; wildcards "
            "are matched literally and control characters are refused (422). status groups "
            "orders: paid, refunded (partly or fully) or "
            "unpaid (pending, failed or cancelled). Dates filter by when the order was "
            "placed. Newest first.",
            {"200": _json("A page of orders.", "SalesOrderPage")},
            parameters=[
                *event,
                {
                    "name": "q",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string", "maxLength": 100},
                },
                {
                    "name": "status",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "string",
                        "enum": ["all", "paid", "refunded", "unpaid"],
                        "default": "all",
                    },
                },
                *RANGE,
                {
                    "name": "limit",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25},
                },
                {
                    "name": "offset",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100000,
                        "default": 0,
                    },
                },
            ],
        )
    }
    paths["/organizer/events/{eventId}/sales/orders/{orderId}"] = {
        "get": _staff(
            "One order's details",
            "getEventSalesOrder",
            EMAIL_RULE + "Lines (with the photo for single-photo lines and whether a refund "
            "covers it), payment attempts (provider, status and amounts; provider references "
            "stay on the server) and refunds. Refunds are still requested through the "
            "existing refund route.",
            {"200": _json("Order details.", "SalesOrderDetail")},
            parameters=[*event, _ref("parameters", "OrderId")],
        )
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
