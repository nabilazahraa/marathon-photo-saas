"""Apply P4-004 part 2 (organizer face settings) to the newest versioned contract.

Reads the highest marathon_photo_openapi_v0_<N>.yaml and writes v0_<N+1>, so the version
is the next free one at the last rebase before merge (shared contract). Pass --base N to
rebuild from a specific version instead.

Adds GET and PUT /organizer/events/{eventId}/face-settings with their schemas from the
live Pydantic models.
"""

import argparse
import copy
import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import privacy_staff

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
PATH = "/organizer/events/{eventId}/face-settings"
TAG = "Staff privacy"
RULES = (
    "Organization owners and admins only (event management rights); photographers are "
    "refused and other tenants get 404. Face data is never returned."
)


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def view_response(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/FaceSettingsView"}}
        },
    }


def build(base: int) -> dict[str, Any]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " P4-004 part 2 adds organizer face settings: turning face indexing on records the "
        "organizer's attestation, and turning it off revokes it for good."
    )
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in ("FaceSettingsChange", "FaceSettingsView"):
        spec["components"]["schemas"][name] = live[name]
    for name in (
        "Unauthorized",
        "Forbidden",
        "NotFound",
        "Conflict",
        "Unprocessable",
        "FeatureUnavailable",
    ):
        if name not in spec["components"]["responses"]:
            raise SystemExit(f"base contract lacks components.responses.{name}")
    common = {
        "x-runtime-status": "implemented",
        "tags": [TAG],
        "security": [{"StaffJwt": []}],
        "parameters": [{"$ref": "#/components/parameters/EventId"}],
    }
    spec["paths"][PATH] = {
        "get": {
            **copy.deepcopy(common),
            "summary": "Read an event's face settings and attestation",
            "operationId": "getEventFaceSettings",
            "responses": {
                "200": view_response("The event's face settings."),
                "401": {"$ref": "#/components/responses/Unauthorized"},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "404": {"$ref": "#/components/responses/NotFound"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
            "description": RULES
            + " deleteAfter is the event's face-data deadline: gallery close or 90 days "
            "after the event (or after the first attestation when it has no start time); "
            "turning on caps it, so a later start-date edit can only bring it forward. "
            "indexingEnabled and searchEnabled are true only under an active attestation.",
        },
        "put": {
            **copy.deepcopy(common),
            "summary": "Turn an event's face indexing and selfie search on or off",
            "operationId": "changeEventFaceSettings",
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/FaceSettingsChange"}
                    }
                },
            },
            "responses": {
                "200": view_response("The event's face settings after the change."),
                "401": {"$ref": "#/components/responses/Unauthorized"},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "404": {"$ref": "#/components/responses/NotFound"},
                "409": {"$ref": "#/components/responses/Conflict"},
                "422": {"$ref": "#/components/responses/Unprocessable"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
            "description": RULES
            + " Search needs indexing (422 otherwise). Turning indexing on when no "
            "attestation is active records one; attestationVersion must equal "
            "currentAttestationVersion from the GET (422 otherwise). Turning indexing off "
            "revokes the attestation, which makes the event's face data due for deletion; "
            "turning on again afterwards is refused (409). Turning on is also refused for an "
            "archived event, an event past its face-data deadline, an event whose face data "
            "deletion was requested, a synthetic test configuration or another collection "
            "name; canTurnOn reflects these. Pausing search or "
            "turning off is allowed in every state. Only photos accepted while indexing is on "
            "are scanned; photos uploaded earlier are not indexed. Audited as "
            "event.face_settings_changed with the settings, whether an attestation was "
            "recorded or revoked, and its version only. A repeated request changes nothing.",
        },
    }
    return spec


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=int, default=None)
    base = parser.parse_args().base
    base = latest_version() if base is None else base
    (HERE / f"marathon_photo_openapi_v0_{base + 1}.yaml").write_text(
        yaml.safe_dump(build(base), sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
