"""Build additive v0.7 preview URL contract from v0.6 and the actual router."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import previews

HERE = Path(__file__).resolve().parent


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_6.yaml").read_text())
    spec["info"]["version"] = "0.7.0"
    spec["info"]["description"] += (
        " P3-008 generates metadata-free, tiled event-name v1 watermarked 500px thumbnails "
        "and 960px previews. Owners/admins can request 120-second derivative-only URLs. "
        "See p3-008-runtime.md; participant galleries remain Phase 4."
    )
    app = FastAPI()
    app.include_router(previews.router, prefix="/organizer")
    live = app.openapi()
    spec["components"]["schemas"].update(helpers["oas30"](live["components"]["schemas"]))
    for path, methods in live["paths"].items():
        path = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + helpers["camel"](m[1]) + "}", path)
        operation = helpers["oas30"](methods["get"])
        operation.update(
            operationId="getOrganizerVariantURL",
            summary="Get an authorized generated variant URL",
            security=[{"StaffJwt": []}],
            description=(
                "Verified Cognito subject, active user/organization/membership and "
                "owner/admin event review permission are rechecked under tenant RLS. "
                "Returns only a persisted thumbnail or watermarked_preview with a completed "
                "preview job. Expires after 120 seconds (temporary credentials may shorten it). "
                "Response and S3 content use no-store. Never returns original keys, original URLs "
                "or image bytes. No participant identity fields, "
                "clean variants or original selector."
            ),
        )
        operation["x-runtime-status"] = "implemented"
        operation["x-required-roles"] = {"organization": ["owner", "admin"]}
        for parameter in operation["parameters"]:
            parameter["name"] = helpers["camel"](parameter["name"])
        for status, name in [
            (401, "Unauthorized"),
            (403, "Forbidden"),
            (404, "NotFound"),
            (422, "Unprocessable"),
            (503, "FeatureUnavailable"),
        ]:
            operation["responses"][str(status)] = {"$ref": f"#/components/responses/{name}"}
        spec["paths"][path] = {"get": operation}
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_7.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
