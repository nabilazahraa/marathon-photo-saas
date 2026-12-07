"""P4-001: the newest contract documents emailed-code sign-in exactly as the API serves it."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import participant

API = Path(__file__).resolve().parents[3] / "docs/api"
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")


def newest_spec() -> dict:
    version = max(int(m.group(1)) for p in API.iterdir() if (m := NAME.match(p.name)))
    return yaml.safe_load((API / f"marathon_photo_openapi_v0_{version}.yaml").read_text())


def live_schemas() -> dict:
    helpers = runpy.run_path(str(API / "update_p3_006_contract.py"))
    app = FastAPI()
    app.include_router(participant.router)
    return helpers["oas30"](app.openapi()["components"]["schemas"])


def test_sign_in_schemas_match_the_live_api():
    spec, live = newest_spec(), live_schemas()
    schemas = spec["components"]["schemas"]
    assert "MagicLinkRequest" not in schemas
    assert schemas["SignInCodeRequest"] == live["CodeRequest"]
    assert schemas["SignInChallenge"] == live["ChallengeHandleView"]
    assert schemas["SignInCodeConsume"] == live["CodeConsumeRequest"]


def test_sign_in_operations_take_handle_and_code_only():
    paths = newest_spec()["paths"]
    request = paths["/participant/auth/challenges"]["post"]
    consume = paths["/participant/auth/consume"]["post"]
    assert request["operationId"] == "requestSignInCode"
    assert consume["operationId"] == "consumeSignInCode"
    assert request["responses"]["202"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/SignInChallenge"
    }
    assert consume["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/SignInCodeConsume"
    }
    for path in (
        "/participant/auth/challenges",
        "/participant/auth/consume",
        "/participant/auth/logout",
        "/participant/me",
    ):
        for operation in paths[path].values():
            assert operation["x-runtime-status"] == "implemented"
    assert "token" not in yaml.safe_dump(consume["requestBody"])
