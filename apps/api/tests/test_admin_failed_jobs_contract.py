"""Additive preservation, deterministic generation, strict live schemas and real payloads."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator
from test_admin_failed_jobs import all_items, exhausted, page, retry
from test_admin_failed_jobs import failed_jobs_case as _failed_jobs_case  # noqa: F401
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import admin

HERE = Path(__file__).resolve().parents[3] / "docs/api"


def spec():
    return yaml.safe_load((HERE / "marathon_photo_openapi_v0_12.yaml").read_text(encoding="utf-8"))


def test_failed_jobs_contract_additive_and_reproducible():
    old = yaml.safe_load((HERE / "marathon_photo_openapi_v0_11.yaml").read_text(encoding="utf-8"))
    current = spec()
    for path, operations in old["paths"].items():
        assert current["paths"][path] == operations
    for section, values in old["components"].items():
        for name, schema in values.items():
            assert current["components"][section][name] == schema
    assert runpy.run_path(str(HERE / "update_p3_014_contract.py"))["build"]() == current
    assert set(current["paths"]) - set(old["paths"]) == {
        "/admin/failed-jobs",
        "/admin/failed-jobs/{category}/{jobId}/retry",
    }


def test_failed_jobs_contract_live_schemas_and_bounds():
    current = spec()
    app = FastAPI()
    app.include_router(admin.router)
    live = app.openapi()
    convert = runpy.run_path(str(HERE / "update_p3_006_contract.py"))["oas30"]
    for name in (
        "AdminFailedJob",
        "AdminFailedJobList",
        "AdminJobRetryRequest",
        "AdminJobRetryView",
    ):
        generated = convert(live["components"]["schemas"][name])
        for value in generated.get("properties", {}).values():
            if value.get("nullable") and "enum" in value:
                value["enum"].append(None)
        assert generated == current["components"]["schemas"][name]
        assert generated["additionalProperties"] is False
    assert (
        convert(live["paths"]["/v1/admin/failed-jobs"]["get"]["parameters"])
        == (current["paths"]["/admin/failed-jobs"]["get"]["parameters"])
    )


def test_failed_jobs_contract_real_postgresql_payloads(request):
    w = request.getfixturevalue("_failed_jobs_case")
    jid, _ = exhausted(w)
    current = spec()
    for response, name in [(page(w), "AdminFailedJobList"), (retry(w, jid), "AdminJobRetryView")]:
        assert response.status_code == 200, response.text
        schema = {**current["components"]["schemas"][name], "components": current["components"]}
        OAS30Validator(schema).validate(response.json())
    assert all(x["jobId"] != str(jid) for x in all_items(w))
