"""Additive preview contract matches runtime, retaining historical contracts."""

import runpy
from pathlib import Path

import yaml
from openapi_schema_validator import OAS30Validator

from marathon_api.routers.previews import PreviewURLView

DOCS = Path(__file__).resolve().parents[3] / "docs/api"


def test_preview_contract_matches_live_router():
    generator = runpy.run_path(str(DOCS / "update_p3_008_contract.py"))
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_7.yaml").read_text())
    assert generator["build"]() == spec
    OAS30Validator.check_schema(spec)
    previous = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_6.yaml").read_text())
    assert all(spec["paths"][p] == value for p, value in previous["paths"].items())
    assert spec["components"]["schemas"]["PreviewURLView"] == PreviewURLView.model_json_schema()
    path = "/organizer/events/{eventId}/photos/{photoId}/variants/{variantKind}/url"
    operation = spec["paths"][path]["get"]
    assert operation["security"] == [{"StaffJwt": []}]
    assert operation["x-required-roles"] == {"organization": ["owner", "admin"]}
    selector = next(p for p in operation["parameters"] if p["name"] == "variantKind")
    assert selector["schema"]["enum"] == ["thumbnail", "watermarked_preview"]
    fields = spec["components"]["schemas"]["PreviewURLView"]["properties"]
    assert set(fields) == {
        "photoId",
        "variantKind",
        "url",
        "expiresAt",
        "widthPx",
        "heightPx",
        "watermarkVersion",
    }
