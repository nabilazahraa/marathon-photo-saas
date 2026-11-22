"""The P3-006 checked-in contract must match generated routes and schemas exactly."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import uploads

DOCS = Path(__file__).resolve().parents[3] / "docs/api"


def test_upload_contract_matches_runtime_and_preserves_historical_contract():
    generator = runpy.run_path(str(DOCS / "update_p3_006_contract.py"))
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_5.yaml").read_text())
    assert generator["build"]() == spec
    app = FastAPI()
    app.include_router(uploads.router)
    paths = app.openapi()["paths"]
    assert sum(len(item) for item in paths.values()) == 10
    assert paths["/events/{event_id}/upload-batches"]["post"]["requestBody"]["required"]


def test_upload_completion_schemas_exclude_keys_identity_and_billable_metadata():
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_5.yaml").read_text())
    schemas = spec["components"]["schemas"]
    assert set(schemas["UploadBatchCreate"]["properties"]) == {"batchId"}
    assert set(schemas["UploadSessionCreate"]["properties"]) == {"uploadId"}
    assert set(schemas["UploadComplete"]["properties"]) == {"parts"}
    assert schemas["UploadComplete"]["additionalProperties"] is False
    assert schemas["UploadPartRequest"]["properties"]["partNumber"]["maximum"] == 5
