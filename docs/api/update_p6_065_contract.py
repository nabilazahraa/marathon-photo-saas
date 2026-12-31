"""P6-065 additive contract: the website's counts and the admin statistics, from the runtime."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import admin_overview, statistics

HERE = Path(__file__).resolve().parent


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load(
        (HERE / "marathon_photo_openapi_v0_41.yaml").read_text(encoding="utf-8")
    )
    document["info"]["version"] = "0.42.0"
    document["info"]["description"] += (
        " P6-065 adds daily totals of visits, opened event pages and galleries, runner sign-ins "
        "and orders for platform admins. Nothing about any one visitor or runner is stored."
    )
    app = FastAPI()
    app.include_router(admin_overview.router, prefix="/v1/admin")
    app.include_router(statistics.router)
    live = helper["oas30"](app.openapi())
    schemas = live["components"]["schemas"]
    document["components"]["schemas"].update(
        {
            name: schemas[name]
            for name in (
                "AdminStatistics",
                "StatisticsChoice",
                "StatisticsCountRequest",
                "StatisticsDay",
                "StatisticsEvent",
                "StatisticsSources",
            )
        }
    )
    read = live["paths"]["/v1/admin/statistics"]["get"]
    read["security"] = [{"StaffJwt": []}]
    read["tags"] = ["Platform Admin"]
    read["x-runtime-status"] = "implemented"
    read["x-required-roles"] = ["platform_admin"]
    read["x-scope-source"] = (
        "Verified Cognito subject and live active platform-admin database grant."
    )
    read["description"] = (
        "Daily totals for the last 7, 30 or 90 Pakistan days, for the platform or one event. "
        "countingSince is null until something has been counted, and earlier days are left out. "
        "Test-mode and free orders are not counted."
    )
    for code, response in {
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "422": "Unprocessable",
        "503": "FeatureUnavailable",
    }.items():
        read["responses"][code] = {"$ref": "#/components/responses/" + response}
    document["paths"]["/admin/statistics"] = {"get": read}
    document["paths"]["/statistics/counts"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["Statistics"],
            "summary": "Add one to a daily total",
            "operationId": "addStatisticsCount",
            "description": (
                "No sign-in. Requires the configured web Origin; the source is resolved as for "
                "sign-in codes and used only for an in-memory hourly limit. Always 204, also "
                "when the limit was reached or the event is not public, in which case nothing "
                "is counted."
            ),
            "security": [],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/StatisticsCountRequest"}
                    }
                },
            },
            "responses": {
                "204": {"description": "Received."},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "422": {"$ref": "#/components/responses/Unprocessable"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
        }
    }
    if not any(tag["name"] == "Statistics" for tag in document.get("tags", [])):
        document.setdefault("tags", []).append({"name": "Statistics"})
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_42.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
