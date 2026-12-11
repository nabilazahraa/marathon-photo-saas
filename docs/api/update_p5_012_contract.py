"""Generate the next OpenAPI version for the P5-012 PayFast payment simulation.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- CheckoutView gains paymentFields (the form the browser posts to paymentUrl) and both are
  returned again while an order awaits payment;
- the pretend PayFast's two pages and the platform admin's next-refund switch, all
  test-only: they exist only while the simulation runs (never production; 404 otherwise);
- the order, checkout and webhook descriptions say what P5-012 changed.
"""

import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
SIMULATION = (
    "Only while the PayFast simulation is the payment adapter (a development stack with "
    "MARATHON_PAYMENT_TEST_MODE, or tests; never production; 404 otherwise). No money moves."
)
PAGE = {
    "description": (
        "An HTML page of the pretend PayFast (no script, strict content security policy)."
    ),
    "content": {"text/html": {"schema": {"type": "string"}}},
}
FORM = {
    "required": True,
    "content": {"application/x-www-form-urlencoded": {"schema": {"type": "object"}}},
}
REF = "#/components/responses/"
PROBLEM = {"schema": {"$ref": "#/components/schemas/Problem"}}


def bad_form(page: str) -> dict[str, Any]:
    return {
        "description": (
            f"{page} (HTML page), or a problem document when the body is malformed or repeats "
            "a field."
        ),
        "content": {**PAGE["content"], "application/problem+json": PROBLEM},
    }


EXPIRY = (
    "P5-012: first cancels this runner's orders whose payment was started and not finished "
    "within the provider's payment window (15 minutes for PayFast, plus a two-minute margin), "
    "so this read can change an order's state."
)
NEXT_REFUND = {
    "type": "object",
    "additionalProperties": False,
    "required": ["outcome"],
    "properties": {"outcome": {"type": "string", "enum": ["approved", "declined"]}},
    "description": "P5-012: how the pretend PayFast answers the next refund request.",
}


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def add(operation: dict[str, Any], sentence: str) -> None:
    operation["description"] = (operation.get("description", "").rstrip() + " " + sentence).strip()


def build() -> tuple[int, dict[str, Any]]:
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-012 adds a PayFast payment simulation on development stacks: checkout returns the "
        "form the browser posts to the payment page, an unfinished payment can be reopened and "
        "ends by itself after its payment window, and a package and single photos can no "
        "longer be paid for side by side."
    )
    schemas = spec["components"]["schemas"]
    checkout = schemas["CheckoutView"]["properties"]
    checkout["paymentUrl"]["description"] = (
        "Where to pay, when the provider has a hosted page. A path without a host is a page of "
        "this API (the PayFast simulation). Null with the free test adapter."
    )
    checkout["paymentFields"] = {
        "title": "Paymentfields",
        "nullable": True,
        "type": "object",
        "additionalProperties": {"type": "string"},
        "description": (
            "P5-012: when present, the browser must POST exactly these form fields to "
            "paymentUrl (PayFast's PostTransaction). Returned again for the same payment while "
            "the order awaits payment."
        ),
    }
    schemas["NextRefund"] = NEXT_REFUND
    schemas["NextRefundView"] = {**NEXT_REFUND, "description": "P5-012: the switch as it stands."}

    paths = spec["paths"]
    add(paths["/participant/orders"]["get"], EXPIRY)
    add(paths["/participant/orders/{orderId}"]["get"], EXPIRY)
    add(
        paths["/participant/orders"]["post"],
        "P5-012: 409 in_open_order also when a package is ordered while a single-photo payment "
        "is in progress, or the reverse (the package covers every photo). Orders whose payment "
        "was started and not finished within the provider's payment window (15 minutes for "
        "PayFast, plus a two-minute margin) are cancelled when the runner's orders are next "
        "read or changed.",
    )
    add(
        paths["/participant/orders/{orderId}/checkout"]["post"],
        "P5-012: with a form-post gateway (PayFast) the answer carries paymentUrl and "
        "paymentFields; a repeat for an order that awaits payment starts nothing and returns "
        "them again for the same payment. 409 in_open_order when another order of the runner "
        "that overlaps this one has started payment since. The provider sends the browser back "
        "to the website's /participant/orders/{orderId}/return page, which reads the order "
        "from this API and trusts nothing in the address.",
    )
    add(
        paths["/webhooks/payments/{provider}/{merchantLocator}"]["post"],
        "P5-012: the PayFast adapter reads a form-encoded notification (err_code 000 is paid, "
        "basket_id is the payment attempt, validation_hash = SHA256 of "
        "basket_id|secured_key|merchant_id|err_code). PayFast's hash carries no time, so there "
        "is no replay window for it: a notification is applied once per transaction and "
        "result. The simulation delivers its notifications in process through this same "
        "verification.",
    )
    paths["/payment-simulator/Ecommerce/api/Transaction/PostTransaction"] = {
        "post": {
            "x-runtime-status": "test-only",
            "tags": ["Integrations"],
            "summary": "Open the pretend PayFast payment page",
            "operationId": "openSimulatedPayFastPayment",
            "description": (
                SIMULATION + " PayFast's PostTransaction as the simulation serves it: the "
                "runner's browser posts the checkout's paymentFields. No session or Origin is "
                "involved; the signed TOKEN is the only authority, names one payment and stops "
                "working when its payment window ends. The page asks for no card, wallet or "
                "bank details. Body limit 16 KiB."
            ),
            "requestBody": FORM,
            "responses": {
                "200": PAGE,
                "400": bad_form("The form does not open a payment"),
                "410": {**PAGE, "description": "The payment window has ended (HTML page)."},
                "404": {"$ref": REF + "NotFound"},
                "413": {"$ref": REF + "PayloadTooLarge"},
                "415": {"$ref": REF + "UnsupportedMediaType"},
            },
        }
    }
    paths["/payment-simulator/decision"] = {
        "post": {
            "x-runtime-status": "test-only",
            "tags": ["Integrations"],
            "summary": "Choose the outcome of a pretend PayFast payment",
            "operationId": "decideSimulatedPayFastPayment",
            "description": (
                SIMULATION + " The tester's choice on the payment page: paid, declined or "
                "cancelled, with how the notification reaches the shop (normal, late, twice, "
                "held, wrong_amount), or resend. A payment is decided once, and has at most "
                "one notification on its way. The browser is sent back to the checkout's "
                "return address; the order changes only when the notification passes the "
                "verified webhook path."
            ),
            "requestBody": FORM,
            "responses": {
                "303": {
                    "description": (
                        "Back to the shop's return address, with PayFast's result fields "
                        "appended to its query (err_code, err_msg, transaction_id, basket_id, "
                        "order_date, validation_hash and the amounts), as PayFast does. The "
                        "website reads none of them."
                    )
                },
                "200": {
                    **PAGE,
                    "description": (
                        "The payment page again: after a resend, or when the payment was "
                        "already decided."
                    ),
                },
                "400": bad_form("The form does not name a payment"),
                "410": {**PAGE, "description": "The payment window has ended (HTML page)."},
                "503": {
                    **PAGE,
                    "description": "The simulation's delivery queue is full (HTML page).",
                },
                "404": {"$ref": REF + "NotFound"},
                "413": {"$ref": REF + "PayloadTooLarge"},
                "415": {"$ref": REF + "UnsupportedMediaType"},
            },
        }
    }
    view = {
        "description": "The switch.",
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/NextRefundView"}}
        },
    }
    standard = {
        "401": {"$ref": REF + "Unauthorized"},
        "403": {"$ref": REF + "Forbidden"},
        "404": {"$ref": REF + "NotFound"},
    }
    admin_scope = "Platform admin only, checked by the database; not tenant scoped."
    paths["/admin/payment-simulator/next-refund"] = {
        "get": {
            "x-runtime-status": "test-only",
            "tags": ["PlatformAdmin"],
            "summary": "How the payment simulation answers the next refund",
            "operationId": "getSimulatedNextRefund",
            "security": [{"StaffJwt": []}],
            "description": SIMULATION,
            "responses": {"200": view, **standard},
            "x-scope-source": admin_scope,
        },
        "put": {
            "x-runtime-status": "test-only",
            "tags": ["PlatformAdmin"],
            "summary": "Make the payment simulation decline or approve the next refund",
            "operationId": "setSimulatedNextRefund",
            "security": [{"StaffJwt": []}],
            "description": (
                SIMULATION + " The switch covers one refund request, in any organization, and "
                "is forgotten when the API restarts."
            ),
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {"schema": {"$ref": "#/components/schemas/NextRefund"}}
                },
            },
            "responses": {"200": view, **standard, "422": {"$ref": REF + "Unprocessable"}},
            "x-scope-source": admin_scope,
        },
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
