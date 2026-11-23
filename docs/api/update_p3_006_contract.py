"""Build v0.5 from historical v0.4 plus the implemented P3-006 router.

Run with the locked API environment from the repository root. No database/network.
"""

import copy
import re
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import uploads

HERE = Path(__file__).resolve().parent


def camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(word.title() for word in tail)


# P3-023 part-integrity fields are documented from v0.13; earlier contracts stay frozen.
P3_023_FIELDS = {
    "UploadPartRequest": ["contentLength", "checksumSha256"],
    "UploadCompletedPart": ["checksumSha256"],
}


def without_p3_023(schemas: dict[str, Any]) -> dict[str, Any]:
    for name, fields in P3_023_FIELDS.items():
        schema = schemas.get(name)
        if schema is None:
            continue
        for field in fields:
            schema["properties"].pop(field, None)
            if field in schema.get("required", []):
                schema["required"].remove(field)
    return schemas


def oas30(value: Any) -> Any:
    if isinstance(value, list):
        return [oas30(item) for item in value]
    if not isinstance(value, dict):
        return value
    value = {key: oas30(item) for key, item in value.items()}
    choices = value.get("anyOf", [])
    if any(item.get("type") == "null" for item in choices):
        remaining = [item for item in choices if item.get("type") != "null"]
        value.pop("anyOf")
        value["nullable"] = True
        if len(remaining) == 1:
            value.update(remaining[0])
        else:
            value["anyOf"] = remaining
    return value


def build() -> dict[str, Any]:
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_4.yaml").read_text())
    spec["info"]["version"] = "0.5.0"
    # Apply the active Phase 3 ownership decision to the new contract only.
    # Historical contracts and other phases retain their original assignments.
    for item in spec["paths"].values():
        for operation in item.values():
            if isinstance(operation, dict) and operation.get("x-gated", {}).get("phase") == 3:
                operation["x-gated"]["owner"] = "Shaheer Tariq"
    spec["components"]["responses"]["FeatureUnavailable"]["description"] = (
        "Feature or provider unavailable; generic retryable response without provider diagnostics."
    )
    spec["info"]["description"] += (
        " P3-006 adds audited upload windows and photographer-only multipart receipts, "
        "up to 2,000 sessions per batch and 24-hour resume. See p3-006-runtime.md. "
        "Completed receipts are not accepted photos; validation, usage and validation enqueue "
        "integration remain P3-007. Lambda remains disabled."
    )
    app = FastAPI()
    app.include_router(uploads.router, prefix="/organizer")
    generated = app.openapi()
    # Preserve the historical v0.5 receipt contract. P3-007's additive fields are
    # described and checked against live runtime in v0.6, not retrofitted here.
    for name, fields in {
        "UploadSessionCreate": ["sourceFilename"],
        "UploadBatchView": [
            "validationPendingCount",
            "rejectedCount",
            "duplicateCount",
            "validationFailedCount",
        ],
        "UploadSessionView": ["validationStatus", "validationErrorCode", "photoId"],
    }.items():
        for field in fields:
            generated["components"]["schemas"][name]["properties"].pop(field, None)
    spec["components"]["schemas"].update(without_p3_023(oas30(generated["components"]["schemas"])))
    for path, methods in generated["paths"].items():
        if path.endswith("/upload-batches/{batch_id}/complete"):
            continue  # P3-010 is documented separately; keep historical v0.5 unchanged.
        path = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + camel(m[1]) + "}", path)
        for method, source in methods.items():
            operation = oas30(copy.deepcopy(source))
            operation["x-runtime-status"] = "implemented"
            operation["security"] = [{"StaffJwt": []}]
            operation["x-required-roles"] = {
                "organization": ["owner", "admin"] if method == "put" else ["photographer"],
                "event": [] if "upload-window" in path else ["photographer"],
            }
            if path.endswith("/upload-window") and method == "get":
                operation["x-required-roles"] = {
                    "organization": ["owner", "admin"],
                    "event": ["manager", "editor", "photographer", "viewer"],
                }
            for param in operation.get("parameters", []):
                param["name"] = camel(param["name"])
            for status, name in [
                (401, "Unauthorized"),
                (403, "Forbidden"),
                (404, "NotFound"),
                (409, "Conflict"),
                (422, "Unprocessable"),
                (503, "FeatureUnavailable"),
            ]:
                operation["responses"][str(status)] = {"$ref": f"#/components/responses/{name}"}
            if "201" in operation["responses"]:
                operation["responses"]["200"] = copy.deepcopy(operation["responses"]["201"])
                operation["responses"]["200"]["description"] = (
                    "Existing record for this client UUID"
                )
            spec["paths"].setdefault(path, {})[method] = operation
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_5.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
