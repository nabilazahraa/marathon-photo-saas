"""Apply P4-004 (staff privacy controls, part 1: roster email correction) to the newest
versioned contract.

Reads the highest marathon_photo_openapi_v0_<N>.yaml and writes v0_<N+1>, so the version
is the next free one at the last rebase before merge (shared contract). Pass --base N to
rebuild from a specific version instead.

Adds PUT /organizer/events/{eventId}/registrations/{registrationId}/email with its request
schema from the live Pydantic model. Face settings follow after P4-003.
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
PATH = "/organizer/events/{eventId}/registrations/{registrationId}/email"


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def build(base: int) -> dict[str, Any]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " P4-004 adds roster email correction by event owners and admins; it voids open "
        "sign-in codes and revokes the registration's participant sessions."
    )
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec["components"]["schemas"]["RegistrationEmailChange"] = live["RegistrationEmailChange"]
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
    spec["paths"][PATH] = {
        "put": {
            "x-runtime-status": "implemented",
            "tags": ["Staff privacy"],
            "summary": "Correct a registration's roster email",
            "operationId": "changeRegistrationEmail",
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
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/RegistrationEmailChange"}
                    }
                },
            },
            "responses": {
                "200": {
                    "description": "The registration with its corrected email.",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/Registration"}
                        }
                    },
                },
                "401": {"$ref": "#/components/responses/Unauthorized"},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "404": {"$ref": "#/components/responses/NotFound"},
                "409": {"$ref": "#/components/responses/Conflict"},
                "422": {"$ref": "#/components/responses/Unprocessable"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
            "description": (
                "Organization owners and admins with roster rights for the event only "
                "(FR-AUT-06); photographers and other staff are refused and other tenants "
                "get 404. The email is trimmed, lower-cased and validated like a roster import "
                "row. In one transaction the change voids the registration's open sign-in "
                "codes and revokes its participant sessions; earlier codes keep the address "
                "they were sent to. Audited as registration.email_changed with counts only, "
                "never the addresses. The same email is a no-op without an audit entry. "
                "There is no participant email recovery flow."
            ),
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
