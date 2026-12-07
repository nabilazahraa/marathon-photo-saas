"""Apply P4-001 (participant emailed-code sign-in) to the newest versioned contract.

Reads the highest marathon_photo_openapi_v0_<N>.yaml and writes v0_<N+1>, so the version
is the next free one at the last rebase before merge (shared contract). Pass --base N to
rebuild from a specific version instead.

Changes: the Magic Link request and token consume become a code request that returns a
challenge handle and a consume that takes handle plus 6-digit code; request bodies come
from the live Pydantic schemas. All four participant auth operations are implemented.
"""

import argparse
import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import participant

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
AUTH = "/participant/auth"


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def build(base: int) -> dict[str, Any]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " P4-001 replaces the Magic Link with a 6-digit code emailed through SES: the request "
        "always returns a server-issued challenge handle, and the code is submitted with that "
        "handle only."
    )
    app = FastAPI()
    app.include_router(participant.router, prefix="")
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    schemas = spec["components"]["schemas"]
    schemas.pop("MagicLinkRequest", None)
    schemas["SignInCodeRequest"] = live["CodeRequest"]
    schemas["SignInChallenge"] = live["ChallengeHandleView"]
    schemas["SignInCodeConsume"] = live["CodeConsumeRequest"]
    paths = spec["paths"]
    for path in (f"{AUTH}/challenges", f"{AUTH}/consume", f"{AUTH}/logout", "/participant/me"):
        for operation in paths[path].values():
            operation["x-runtime-status"] = "implemented"

    challenge = paths[f"{AUTH}/challenges"]["post"]
    challenge.pop("x-depends-on", None)
    challenge["operationId"] = "requestSignInCode"
    challenge["summary"] = "Request a 6-digit sign-in code with event, bib and registered email"
    challenge["description"] = (
        "Requires the configured web Origin. Every syntactically valid request gets the same "
        "202 body shape: a server-issued challenge handle and a generic message, whether or "
        "not a registration matched, after the same minimum response time. The server "
        "resolves the organization from the published event; no caller organization or "
        "registration value is accepted. The registration is found by its event-scoped bib "
        "and the email compared as keyed verifiers; on a match a code valid for 10 minutes is "
        "queued for the roster address only, and any earlier open code for the registration "
        "stops working. Codes are stored only as a keyed hash bound to the challenge. Limits: "
        "per source and per email (429, applied alike to matched and unmatched requests) and "
        "codes per registration per hour and failed-code locks (silent, so a limit never "
        "reveals a registration). The source is the connected peer, or the address forwarded "
        "by the web server with the shared proxy secret (IPv6 counted per /64); the secret "
        "without a usable address is refused with 503. "
        "503 when no email sender is configured."
    )
    challenge["requestBody"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/SignInCodeRequest"
    }
    challenge["responses"]["202"] = {
        "description": "Challenge handle and generic message; does not enumerate participants.",
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/SignInChallenge"}}
        },
    }
    challenge["responses"]["403"] = {"$ref": "#/components/responses/Forbidden"}
    challenge["responses"]["503"] = {"$ref": "#/components/responses/FeatureUnavailable"}

    consume = paths[f"{AUTH}/consume"]["post"]
    consume["operationId"] = "consumeSignInCode"
    consume["summary"] = "Submit the emailed code with its challenge handle"
    consume["description"] = (
        "Requires the configured web Origin. After the per-source attempt limit is counted, "
        "the handle's signature is verified before any tenant data is read, and the tenant is "
        "resolved again from its event by the server. The challenge "
        "is locked and consumed once under RLS, checking login purpose, active registration, "
        "expiry, 5 wrong codes per challenge and failed attempts summed per registration "
        "across challenges (sign-in for the registration pauses for a fixed period past the "
        "limit; from the 10th failure in a day it pauses after the latest failed code for 30 "
        "minutes, doubling every 5 failures up to 4 hours). Every refusal is the same 401 "
        "after the "
        "same minimum response time; attempts are also limited per source (429)."
    )
    consume["requestBody"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/SignInCodeConsume"
    }
    consume["responses"]["204"]["headers"]["Set-Cookie"]["description"] = (
        "participant_session=<S1 signed opaque credential>; Max-Age=7200; Path=/v1/participant; "
        "Secure; HttpOnly; SameSite=Strict. Event and registration bound; revoked on the "
        "server by logout; no secret in the body."
    )
    consume["responses"]["401"] = {"$ref": "#/components/responses/Unauthorized"}
    consume["responses"]["403"] = {"$ref": "#/components/responses/Forbidden"}

    responses = spec["components"]["responses"]
    for name in ("Forbidden", "Unauthorized", "FeatureUnavailable"):
        if name not in responses:
            raise SystemExit(f"base contract lacks components.responses.{name}")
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
