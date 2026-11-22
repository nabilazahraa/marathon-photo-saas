"""Generate additive v0.11 from preserved v0.10; run in the locked API environment."""

import copy
import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import pricing, progress

HERE = Path(__file__).resolve().parent
WARNING_DESCRIPTION = (
    "Null means no fee contract. For a positive included-photo allowance, none is below 80%, "
    "warning is at least 80% and below 100%, notice is exactly 100%, exceeded is above 100%. "
    "Compare net accepted ledger usage with integers, never floating point. Owner-approved "
    "zero-allowance rule (Shaheer Tariq, 21 November 2026): zero usage is none, positive usage "
    "is exceeded, and a valid reversal to zero clears the notice. No percentage is calculated "
    "or returned. A zero-allowance contract is distinct from no contract; all net accepted "
    "photos above zero retain the existing exact overage calculation. API-visible only; "
    "viewing usage sends no notifications or charges."
)
PROGRESS_DESCRIPTION = (
    "One PostgreSQL statement snapshot includes all counts, current batch statuses and live "
    "organization/membership/assignment/ownership checks under transaction-local tenant FORCE "
    "RLS; verified staff identity is rechecked using the existing identity ticket/user SHARE "
    "lock. No batch/photo/job locks, storage calls, reconciliation, usage or audit writes. "
    "Counts are overlapping operational metrics, not a partition: uploadedCount counts "
    "completed upload sessions (including rejected/duplicate/failed validation), "
    "uploadAttemptCount counts all sessions, uploadingCount counts initiated/uploading "
    "sessions, validationPendingCount counts completed sessions with missing/queued/running "
    "validation, rejectedCount/duplicateCount/validationFailedCount count their unique "
    "validation receipts (rejected/duplicate/dead_letter). abandonedCount counts expired or "
    "aborted sessions. acceptedPhotoCount counts persisted unique photo rows, independently "
    "of billing reversals. processingCount counts photos with any queued/running processing "
    "job; processingFailedCount counts photos with any failed/dead_letter job. All job kinds "
    "and versions participate as in P3-010, but each photo counts once per metric. A photo "
    "may be both processing and failed across stages/versions; an older terminal failure "
    "remains visible. failedCount is abandonedCount + validationFailedCount + "
    "processingFailedCount; rejected is reported separately. publishedCount counts only "
    "photos currently publication_status=published, irrespective of other jobs; published_at "
    "is untouched. batches counts persisted uploading/processing/completed/failed batches; "
    "these can lag worker completion until P3-010 reconciliation. Empty event/batch yields "
    "zero counts. No wall-clock expiry or inferred completion; cleanup never removes "
    "acceptance history. See p3-013-runtime.md for exact definitions and snapshot limits."
)


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_10.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.11.0"
    spec["info"]["description"] += " P3-013 adds scoped pipeline progress and API usage warnings."
    app = FastAPI()
    app.include_router(progress.router, prefix="/organizer")
    app.include_router(pricing.router)
    live = app.openapi()
    for name in ("PipelineProgress", "PipelineBatchCounts"):
        spec["components"]["schemas"][name] = helpers["oas30"](live["components"]["schemas"][name])
    spec["components"]["schemas"]["PipelineProgress"]["properties"]["batchStatus"]["enum"].append(
        None
    )
    schema = spec["components"]["schemas"]["UsageSummary"]
    schema["properties"]["allowanceWarning"] = helpers["oas30"](
        live["components"]["schemas"]["UsageView"]["properties"]["allowanceWarning"]
    )
    schema["properties"]["allowanceWarning"]["description"] = WARNING_DESCRIPTION
    # OAS 3.0 validators apply enum separately from nullable. Include null in
    # the enum as well, preserving the runtime's no-contract representation.
    schema["properties"]["allowanceWarning"]["enum"].append(None)
    schema["required"].append("allowanceWarning")
    usage = spec["paths"]["/organizer/events/{eventId}/usage"]["get"]
    usage["description"] = (
        "Preserves the P2-011 net usage ledger, active registrations, nullable fee contract, "
        "remaining allowance and exact decimal-string minor currency overage. All values and "
        "live billing authority share one PostgreSQL statement snapshot. " + WARNING_DESCRIPTION
    )
    usage["responses"]["200"]["description"] = (
        "Current ledger usage, contract and allowance warning."
    )
    usage["x-scope-source"] = (
        "Verified Cognito subject and active application identity, organization and membership. "
        "Owners/admins have organization-wide event billing authority without assignments; "
        "billing members require active event assignment. Photographers/viewers denied."
    )
    for path, item in live["paths"].items():
        if not path.endswith(("/pipeline-progress", "/progress")):
            continue
        path = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + helpers["camel"](m[1]) + "}", path)
        operation = helpers["oas30"](copy.deepcopy(item["get"]))
        batch = path.endswith("/progress")
        operation["operationId"] = "getUploadBatchProgress" if batch else "getEventPipelineProgress"
        operation["security"] = [{"StaffJwt": []}]
        operation["x-runtime-status"] = "implemented"
        operation["x-required-roles"] = {
            "organization": ["owner", "admin"] + (["photographer"] if batch else []),
            "event": ["photographer"] if batch else [],
        }
        operation["x-scope-source"] = (
            "Verified Cognito subject -> active application user, organization and membership. "
            "Owner/admin organization-wide event authority requires no separate assignment. "
            + (
                "Photographers require active photographer membership AND active photographer "
                "event assignment AND ownership of the requested batch. Other batches are 404; "
                "no event-wide totals or private session metadata are exposed."
                if batch
                else "Photographers cannot access this event aggregate."
            )
            + " Billing-only/viewer members are denied; selectors confer no rights."
        )
        operation["description"] = operation["x-scope-source"] + " " + PROGRESS_DESCRIPTION
        for param in operation.get("parameters", []):
            param["name"] = helpers["camel"](param["name"])
        for code, name in [
            (401, "Unauthorized"),
            (403, "Forbidden"),
            (404, "NotFound"),
            (422, "Unprocessable"),
            (503, "FeatureUnavailable"),
        ]:
            operation["responses"][str(code)] = {"$ref": f"#/components/responses/{name}"}
        spec["paths"][path] = {"get": operation}
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_11.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
