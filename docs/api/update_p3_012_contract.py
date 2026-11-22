"""Generate additive v0.10, preserving v0.9 and all prior implemented contracts."""

import copy
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import publication

HERE = Path(__file__).resolve().parent


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_9.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.10.0"
    spec["info"]["description"] += (
        " P3-012 implements individual and atomic bulk photo publication (maximum 100 UUIDs). "
        "Both return 204. See p3-012-runtime.md for preview readiness, timestamp and "
        "audit semantics."
    )
    app = FastAPI()
    app.include_router(publication.router)
    live = app.openapi()
    for name in ("PhotoPublicationRequest", "BulkPhotoPublicationRequest"):
        spec["components"]["schemas"][name] = helpers["oas30"](live["components"]["schemas"][name])
    spec["components"]["schemas"]["BulkPhotoPublicationRequest"]["properties"]["photoIds"][
        "uniqueItems"
    ] = True
    operation = spec["paths"]["/organizer/events/{eventId}/photos/{photoId}"]["patch"]
    operation["x-runtime-status"] = "implemented"
    operation["x-scope-source"] = (
        "Verified Cognito subject -> active application user, organization and owner/admin "
        "membership -> organization-wide event review authority; no separate event assignment "
        "is required for owners/admins. Event and photo must belong to that organization; "
        "selectors never grant permission."
    )
    operation["requestBody"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/PhotoPublicationRequest"
    }
    operation["description"] = (
        "Verified Cognito subject, active user/organization/membership and owner/admin "
        "event review "
        "authority are required through commit under transaction-local tenant FORCE RLS. "
        "All hidden, "
        "review and published transitions are allowed. A genuine transition to published "
        "requires a "
        "completed preview job and both persisted valid 500px thumbnail and 960px "
        "watermarked preview "
        "with supported watermark v1 and correct tenant/event/photo/kind/key/dimensions. "
        "Incomplete "
        "or invalid previews return generic 409 without writes. No S3 check or "
        "approved-match prerequisite. "
        "Set published_at to trusted database time on each transition into published, including "
        "republication; clear it on transitions to hidden/review. Identical-state "
        "retries do not update "
        "timestamps, rows or audit. Unknown fields and client timestamps are rejected "
        "(422). Missing or "
        "out-of-event/tenant photos return generic 404. Status changes and per-photo "
        "actor/from/to audit "
        "commit atomically; audit failure rolls back. Authorization then event SHARE "
        "then sorted photo "
        "UPDATE locks are held through commit, with fresh READ COMMITTED readiness reads "
        "after waits. "
        "Job rows are not locked, avoiding inversion with preview workers. Existing bounded waits "
        "return generic 503 on contention. Match decisions, evidence and participant "
        "rights are unchanged. "
        "This is hide/review/publish only; no deletion or retention enforcement. HTTP "
        "204 has no body."
    )
    bulk = copy.deepcopy(operation)
    bulk["operationId"] = "updateBulkPhotoPublication"
    bulk["summary"] = "Publish, review, or hide up to 100 event photos atomically"
    bulk["parameters"] = [{"$ref": "#/components/parameters/EventId"}]
    bulk["requestBody"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/BulkPhotoPublicationRequest"
    }
    bulk["description"] += (
        " Bulk photoIds must contain 1-100 distinct UUIDs. Duplicate UUID values, including "
        "different spellings of the same UUID, and malformed/empty/oversized inputs return 422. "
        "Every photo must be in the selected authorized event. All photos lock in ascending UUID "
        "order regardless of request order. Validate every change before one set-based update; "
        "every mutation and audit commits together or the entire batch rolls back. Mixed starting "
        "states and safe retries are supported. Static /photos/publication precedes the UUID route."
    )
    spec["paths"]["/organizer/events/{eventId}/photos/publication"] = {"patch": bulk}
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_10.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
