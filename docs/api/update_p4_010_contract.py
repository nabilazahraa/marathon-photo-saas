"""Write the next OpenAPI version for P4-010 email-only participant sign-in.

The sign-in code request no longer needs a bib: the registration is found by the event and
the registered email. Run from any directory: python docs/api/update_p4_010_contract.py
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import participant

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
PATH = "/participant/auth/challenges"


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def build(base: int) -> dict[str, Any]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " P4-010 makes participant sign-in email only: the code request names the event and "
        "the registered email, and bibNumber is optional, deprecated and ignored."
    )
    app = FastAPI()
    app.include_router(participant.router, prefix="")
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    spec["components"]["schemas"]["SignInCodeRequest"] = live["CodeRequest"]
    operation = spec["paths"][PATH]["post"]
    operation["summary"] = "Request a 6-digit sign-in code with event and registered email"
    operation["description"] = (
        "Requires the configured web Origin. Every syntactically valid request gets the same "
        "202 body shape: a server-issued challenge handle and a generic message, whether or "
        "not a registration matched, after the same minimum response time. The server "
        "resolves the organization from the published event; no caller organization or "
        "registration value is accepted. P4-010 (owner decision 11 December 2026): no bib is "
        "asked for. The registration is the one active registration of the event whose "
        "roster email equals the submitted email (one email, one bib); an email on no active "
        "registration, or on more than one, gets no code. A bibNumber sent by an older "
        "client is ignored. On a match a code valid for 10 minutes is queued for the roster "
        "address only, and any earlier open code for the registration stops working. Codes "
        "are stored only as a keyed hash bound to the challenge. Limits: per source and per "
        "email (429, applied alike to matched and unmatched requests) and codes per "
        "registration per hour and failed-code locks (silent, so a limit never reveals a "
        "registration). The source is the connected peer, or the address forwarded by the "
        "web server with the shared proxy secret (IPv6 counted per /64); the secret without "
        "a usable address is refused with 503. 503 when no email sender is configured."
    )
    rule = (
        " P4-010: one email, one runner per event (checked by the API; a privacy-deleted "
        "registration does not hold its email)."
    )
    roster = "/organizer/events/{eventId}/registrations"
    notes = {
        (f"{roster}/imports", "post"): rule
        + " A row whose email appears earlier in the file fails with email.duplicate_in_file;"
        " one whose email another runner keeps after the file is applied fails with"
        " email.exists_in_event. Emails may move between runners named in the same file.",
        (f"{roster}/imports/{{importId}}/commit", "post"): rule
        + " An email given to another runner since the upload fails the batch"
        " (email.exists_in_event) with 409.",
        (roster, "post"): rule + " 409 also when another runner of the event has the email.",
        (f"{roster}/{{registrationId}}/email", "put"): rule
        + " 409 when another runner of the event has the email.",
    }
    for (path, method), note in notes.items():
        target = spec["paths"][path][method]
        target["description"] = target.get("description", "").rstrip() + note
    return spec


def main() -> None:
    base = latest_version()
    target = HERE / f"marathon_photo_openapi_v0_{base + 1}.yaml"
    target.write_text(
        yaml.safe_dump(build(base), sort_keys=False, width=100, allow_unicode=True),
        encoding="utf-8",
    )
    print(target.name)


if __name__ == "__main__":
    main()
