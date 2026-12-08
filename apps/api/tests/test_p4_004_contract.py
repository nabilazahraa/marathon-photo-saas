"""P4-004: the newest contract documents roster email correction as the API serves it."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import privacy_staff

API = Path(__file__).resolve().parents[3] / "docs/api"
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
PATH = "/organizer/events/{eventId}/registrations/{registrationId}/email"


def newest_spec() -> dict:
    version = max(int(m.group(1)) for p in API.iterdir() if (m := NAME.match(p.name)))
    return yaml.safe_load((API / f"marathon_photo_openapi_v0_{version}.yaml").read_text())


def test_email_change_schema_matches_the_live_api():
    helpers = runpy.run_path(str(API / "update_p3_006_contract.py"))
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec = newest_spec()
    assert (
        spec["components"]["schemas"]["RegistrationEmailChange"] == live["RegistrationEmailChange"]
    )
    operation = spec["paths"][PATH]["put"]
    assert operation["x-runtime-status"] == "implemented"
    assert operation["security"] == [{"StaffJwt": []}]
    # Every status the route can answer is documented, under the router's own tag.
    assert set(operation["responses"]) == {"200", "401", "403", "404", "409", "422", "503"}
    assert operation["tags"] == list(privacy_staff.router.tags)


FACE_PATH = "/organizer/events/{eventId}/face-settings"


def test_face_settings_match_the_live_api():
    helpers = runpy.run_path(str(API / "update_p3_006_contract.py"))
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec = newest_spec()
    for name in ("FaceSettingsChange", "FaceSettingsView"):
        assert spec["components"]["schemas"][name] == live[name]
    operations = spec["paths"][FACE_PATH]
    assert set(operations) == {"get", "put"}
    assert set(operations["get"]["responses"]) == {"200", "401", "403", "404", "503"}
    assert set(operations["put"]["responses"]) == {"200", "401", "403", "404", "409", "422", "503"}
    for operation in operations.values():
        assert operation["x-runtime-status"] == "implemented"
        assert operation["security"] == [{"StaffJwt": []}]
        assert operation["tags"] == list(privacy_staff.router.tags)


CLEAR_PATH = "/organizer/events/{eventId}/registrations/{registrationId}/face-enrollment/clear"


def test_face_enrollment_clear_matches_the_live_api():
    helpers = runpy.run_path(str(API / "update_p3_006_contract.py"))
    app = FastAPI()
    app.include_router(privacy_staff.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec = newest_spec()
    schema = spec["components"]["schemas"]["FaceEnrollmentClearedView"]
    assert schema == live["FaceEnrollmentClearedView"]
    operations = spec["paths"][CLEAR_PATH]
    assert set(operations) == {"post"}
    operation = operations["post"]
    assert set(operation["responses"]) == {"200", "401", "403", "404", "503"}
    assert operation["x-runtime-status"] == "implemented"
    assert operation["security"] == [{"StaffJwt": []}]
    assert operation["tags"] == list(privacy_staff.router.tags)
    # The email correction documents its face cleanup.
    assert "clears its enrolled face" in spec["paths"][PATH]["put"]["description"]
