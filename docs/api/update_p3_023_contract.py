"""Generate v0.13 from preserved v0.12 and the live P3-023 part-integrity schemas."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import uploads

HERE = Path(__file__).resolve().parent
BASE = "/organizer/events/{eventId}/uploads/{uploadId}"


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_12.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.13.0"
    spec["info"]["description"] += (
        " P3-023 binds each presigned part to its exact byte length and SHA-256 and requires "
        "the per-part checksums at completion; S3 rejects any other part body."
    )
    app = FastAPI()
    app.include_router(uploads.router, prefix="/organizer")
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in ("UploadPartRequest", "UploadCompletedPart"):
        spec["components"]["schemas"][name] = live[name]
    spec["paths"][f"{BASE}/parts"]["post"]["description"] = (
        "Sign one part PUT for an authorized photographer-owned live receipt while the upload "
        "window is open. contentLength (1 B to 10 MiB) and checksumSha256 (canonical base64 "
        "SHA-256 of the exact part bytes) become SigV4-signed headers: the client must send "
        "the same Content-Length and x-amz-checksum-sha256, and S3 refuses a body of any other "
        "length or digest. The URL expires within 15 minutes and is never logged or stored."
    )
    complete = spec["paths"][f"{BASE}/complete"]["post"]
    complete["description"] = complete["description"].replace(
        "Complete/recover multipart storage",
        "Complete/recover multipart storage with each part's ETag and checksumSha256 (S3 "
        "verifies both against the stored parts)",
    )
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_13.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
