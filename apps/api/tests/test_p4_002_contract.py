"""P4-002: the newest contract documents the participant gallery exactly as the API serves it."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import participant_gallery

API = Path(__file__).resolve().parents[3] / "docs/api"
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")


def newest_spec() -> dict:
    version = max(int(m.group(1)) for p in API.iterdir() if (m := NAME.match(p.name)))
    return yaml.safe_load((API / f"marathon_photo_openapi_v0_{version}.yaml").read_text())


def test_gallery_schemas_match_the_live_api():
    helpers = runpy.run_path(str(API / "update_p3_006_contract.py"))
    app = FastAPI()
    app.include_router(participant_gallery.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    schemas = newest_spec()["components"]["schemas"]
    assert schemas["PhotoPage"] == live["PhotoPage"]
    assert schemas["PhotoPreview"] == live["PhotoPreview"]
    assert "originalObjectKey" not in str(schemas["PhotoPreview"])


def test_gallery_operation_is_implemented_and_session_scoped():
    photos = newest_spec()["paths"]["/participant/photos"]["get"]
    assert photos["x-runtime-status"] == "implemented"
    assert photos["security"] == [{"ParticipantSession": []}]
    names = {p.get("name") or p.get("$ref") for p in photos["parameters"]}
    assert names == {"#/components/parameters/Cursor", "limit"}
    assert "published" in photos["x-scope-source"]
