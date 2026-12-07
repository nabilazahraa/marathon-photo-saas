"""Generate the next OpenAPI version with the live P5-002 payment webhook and checkout.

Per the P4-P6 shared contract, run at the last rebase before merge, after
update_p5_001_contract.py if that version has not been generated yet: it reads the
highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1).
"""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api import orders_routes, payment_webhook_routes

HERE = Path(__file__).resolve().parent


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def _response(code: str) -> dict:
    names = {"400": "InvalidRequest", "404": "NotFound", "413": "PayloadTooLarge"}
    return {"$ref": f"#/components/responses/{names[code]}"}


def build() -> tuple[int, dict]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-002 implements the verified payment webhook and opens the provider payment at "
        "checkout. Only a verified provider callback marks an order paid and grants "
        "entitlements; the provider is not chosen yet, so only the free test-mode adapter "
        "exists (test or an explicitly flagged development stack, never production)."
    )
    app = FastAPI()
    app.include_router(orders_routes.router)
    app.include_router(payment_webhook_routes.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in ("CheckoutView", "WebhookAck"):
        spec["components"]["schemas"][name] = live[name]

    path = "/webhooks/payments/{provider}/{merchantLocator}"
    old = spec["paths"][path]["post"]
    operation = {
        key: value for key, value in old.items() if key not in {"x-gated", "x-runtime-status"}
    }
    operation["x-runtime-status"] = "implemented"
    operation["security"] = []
    operation["summary"] = "Receive a signed payment provider event for one merchant"
    operation["description"] = (
        "No Cognito or participant session. The merchantLocator is a server-signed S1 "
        "locator for (organization, merchant account, webhook endpoint) issued once per "
        "endpoint; only a hash of its secret is stored, and replacing the endpoint revokes "
        "the old URL. Order of checks: verify the locator and take tenant context from it; "
        "match the live endpoint by secret hash; verify the provider signature and a "
        "300-second replay window; match the merchant reference, payment attempt, amount "
        "and currency to stored data; apply the event once (provider event references are "
        "unique per merchant and the payment attempt row lock serializes concurrent "
        "deliveries). payment.succeeded marks the order paid and grants one purchase "
        "entitlement per order item; payment.failed and payment.cancelled move the attempt "
        "and order to failed or cancelled and grant nothing. A capture that cannot pay its "
        "order (a second provider payment, or a capture after failure) is recorded for "
        "refund. A verified event whose amount, currency or attempt disagrees is stored as "
        "rejected and changes nothing. Bodies, signatures and locators never appear in logs "
        "or errors. Failures return a generic problem body: 404 for locator or endpoint "
        "failures, 400 for signature, replay or event-matching failures. A verified capture "
        "whose amount or currency differs is stored as rejected and recorded for refund. "
        "Body limit 64 KiB."
    )
    operation["requestBody"] = {
        "required": True,
        "description": "Provider event, verified byte for byte against the provider signature.",
        "content": {"application/json": {"schema": {"type": "object"}}},
    }
    operation["responses"] = {
        "200": {
            "description": "processed, duplicate (already seen) or rejected (stored, no effect).",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/WebhookAck"}}},
        },
        "400": _response("400"),
        "404": _response("404"),
        "413": _response("413"),
    }
    spec["paths"][path]["post"] = operation

    checkout = spec["paths"]["/participant/orders/{orderId}/checkout"]["post"]
    checkout["description"] = checkout["description"].replace(
        "Payment instructions come from the P5-002 provider adapter; browser returns never "
        "grant access.",
        "Starting checkout opens one provider payment through the configured adapter "
        "(409 payments_not_ready when none is configured) and returns paymentUrl when the "
        "provider has a hosted page. Browser returns never grant access; only the verified "
        "webhook does.",
    )
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
