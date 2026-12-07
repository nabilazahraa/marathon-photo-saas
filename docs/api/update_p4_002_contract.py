"""Apply P4-002 (participant bib gallery) to the newest versioned contract.

Reads the highest marathon_photo_openapi_v0_<N>.yaml and writes v0_<N+1>, so the version
is the next free one at the last rebase before merge (shared contract). Pass --base N to
rebuild from a specific version instead.

Changes: GET /participant/photos is implemented, with its page and item schemas taken
from the live Pydantic models (adds totalCount and galleryStatus, and a limit parameter);
a participant session works only while its event is published and its organization
active; the public event description states that a listed event's gallery is live.
"""

import argparse
import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import participant_gallery

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
SESSION_RULE = (
    "Verified S1 session -> active server-bound event and registration, valid only while the "
    "event is published and its organization active; never request identity fields."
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
        " P4-002 implements the participant bib gallery: watermarked links to the session "
        "registration's approved, published photos; a participant session is refused while its "
        "event is not published or its organization not active (the gallery is live while the "
        "event is published), and sign-out revokes it whatever the event status."
    )
    app = FastAPI()
    app.include_router(participant_gallery.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    schemas = spec["components"]["schemas"]
    schemas["PhotoPreview"] = live["PhotoPreview"]
    schemas["PhotoPage"] = live["PhotoPage"]

    paths = spec["paths"]
    photos = paths["/participant/photos"]["get"]
    photos["x-runtime-status"] = "implemented"
    photos["parameters"] = [
        {"$ref": "#/components/parameters/Cursor"},
        {
            "name": "limit",
            "in": "query",
            "required": False,
            "schema": {"type": "integer", "minimum": 1, "maximum": 48, "default": 24},
        },
    ]
    photos["description"] = (
        "The session's registration and event only; any bib, registration or event in the "
        "request is ignored. Lists each published photo once when it has an approved current "
        "match (bib, face or manual) to that registration and a completed preview job, newest "
        "upload first, keyset-paginated. Each item carries signed https links, valid for 120 "
        "seconds, to the thumbnail and watermarked_preview variants only; never an original, "
        "object key or download right. totalCount counts the same photos; galleryStatus is "
        "live while the session works. A malformed cursor or limit is 422; no preview storage "
        "is 503. A session whose event is no longer published, or whose organization is not "
        "active, is 401."
    )
    photos["responses"].pop("404", None)
    photos["responses"].pop("403", None)
    photos["responses"]["422"] = {"$ref": "#/components/responses/Unprocessable"}
    for path in ("/participant/photos", "/participant/me"):
        for operation in paths[path].values():
            if isinstance(operation, dict) and "x-scope-source" in operation:
                operation["x-scope-source"] = SESSION_RULE

    responses = spec["components"]["responses"]
    for name in ("Unauthorized", "FeatureUnavailable", "Unprocessable"):
        if name not in responses:
            raise SystemExit(f"base contract lacks components.responses.{name}")
    if "Cursor" not in spec["components"]["parameters"]:
        raise SystemExit("base contract lacks components.parameters.Cursor")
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
