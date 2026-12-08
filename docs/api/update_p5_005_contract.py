"""Generate the next OpenAPI version for P5-005: platform collection and organizer payouts.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1). Owner
decision (nabilazahraa, 8 December 2026): runners' payments land in the platform's account;
every sale belongs to the organizer; platform admins record manual payouts.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import merchant_accounts

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = (
    "EventPaymentsUpdate",
    "EventPaymentsView",
    "BalanceView",
    "PayoutView",
    "OrganizerPayouts",
    "PayoutCreate",
)
STAFF_SCOPE = (
    "Verified Cognito subject -> active server membership/organization -> required same-event "
    "assignment; selectors never grant permission."
)
ORG_SCOPE = (
    "Verified Cognito subject -> active server membership in the organization with role "
    "owner, admin or billing; selectors never grant permission."
)
ADMIN_SCOPE = (
    "Verified Cognito subject -> active platform admin, checked inside the database function."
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
        " P5-005 collects runners' payments in the platform's account (Easypaisa after the "
        "demo; test mode until then): organizers turn selling on per event, see their "
        "balance, and platform admins record manual payouts."
    )
    app = FastAPI()
    app.include_router(merchant_accounts.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in LIVE_SCHEMAS:
        spec["components"]["schemas"][name] = live[name]
    paths = spec["paths"]
    billing = {"organization": ["owner", "admin", "billing"], "event": []}

    paths["/organizer/events/{eventId}/payments"] = {
        "get": {
            "x-runtime-status": "implemented",
            "tags": ["Organizer"],
            "summary": "Whether the event sells photos, collected in the platform's account",
            "operationId": "getEventPayments",
            "security": [{"StaffJwt": []}],
            "parameters": [_ref("parameters", "EventId")],
            "responses": {
                "200": _json("Selling state.", "EventPaymentsView"),
                **_errors("401", "403", "404", "422", "503"),
            },
            "x-required-roles": billing,
            "x-scope-source": STAFF_SCOPE,
        },
        "put": {
            "x-runtime-status": "implemented",
            "tags": ["Organizer"],
            "summary": "Turn selling on or off for an event",
            "operationId": "setEventPayments",
            "security": [{"StaffJwt": []}],
            "description": (
                "Billing capability on the event. Payments land in the platform's account "
                "(owner decision, 8 December 2026); turning selling on creates the "
                "organization's platform collection account once. 409 payments_not_ready "
                "without a payment provider; 409 currency_mismatch when active prices are in "
                "another currency."
            ),
            "parameters": [_ref("parameters", "EventId")],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": _ref("schemas", "EventPaymentsUpdate")}},
            },
            "responses": {
                "200": _json("Selling state.", "EventPaymentsView"),
                **_errors("401", "403", "404", "409", "422", "503"),
            },
            "x-required-roles": billing,
            "x-scope-source": STAFF_SCOPE,
        },
    }

    paths["/organizer/organizations/{organizationId}/payouts"] = {
        "get": {
            "x-runtime-status": "implemented",
            "tags": ["Organizer"],
            "summary": "What the platform owes the organization, and payouts made",
            "operationId": "getOrganizerPayouts",
            "security": [{"StaffJwt": []}],
            "description": (
                "Owners, admins and billing members. Per currency: paid sales, succeeded "
                "refunds, recorded payouts and the balance. Platform photo fees are invoiced "
                "separately (P5-004)."
            ),
            "parameters": [_ref("parameters", "OrganizationId")],
            "responses": {
                "200": _json("Balances and payouts.", "OrganizerPayouts"),
                **_errors("401", "403", "422", "503"),
            },
            "x-required-roles": {"organization": ["owner", "admin", "billing"]},
            "x-scope-source": ORG_SCOPE,
        }
    }

    paths["/admin/organizations/{organizationId}/payouts"] = {
        "get": {
            "x-runtime-status": "implemented",
            "tags": ["PlatformAdmin"],
            "summary": "An organization's balance and payouts",
            "operationId": "getPlatformOrganizerPayouts",
            "security": [{"StaffJwt": []}],
            "parameters": [_ref("parameters", "OrganizationId")],
            "responses": {
                "200": _json("Balances and payouts.", "OrganizerPayouts"),
                **_errors("401", "403", "404", "422", "503"),
            },
            "x-required-roles": {"platformAdmin": True},
            "x-scope-source": ADMIN_SCOPE,
        },
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["PlatformAdmin"],
            "summary": "Record a bank transfer paid to the organization",
            "operationId": "recordPlatformOrganizerPayout",
            "security": [{"StaffJwt": []}],
            "description": (
                "Platform admins only. Never above the balance minus requested or pending "
                "refunds in that currency (409); audited without the transfer reference."
            ),
            "parameters": [_ref("parameters", "OrganizationId")],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": _ref("schemas", "PayoutCreate")}},
            },
            "responses": {
                "201": _json("Payout recorded.", "PayoutView"),
                **_errors("401", "403", "404", "409", "422", "503"),
            },
            "x-required-roles": {"platformAdmin": True},
            "x-scope-source": ADMIN_SCOPE,
        },
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
