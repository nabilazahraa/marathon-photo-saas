"""Apply P4-004 part 3 (clearing an enrolled face) to the newest versioned contract.

Reads the highest marathon_photo_openapi_v0_<N>.yaml and writes v0_<N+1>, so the version
is the next free one at the last rebase before merge (shared contract). Pass --base N to
rebuild from a specific version instead.

Adds POST /organizer/events/{eventId}/registrations/{registrationId}/face-enrollment/clear with
its schema from the live Pydantic model, and documents the face cleanup that a roster email
correction now performs.
"""

import argparse
import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import privacy_staff

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
PATH = "/organizer/events/{eventId}/registrations/{registrationId}/face-enrollment/clear"
EMAIL_PATH = "/organizer/events/{eventId}/registrations/{registrationId}/email"
TAG = "Staff privacy"
EMAIL_FACES = (
    " It also withdraws the registration's face consents, which hides its face matches and "
    "stops open face searches, and clears its enrolled face: the face may belong to the "
    "wrong person. The audit entry adds the face counts."
)


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def build(base: int) -> dict[str, Any]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " P4-004 part 3 lets organizers clear a runner's enrolled face on request, and a "
        "roster email correction clears the registration's face data."
    )
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec["components"]["schemas"]["FaceEnrollmentClearedView"] = live["FaceEnrollmentClearedView"]
    for name in ("Unauthorized", "Forbidden", "NotFound", "FeatureUnavailable"):
        if name not in spec["components"]["responses"]:
            raise SystemExit(f"base contract lacks components.responses.{name}")
    email = spec["paths"][EMAIL_PATH]["put"]
    if EMAIL_FACES not in email["description"]:
        email["description"] = email["description"].replace(
            " Audited as registration.email_changed",
            EMAIL_FACES + " Audited as registration.email_changed",
            1,
        )
        if EMAIL_FACES not in email["description"]:
            raise SystemExit("email change description changed; update this script")
    spec["paths"][PATH] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": [TAG],
            "security": [{"StaffJwt": []}],
            "parameters": [
                {"$ref": "#/components/parameters/EventId"},
                {
                    "name": "registrationId",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string", "format": "uuid"},
                },
            ],
            "summary": "Clear a registration's enrolled face on the runner's request",
            "operationId": "clearRegistrationFaceEnrollment",
            "responses": {
                "200": {
                    "description": "What was cleared (counts only).",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/FaceEnrollmentClearedView"}
                        }
                    },
                },
                "401": {"$ref": "#/components/responses/Unauthorized"},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "404": {"$ref": "#/components/responses/NotFound"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
            "description": "Organization owners and admins only (event management rights); "
            "photographers are refused and other tenants, other events' registrations and "
            "unknown ids get 404. Takes the registration's enrolled face out of service (the "
            "worker then deletes it from the face provider), stops its open face searches, "
            "and records the clearance so the runner may enrol a new selfie. The runner's "
            "face consent and the photos already found by face stay. Audited as "
            "registration.face_enrollment_cleared with counts only. Repeating it changes "
            "nothing and is not audited again. Face data is never returned.",
        }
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
