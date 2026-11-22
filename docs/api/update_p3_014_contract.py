"""Generate additive v0.12 from preserved v0.11 and the live admin router."""

import copy
import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import admin

HERE = Path(__file__).resolve().parent
DESCRIPTION = (
    "Verified staff identity identifies the actor; the database rechecks and locks an active "
    "application user and active platform-admin record. JWT groups and tenant selectors grant "
    "no authority. Only safe operational identifiers, bounded counters, enumerated error codes "
    "and timestamps are returned. No image/participant information, storage keys, filenames, "
    "message bodies, tokens, receipts or raw exceptions. See p3-014-runtime.md. "
)


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_11.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.12.0"
    spec["info"]["description"] += " P3-014 adds conservative failed-job review and cleanup retry."
    app = FastAPI()
    app.include_router(admin.router)
    live = app.openapi()
    for name in (
        "AdminFailedJob",
        "AdminFailedJobList",
        "AdminJobRetryRequest",
        "AdminJobRetryView",
    ):
        schema = helpers["oas30"](live["components"]["schemas"][name])
        for prop in schema.get("properties", {}).values():
            if prop.get("nullable") and "enum" in prop:
                prop["enum"].append(None)
        spec["components"]["schemas"][name] = schema
    for path, methods in live["paths"].items():
        if "/failed-jobs" not in path:
            continue
        target = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + helpers["camel"](m[1]) + "}", path)
        for method, source in methods.items():
            operation = helpers["oas30"](copy.deepcopy(source))
            operation["operationId"] = (
                "listAdminFailedJobs" if method == "get" else "retryAdminFailedJob"
            )
            operation["security"] = [{"StaffJwt": []}]
            operation["x-runtime-status"] = "implemented"
            operation["x-scope-source"] = (
                "Verified Cognito subject and live database platform-admin authorization."
            )
            operation["description"] = DESCRIPTION + (
                "Lists processing failed/dead_letter, validation dead_letter, duplicate-cleanup "
                "dead_letter, publication dead_letter, bib-rematch dead_letter and upload-cleanup "
                "dead_letter. Validation rejections are business results, excluded. Lexicographic "
                "(category,job UUID) keyset pagination, 1-100 rows (default 50); "
                "nextCursor is null "
                "at the end. Each page is a current database view; concurrent transitions may "
                "remove entries. Retryable is advisory: only exhausted upload-cleanup jobs with "
                "no lease and valid terminal source scope qualify; retry rechecks under lock. "
                "Other categories, including non-exhausted failed processing, are non-retryable."
                if method == "get"
                else "Requires an empty JSON object; no client state or scope overrides. Only "
                "upload_cleanup is supported. Locks the canonical job and rechecks terminal "
                "upload/rejected-validation scope. Dead-letter count 5 becomes pending count 0 "
                "through existing P3-010 retry_upload_cleanup: explicit Shaheer Tariq exception "
                "applies only to upload_cleanup_jobs. Other exhausted budgets and processing "
                "identities remain unchanged. Transition and sanitized platform audit commit "
                "atomically. Pending replay returns transitioned=false without resetting attempts "
                "or auditing again; running/completed/protected/ineligible work returns 409. "
                "Unsupported categories return 409, unknown upload-cleanup UUID 404. A 200 means "
                "durable cleanup intent exists, not queue delivery or completed cleanup. Existing "
                "trusted event-scoped P3-010 recovery must consume it; no network work in the API. "
                "Lease fencing, abort settling and original-reference protection remain in that "
                "worker. No processing, validation, duplicate-cleanup, publication or bib-rematch "
                "budget resets, terminal revival, biometric activation or new processing version."
            )
            for parameter in operation.get("parameters", []):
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
            spec["paths"].setdefault(target.removeprefix("/v1"), {})[method] = operation
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_12.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
