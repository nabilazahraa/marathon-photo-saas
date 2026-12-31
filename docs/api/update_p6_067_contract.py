"""P6-067 additive contract: approvals, hiding an event, and the organizer's review state."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import admin_reviews, organizer

HERE = Path(__file__).resolve().parent


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load(
        (HERE / "marathon_photo_openapi_v0_42.yaml").read_text(encoding="utf-8")
    )
    document["info"]["version"] = "0.43.0"
    document["info"]["description"] += (
        " P6-067 adds the platform approval of an organization's first event and of every "
        "event banner and logo, hiding one event, and the review state on organizer events. "
        "The public directory lists approved events only and shows approved images only."
    )
    schemas = document["components"]["schemas"]
    app = FastAPI()
    app.include_router(admin_reviews.router, prefix="/v1/admin")
    live = helper["oas30"](app.openapi())
    schemas.update(live["components"]["schemas"])

    organizer_app = FastAPI()
    organizer_app.include_router(organizer.router)
    organizer_schemas = helper["oas30"](organizer_app.openapi())["components"]["schemas"]
    for name in ("ReviewPart", "EventReviewView"):
        schemas[name] = organizer_schemas[name]
    review = {"allOf": [{"$ref": "#/components/schemas/EventReviewView"}], "nullable": True}
    schemas["OrganizerEvent"]["properties"]["review"] = {
        **review,
        "description": "What fotosho has checked of this event, and whether it is hidden.",
    }
    for name in ("AdminEventRow", "AdminEventDetail"):
        schemas[name]["properties"]["listingStatus"] = {
            "type": "string",
            "enum": ["none", "pending", "approved", "rejected"],
            "default": "none",
        }
        schemas[name]["properties"]["hidden"] = {"type": "boolean", "default": False}

    errors = {
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "409": "Conflict",
        "422": "Unprocessable",
        "503": "FeatureUnavailable",
    }
    for path, methods in live["paths"].items():
        target = re.sub(
            r"\{([a-z_]+)\}",
            lambda m: "{" + helper["camel"](m.group(1)) + "}",
            path.removeprefix("/v1"),
        )
        for operation in methods.values():
            operation["security"] = [{"StaffJwt": []}]
            operation["tags"] = ["Platform Admin"]
            operation["x-runtime-status"] = "implemented"
            operation["x-required-roles"] = ["platform_admin"]
            operation["x-scope-source"] = (
                "Verified Cognito subject and live active platform-admin database grant."
            )
            operation["description"] = (
                "Requires an active platform administrator. A decision names the version the "
                "admin saw and is refused with 409 when that part changed or no longer waits. "
                "Decisions and hiding are audited. Object keys are never returned."
            )
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "path":
                    parameter["name"] = helper["camel"](parameter["name"])
            for code, response in errors.items():
                operation["responses"][code] = {"$ref": "#/components/responses/" + response}
        if target.endswith("/images/{kind}"):
            methods["get"]["responses"]["200"] = {
                "description": "The image bytes.",
                "content": {
                    kind: {"schema": {"type": "string", "format": "binary"}}
                    for kind in ("image/png", "image/jpeg", "image/webp")
                },
            }
        document["paths"][target] = methods
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_43.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
