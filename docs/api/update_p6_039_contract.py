"""P6-039 additive platform-admin oversight contract, generated offline from its router."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import admin_overview

HERE = Path(__file__).resolve().parent


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load((HERE / "marathon_photo_openapi_v0_38.yaml").read_text())
    document["info"]["version"] = "0.39.0"
    document["info"]["description"] += (
        " P6-039 adds explicit platform-admin oversight across organizations and events, "
        "aggregate operating/financial counts, staff membership metadata, audit activity, "
        "and optimistic-concurrency event metadata edits with an atomic platform audit. "
        "Participant identity, private keys and biometric data are excluded."
    )
    app = FastAPI()
    app.include_router(admin_overview.router, prefix="/v1/admin")
    live = helper["oas30"](app.openapi())
    document["components"]["schemas"].update(live["components"]["schemas"])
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
                "Requires an active platform administrator. No organization membership is "
                "granted or impersonated. Read models expose only explicitly selected metadata "
                "and totals. Event edits accept only the declared metadata fields, refuse a "
                "stale expectedVersion with 409 and atomically audit changed field names."
            )
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "path":
                    parameter["name"] = helper["camel"](parameter["name"])
            for code, response in errors.items():
                operation["responses"][code] = {"$ref": "#/components/responses/" + response}
        document["paths"][target] = methods
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_39.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
