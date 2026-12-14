"""Generate the next OpenAPI version for P6-014: fewer staff API calls per dashboard page.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- the staff viewer: the signed-in staff member's memberships and platform-admin status in one
  call (the dashboard asked /organizer/organizations and probed /admin/organizations);
- signed thumbnail URLs for up to 48 photos of one event in one request (the dashboard asked
  once per photo, each call holding a staff admission slot).
The request and list schemas are taken from the live application. No database change.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import previews

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = ("ThumbnailURLRequest", "ThumbnailURLList")
ALL_ROLES = ["owner", "admin", "billing", "photographer", "viewer"]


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


def _json(schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P6-014 adds the staff viewer (memberships and platform-admin status in one call) and "
        "signed thumbnail URLs for up to 48 photos of an event in one request."
    )
    app = FastAPI()
    app.include_router(previews.batch_router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    schemas = spec["components"]["schemas"]
    for name in LIVE_SCHEMAS:
        schemas[name] = live[name]
    schemas["StaffViewer"] = {
        "type": "object",
        "required": ["platformAdmin", "organizations"],
        "properties": {
            "platformAdmin": {
                "type": "boolean",
                "description": "The actor is an active platform admin (navigation only).",
            },
            "organizations": {
                "type": "array",
                "items": _ref("schemas", "OrganizationMembership"),
                "description": "The same memberships as GET /organizer/organizations.",
            },
        },
    }
    paths = spec["paths"]
    paths["/organizer/viewer"] = {
        "get": {
            "tags": ["Organizer"],
            "summary": "Who the signed-in staff member is",
            "operationId": "getStaffViewer",
            "security": [{"StaffJwt": []}],
            "description": (
                "The dashboard's navigation context in one call: the actor's active memberships "
                "(each rechecked under tenant RLS, as GET /organizer/organizations) and whether "
                "the actor is an active platform admin (the database gate of the admin routes). "
                "Neither grants anything: every later request is authorized again. A staff user "
                "with neither gets platformAdmin false and no organizations."
            ),
            "responses": {
                "200": _json(_ref("schemas", "StaffViewer"), "The staff viewer."),
                "401": _ref("responses", "Unauthorized"),
                "403": _ref("responses", "Forbidden"),
                "503": _ref("responses", "FeatureUnavailable"),
            },
            "x-runtime-status": "implemented",
            "x-required-roles": {"organization": ALL_ROLES, "event": []},
            "x-scope-source": (
                "Verified Cognito subject -> active app user -> server-resolved memberships, each "
                "rechecked under tenant RLS; platform-admin status from the platform-admin "
                "database function. No client selector."
            ),
        }
    }
    paths["/organizer/events/{eventId}/photos/thumbnail-urls"] = {
        "post": {
            "tags": ["Previews"],
            "summary": "Get authorized thumbnail URLs for several photos",
            "operationId": "listOrganizerThumbnailURLs",
            "security": [{"StaffJwt": []}],
            "parameters": [_ref("parameters", "EventId")],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": _ref("schemas", "ThumbnailURLRequest")}},
            },
            "description": (
                "The checks of getOrganizerVariantURL once for the whole request: verified "
                "Cognito subject, active user/organization/membership and owner/admin event "
                "review permission, rechecked under tenant RLS with the live authorization locks "
                "held while signing. 1 to 48 photo ids; repeats are answered once. Returns "
                "thumbnails only, each persisted with a completed preview job, in the order of "
                "photoIds. A photo without one, of another event or tenant, or with an invalid "
                "variant reference is left out. URLs expire after 120 seconds (temporary "
                "credentials may shorten it). Response and S3 content use no-store. Never "
                "returns originals or object keys."
            ),
            "responses": {
                "200": _json(_ref("schemas", "ThumbnailURLList"), "Signed thumbnail URLs."),
                "401": _ref("responses", "Unauthorized"),
                "403": _ref("responses", "Forbidden"),
                "404": _ref("responses", "NotFound"),
                "422": _ref("responses", "Unprocessable"),
                "503": _ref("responses", "FeatureUnavailable"),
            },
            "x-runtime-status": "implemented",
            "x-required-roles": {"organization": ["owner", "admin"]},
        }
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
