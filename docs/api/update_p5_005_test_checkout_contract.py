"""Generate the next OpenAPI version for the P5-005 test-mode checkout route.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1). The route
exists only while the free test-mode adapter runs (environment=test, or development with
MARATHON_PAYMENT_TEST_MODE; never production), so it is documented as test-only.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import merchant_accounts

HERE = Path(__file__).resolve().parent
PARTICIPANT_SCOPE = (
    "Verified participant session cookie -> live server session bound to organization, "
    "event and registration; no request field names a registration, event or price."
)


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-005 test checkout: on test and flagged development stacks a runner's pretend "
        "payment completes through the verified webhook path."
    )
    app = FastAPI()
    app.include_router(merchant_accounts.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in ("TestPaymentOutcome", "TestPaymentResult"):
        spec["components"]["schemas"][name] = live[name]
    spec["paths"]["/participant/orders/{orderId}/test-payment"] = {
        "post": {
            "x-runtime-status": "test-only",
            "tags": ["ParticipantGallery"],
            "summary": "Finish a pretend payment on the test payment page",
            "operationId": "completeTestPayment",
            "security": [{"ParticipantSession": []}],
            "description": (
                "Only while the free test-mode adapter runs (never production; 404 "
                "otherwise). Finishes the runner's own open payment attempt by sending a "
                "signed test-provider event through the normal webhook verification, so "
                "entitlements come only from that verified path. No money moves."
            ),
            "parameters": [{"$ref": "#/components/parameters/OrderId"}],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/TestPaymentOutcome"}
                    }
                },
            },
            "responses": {
                "200": {
                    "description": "The webhook's answer.",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/TestPaymentResult"}
                        }
                    },
                },
                **{
                    code: {"$ref": f"#/components/responses/{name}"}
                    for code, name in (
                        ("401", "Unauthorized"),
                        ("403", "Forbidden"),
                        ("404", "NotFound"),
                        ("422", "Unprocessable"),
                        ("503", "FeatureUnavailable"),
                    )
                },
            },
            "x-scope-source": PARTICIPANT_SCOPE,
        }
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
