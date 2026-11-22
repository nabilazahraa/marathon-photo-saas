"""The additive v0.6 validation contract matches the live upload models."""

import runpy
from pathlib import Path

import yaml
from openapi_schema_validator import OAS30Validator

DOCS = Path(__file__).resolve().parents[3] / "docs/api"


def test_validation_contract_matches_runtime_and_fixed_public_outcomes():
    generator = runpy.run_path(str(DOCS / "update_p3_007_contract.py"))
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_6.yaml").read_text())
    assert generator["build"]() == spec
    OAS30Validator.check_schema(spec)
    schemas = spec["components"]["schemas"]
    assert set(schemas["UploadSessionCreate"]["properties"]) == {"uploadId", "sourceFilename"}
    assert set(schemas["UploadComplete"]["properties"]) == {"parts"}
    view = schemas["UploadSessionView"]["properties"]
    assert set(view["validationStatus"]["enum"]) == {
        "pending",
        "accepted",
        "rejected",
        "duplicate",
        "failed",
    }
    assert "objectKey" not in view and "expectedEtag" not in view
    assert schemas["UploadComplete"]["additionalProperties"] is False
