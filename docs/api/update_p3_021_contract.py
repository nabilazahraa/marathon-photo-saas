"""Generate v0.15 from preserved v0.14 and the live P3-021 photo-deletion schemas."""

import copy
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import admin, photo_deletion

HERE = Path(__file__).resolve().parent
PHOTO = "/organizer/events/{eventId}/photos/{photoId}"
ERRORS = ("401", "403", "404", "409", "422", "503")


def _responses(success: dict) -> dict:
    responses = dict(success)
    names = dict(
        zip(
            ERRORS,
            (
                "Unauthorized",
                "Forbidden",
                "NotFound",
                "Conflict",
                "Unprocessable",
                "FeatureUnavailable",
            ),
            strict=True,
        )
    )
    for code, name in names.items():
        responses[code] = {"$ref": f"#/components/responses/{name}"}
    return responses


ORGANIZER = (
    "Verified Cognito subject, active user/organization/membership and owner/admin event "
    "review authority (the same as publication) are required under transaction-local tenant "
    "FORCE RLS; photographers, editors, viewers and billing members are denied. Deletion is "
    "irreversible: a tombstone hides the photo from every organizer and participant path "
    "(library, previews, publication, matches, bib evidence, progress and future gallery "
    "rows) through restrictive RLS; order and download records stay visible for financial "
    "reconciliation. The worker removes the original and every variant copy (keys are "
    "recorded before upload) from private storage within 24 hours. Usage is kept (no "
    "reversed_original); only a platform admin can reverse usage. Each newly deleted photo "
    "writes one photo.deleted tenant audit event; repeating a deletion returns 204 with no "
    "new audit row. Unknown, other-event and other-tenant ids return 404 with no change. A "
    "deleted photo cannot be uploaded again to the same event (duplicate checksum). "
    "Contended row locks return 503 and are safe to retry."
)


def build() -> dict:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_14.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.15.0"
    spec["info"]["description"] += (
        " P3-021 adds irreversible, audited organizer photo deletion (tombstone, hidden "
        "everywhere, storage purge within 24 hours, usage kept) and a single platform-admin "
        "usage reversal."
    )
    app = FastAPI()
    app.include_router(photo_deletion.router, prefix="/organizer")
    app.include_router(admin.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in (
        "BulkPhotoDeletionRequest",
        "AdminPhotoUsageReversalRequest",
        "AdminPhotoUsageReversalView",
    ):
        spec["components"]["schemas"][name] = live[name]
    template = spec["paths"][PHOTO]["patch"]
    spec["paths"][PHOTO]["delete"] = {
        "x-runtime-status": "implemented",
        "tags": copy.deepcopy(template["tags"]),
        "summary": "Delete a photo (irreversible)",
        "operationId": "deletePhoto",
        "security": copy.deepcopy(template["security"]),
        "parameters": copy.deepcopy(template["parameters"]),
        "responses": _responses({"204": {"description": "Photo tombstoned and audited."}}),
        "description": ORGANIZER,
    }
    spec["paths"]["/organizer/events/{eventId}/photos/deletions"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": copy.deepcopy(template["tags"]),
            "summary": "Delete up to 100 photos atomically (irreversible)",
            "operationId": "bulkDeletePhotos",
            "security": copy.deepcopy(template["security"]),
            "parameters": [{"$ref": "#/components/parameters/EventId"}],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/BulkPhotoDeletionRequest"}
                    }
                },
            },
            "responses": _responses({"204": {"description": "Photos tombstoned and audited."}}),
            "description": ORGANIZER
            + " All ids must belong to the event or nothing changes. Static /photos/deletions "
            "precedes the UUID route.",
        }
    }
    retry = spec["paths"]["/admin/failed-jobs/{category}/{jobId}/retry"]["post"]
    spec["paths"]["/admin/photos/{photoId}/usage-reversal"] = {
        "post": {
            "summary": "Reverse a photo's usage (platform admin, once)",
            "operationId": "reversePhotoUsage",
            "security": copy.deepcopy(retry["security"]),
            "parameters": [{"$ref": "#/components/parameters/PhotoId"}],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/AdminPhotoUsageReversalRequest"}
                    }
                },
            },
            "responses": _responses(
                {
                    "200": {
                        "description": "Reversal applied, or already applied (reversed=false).",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "$ref": "#/components/schemas/AdminPhotoUsageReversalView"
                                }
                            }
                        },
                    }
                }
            ),
            "x-runtime-status": "implemented",
            "x-scope-source": retry["x-scope-source"],
            "description": (
                "Billing correction for errors (D-04). The database rechecks and locks an "
                "active platform admin, resolves the photo's tenant itself (no organization "
                "or event selector is accepted), requires an accepted_original, writes exactly "
                "one reversed_original (-1) per photo, and tombstones the photo if it is not "
                "already deleted. Platform audit events photo.usage_reversed (with the "
                "enumerated reason) and, when newly deleted, photo.deleted are written. A "
                "repeat call returns 200 with reversed=false and changes nothing. Non-admins "
                "get 403; unknown photos 404; a never-accepted photo 409."
            ),
        }
    }
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_15.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
