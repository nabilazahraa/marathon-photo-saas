"""Build v0.8 upload batch sealing contract; historical contracts remain unchanged."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import uploads

HERE = Path(__file__).resolve().parent


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_7.yaml").read_text())
    spec["info"]["version"] = "0.8.0"
    spec["info"]["description"] += (
        " P3-010 adds photographer-owned batch sealing and polled lifecycle reconciliation. "
        "See p3-010-runtime.md for bounded cleanup and remaining schema/IAM blockers."
    )
    app = FastAPI()
    app.include_router(uploads.router, prefix="/organizer")
    live = app.openapi()
    path = "/organizer/events/{event_id}/upload-batches/{batch_id}/complete"
    operation = helpers["oas30"](live["paths"][path]["post"])
    operation.update(
        security=[{"StaffJwt": []}],
        **{
            "x-runtime-status": "implemented",
            "x-required-roles": {"organization": ["photographer"], "event": ["photographer"]},
        },
        description=(
            "Seal the live authorized photographer's own batch. Live unexpired "
            "sessions block sealing with 409. Expired sessions are persisted and up to 25 "
            "provider handles aborted per request. Sealing is idempotent and prevents new "
            "sessions. Read the batch to reconcile validation and downstream processing: "
            "completed requires all files accepted/duplicate and all downstream jobs completed; "
            "any rejected, aborted, expired or failed file/job yields failed after all work "
            "settles. An empty sealed batch fails. Accepted originals and usage remain intact. "
            "The upload window need not be open. Returns UploadBatchView with safe counters."
        ),
    )
    for parameter in operation["parameters"]:
        parameter["name"] = helpers["camel"](parameter["name"])
    for status, name in [
        (401, "Unauthorized"),
        (403, "Forbidden"),
        (404, "NotFound"),
        (409, "Conflict"),
        (422, "Unprocessable"),
        (503, "FeatureUnavailable"),
    ]:
        operation["responses"][str(status)] = {"$ref": f"#/components/responses/{name}"}
    target = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + helpers["camel"](m[1]) + "}", path)
    spec["paths"][target] = {"post": operation}
    spec["paths"]["/organizer/events/{eventId}/upload-batches/{batchId}"]["get"]["description"] = (
        "Read the authorized photographer's own batch. Expire due sessions, abort at most 25 "
        "persisted terminal multipart handles, and reconcile sealed batch status. OriginalCount "
        "counts only accepted photographs; partial failures preserve accepted originals. "
        "Unsealed batches remain uploading until explicit completion. See p3-010-runtime.md."
    )
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_8.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
