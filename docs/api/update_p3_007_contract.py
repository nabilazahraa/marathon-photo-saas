"""Build v0.6 from the preserved v0.5 contract and live P3-007 upload schemas."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import uploads

HERE = Path(__file__).resolve().parent


def build():
    historical = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = historical["build"]()
    spec["info"]["version"] = "0.6.0"
    spec["info"]["description"] = spec["info"]["description"].replace(
        "Completed receipts are not accepted photos; validation, usage and validation enqueue "
        "integration remain P3-007.",
        "Completed receipts await asynchronous validation before becoming accepted photos.",
    )
    spec["info"]["description"] += (
        " P3-007 connects completion to durable validation, publication and cleanup recovery. "
        "JPEG validation and acceptance run asynchronously with fixed session-visible outcomes. "
        "See p3-007-runtime.md. Production deployment and independent review remain gated."
    )
    app = FastAPI()
    app.include_router(uploads.router, prefix="/organizer")
    spec["components"]["schemas"].update(
        historical["without_p3_024"](historical["oas30"](app.openapi()["components"]["schemas"]))
    )
    base = "/organizer/events/{eventId}"
    descriptions = {
        "/upload-batches/{batchId}/sessions": (
            "post",
            "Create a photographer-owned multipart receipt. Optional sourceFilename is "
            "display metadata only; it never supplies an object key or authorization.",
        ),
        "/uploads/{uploadId}/complete": (
            "post",
            "Complete/recover multipart storage under live photographer authorization and "
            "the upload window. Commit the completed receipt, canonical validation job and durable "
            "publication intent atomically, then send an identifier-only queue message. Replays "
            "reuse the job. A completed receipt can still have pending validation; queue failures "
            "are recovered asynchronously. Return fixed validation outcomes without "
            "storage details.",
        ),
        "/uploads/{uploadId}": (
            "get",
            "Read an authorized photographer-owned receipt and its eventual validation "
            "result. Accepted results expose their photoId; duplicate results do not expose the "
            "canonical photo. This read can repair pending publication after its "
            "transaction commits.",
        ),
        "/upload-batches/{batchId}": (
            "get",
            "Read an authorized photographer-owned batch. originalCount counts accepted "
            "unique photos once; additional counters summarize validation outcomes. The batch "
            "remains uploadable until the existing upload/session limits apply.",
        ),
    }
    for suffix, (method, description) in descriptions.items():
        spec["paths"][base + suffix][method]["description"] = description
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_6.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
