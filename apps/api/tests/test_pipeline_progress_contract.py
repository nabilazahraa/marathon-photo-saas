"""Reproducible additive v0.11 and real response validation against its contract."""

import copy
import runpy
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator
from test_pipeline_progress import accept, counts
from test_pipeline_progress import progress_case as _progress_case  # noqa: F401
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_usage_warnings import contract, usage
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import pricing, progress

API = Path(__file__).resolve().parents[3] / "docs/api"
SPEC = yaml.safe_load((API / "marathon_photo_openapi_v0_11.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def progress_case(request):
    return request.getfixturevalue("_progress_case")


def test_pipeline_progress_contract_preserves_v0_10_and_reproduces():
    previous = yaml.safe_load(
        (API / "marathon_photo_openapi_v0_10.yaml").read_text(encoding="utf-8")
    )
    assert runpy.run_path(str(API / "update_p3_013_contract.py"))["build"]() == SPEC
    for path, item in previous["paths"].items():
        if path != "/organizer/events/{eventId}/usage":
            assert SPEC["paths"][path] == item
    for name, schema in previous["components"]["schemas"].items():
        current = copy.deepcopy(SPEC["components"]["schemas"][name])
        if name == "UsageSummary":
            current["properties"].pop("allowanceWarning")
            current["required"].remove("allowanceWarning")
        assert current == schema
    for schema in SPEC["components"]["schemas"].values():
        OAS30Validator.check_schema(schema)
    old = previous["paths"]["/organizer/events/{eventId}/usage"]["get"]
    new = SPEC["paths"]["/organizer/events/{eventId}/usage"]["get"]
    for key in ("operationId", "parameters", "security", "x-required-roles"):
        assert old[key] == new[key]


def test_pipeline_progress_contract_runtime_schemas_and_scope():
    app = FastAPI()
    app.include_router(progress.router)
    app.include_router(pricing.router)
    live = app.openapi()
    convert = runpy.run_path(str(API / "update_p3_006_contract.py"))["oas30"]
    for name in ("PipelineProgress", "PipelineBatchCounts"):
        schema = copy.deepcopy(SPEC["components"]["schemas"][name])
        if name == "PipelineProgress":
            schema["properties"]["batchStatus"]["enum"].remove(None)
        assert schema == convert(live["components"]["schemas"][name])
    warning = copy.deepcopy(
        SPEC["components"]["schemas"]["UsageSummary"]["properties"]["allowanceWarning"]
    )
    assert "Owner-approved" in warning.pop("description")
    warning["enum"].remove(None)
    assert warning == convert(
        live["components"]["schemas"]["UsageView"]["properties"]["allowanceWarning"]
    )
    for suffix in ("/pipeline-progress", "/upload-batches/{batchId}/progress"):
        op = SPEC["paths"]["/organizer/events/{eventId}" + suffix]["get"]
        assert set(op["responses"]) >= {"200", "401", "403", "404", "422", "503"}
        assert "no separate assignment" in op["x-scope-source"]
        assert op["security"] == [{"StaffJwt": []}]


def test_pipeline_progress_contract_real_responses(progress_case):
    w = progress_case
    bid, _, _ = accept(w)
    schemas = SPEC["components"]["schemas"]
    # Bundle components for resolution just as the existing runtime contract tests.
    validator = OAS30Validator({**schemas["PipelineProgress"], "components": SPEC["components"]})
    for payload in (counts(w), counts(w, bid, actor="photo")):
        validator.validate(payload)
        assert not any(
            word in str(payload) for word in ("objectKey", "sourceFilename", "@", "lease", "etag")
        )
    validator = OAS30Validator({**schemas["UsageSummary"], "components": SPEC["components"]})
    validator.validate(usage(w))
    for included in (0, 1, 10):
        contract(w, included)
        validator.validate(usage(w))
