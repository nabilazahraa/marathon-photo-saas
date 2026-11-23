"""Generate additive v0.13 from preserved v0.12 and the live photo library router."""

import copy
import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import organizer, roster

HERE = Path(__file__).resolve().parent
DESCRIPTION = (
    "Owner/admin organizer photo library for one event, keyset-paged by photo id. Live "
    "organization and membership authority shares the page's statement snapshot under "
    "transaction-local tenant FORCE RLS; verified staff identity is rechecked with the "
    "existing identity ticket/user SHARE lock. Returns metadata only: hex SHA-256 checksum, "
    "size, type, dimensions, capture/upload/publication times, processing and publication "
    "status and the uploading photographer's membership id and display name. Never returns "
    "object keys, source filenames or participant data; previews use the signed preview-URL "
    "route. Photographers, billing and viewers are refused. No locks on photos or jobs."
)


def build():
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_12.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.13.0"
    spec["info"]["description"] += " P3-017 adds the read-only organizer photo library."
    app = FastAPI()
    app.include_router(organizer.router)
    app.include_router(roster.router)
    live = app.openapi()
    for name in ("PhotoLibraryItem", "PhotoLibraryList"):
        schema = helpers["oas30"](live["components"]["schemas"][name])
        for prop in schema.get("properties", {}).values():
            if prop.get("nullable") and "enum" in prop:
                prop["enum"].append(None)
        spec["components"]["schemas"][name] = schema
    path = "/v1/organizer/events/{event_id}/photos"
    target = re.sub(r"\{([a-z_]+)\}", lambda m: "{" + helpers["camel"](m[1]) + "}", path)
    operation = helpers["oas30"](copy.deepcopy(live["paths"][path]["get"]))
    operation["operationId"] = "listEventPhotos"
    operation["security"] = [{"StaffJwt": []}]
    operation["x-runtime-status"] = "implemented"
    operation["x-required-roles"] = {"organization": ["owner", "admin"], "event": []}
    operation["x-scope-source"] = (
        "Verified Cognito subject -> active application user, organization and owner/admin "
        "membership, rechecked live in the page statement."
    )
    operation["description"] = DESCRIPTION
    for parameter in operation.get("parameters", []):
        parameter["name"] = helpers["camel"](parameter["name"])
    for status, name in [
        (401, "Unauthorized"),
        (403, "Forbidden"),
        (404, "NotFound"),
        (422, "Unprocessable"),
        (503, "FeatureUnavailable"),
    ]:
        operation["responses"][str(status)] = {"$ref": f"#/components/responses/{name}"}
    spec["paths"].setdefault(target.removeprefix("/v1"), {})["get"] = operation
    # Additive optional exact-bib filter on the roster list (used by bib correction).
    roster_get = spec["paths"]["/organizer/events/{eventId}/registrations"]["get"]
    live_roster = live["paths"]["/v1/organizer/events/{event_id}/registrations"]["get"]
    bib = next(p for p in live_roster["parameters"] if p["name"] == "bibNumber")
    bib = helpers["oas30"](copy.deepcopy(bib))
    bib["description"] = (
        "Optional exact bib match (text; leading zeros are significant). Same roster "
        "authority as the unfiltered list."
    )
    roster_get.setdefault("parameters", []).append(bib)
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_13.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
