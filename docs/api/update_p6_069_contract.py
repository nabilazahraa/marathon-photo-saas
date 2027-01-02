"""P6-069 additive contract: telling runners that their photos are ready, from the runtime models."""

import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import photo_emails

HERE = Path(__file__).resolve().parent
ERRORS = {
    "401": "Unauthorized",
    "403": "Forbidden",
    "404": "NotFound",
    "422": "Unprocessable",
    "503": "FeatureUnavailable",
}


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load(
        (HERE / "marathon_photo_openapi_v0_43.yaml").read_text(encoding="utf-8")
    )
    document["info"]["version"] = "0.44.0"
    document["info"]["description"] += (
        " P6-069 adds one email to each runner of an event whose photos are ready, sent by an "
        "organizer's owner or admin in batches, the link that stops these emails, and the "
        "platform's daily limit, which starts at 0 (off)."
    )
    app = FastAPI()
    app.include_router(photo_emails.router)
    live = helper["oas30"](app.openapi())
    document["components"]["schemas"].update(
        {
            name: schema
            for name, schema in live["components"]["schemas"].items()
            if "PhotoEmail" in name
        }
    )
    staff = {
        "security": [{"StaffJwt": []}],
        "tags": ["Organizer"],
        "x-required-roles": ["organization_owner", "organization_admin"],
        "x-scope-source": "Verified Cognito subject, live membership and the event's organization.",
    }
    platform = {
        "security": [{"StaffJwt": []}],
        "tags": ["Platform Admin"],
        "x-required-roles": ["platform_admin"],
        "x-scope-source": "Verified Cognito subject and live active platform-admin database grant.",
    }
    event = "/organizer/events/{eventId}/photo-emails"
    described = {
        (event, "get"): (
            staff,
            "How many runners can be told, and how earlier emails went. Numbers only. `state` says "
            "whether emails can go out now. `counts` is null unless they can, today or tomorrow: "
            "`waiting` runners have a photo they can see and were not told yet, and `leftToday` "
            "of them and of those to try again can be told today. 503 while too many events are "
            "being counted.",
        ),
        (f"{event}/batches", "post"): (
            staff,
            "Emails the next runners (at most 40, for at most about ten seconds) and says whether "
            "anybody is left. Ask again until `finished` or `stopped`. A runner is told once per "
            "event and address. It finishes once `upTo` runners of the event were told in all: "
            "`sent` and `sending` of the status, and the number the organizer said yes to. With "
            "`retryBefore`, the "
            "`asOf` of the counts, those whose email had failed by then, or may not have gone out, "
            "are tried once more; after three tries an address is left alone. 429 while two other "
            "batches run: nothing was sent.",
        ),
        ("/photo-emails/stop", "post"): (
            {"security": [], "tags": ["Photo emails"]},
            "No sign-in: the signed token from an email names a hashed address and can only stop "
            "these emails to it, for every organizer. Requires the configured web Origin. 404 for "
            "a link that is not ours. Doing it twice is fine.",
        ),
        ("/admin/photo-emails", "get"): (
            platform,
            "The most of these emails a day, for all organizers together, and how many went out "
            "today (Pakistan time). 0 means they are switched off.",
        ),
        ("/admin/photo-emails", "put"): (
            platform,
            "Sets the daily limit; 0 switches these emails off at once, also for a run that is "
            "going on. Audited.",
        ),
    }
    for path, methods in live["paths"].items():
        target = re.sub(
            r"\{([a-z_]+)\}",
            lambda m: "{" + helper["camel"](m.group(1)) + "}",
            path.removeprefix("/v1"),
        )
        for method, operation in methods.items():
            extra, description = described.pop((target, method))
            operation.update(extra)
            operation["x-runtime-status"] = "implemented"
            operation["description"] = description
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "path":
                    parameter["name"] = helper["camel"](parameter["name"])
            for code, response in ERRORS.items():
                if code == "401" and not operation["security"]:
                    continue
                operation["responses"][code] = {"$ref": "#/components/responses/" + response}
            if target.endswith("/batches"):
                operation["responses"]["429"] = {"$ref": "#/components/responses/RateLimited"}
        document["paths"][target] = methods
    assert not described
    if not any(tag["name"] == "Photo emails" for tag in document.get("tags", [])):
        document.setdefault("tags", []).append({"name": "Photo emails"})
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_44.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
