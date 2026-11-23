"""P3-024: v0.14 documents per-part length/checksum binding and matches live schemas."""

import runpy
from pathlib import Path

import yaml
from openapi_schema_validator import OAS30Validator

DOCS = Path(__file__).resolve().parents[3] / "docs/api"


def test_v0_14_matches_runtime_and_keeps_history_frozen():
    generator = runpy.run_path(str(DOCS / "update_p3_024_contract.py"))
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_14.yaml").read_text())
    assert generator["build"]() == spec
    OAS30Validator.check_schema(spec)
    schemas = spec["components"]["schemas"]
    part = schemas["UploadPartRequest"]
    assert set(part["required"]) == {"partNumber", "contentLength", "checksumSha256"}
    assert part["properties"]["contentLength"]["maximum"] == 10 * 1024 * 1024
    assert part["additionalProperties"] is False
    assert set(schemas["UploadCompletedPart"]["required"]) == {
        "partNumber",
        "etag",
        "checksumSha256",
    }
    previous = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_13.yaml").read_text())
    assert set(previous["components"]["schemas"]["UploadPartRequest"]["properties"]) == {
        "partNumber"
    }
