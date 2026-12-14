"""Generate the next OpenAPI version for event branding shown to runners.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- PublicEvent gains hasLogo, hasCover, logoVersion and coverVersion (migration 0035);
- an unauthenticated route streams a published event's logo or cover;
- organizers can remove a logo or cover; replaced and removed files are deleted.
"""

import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
BINARY = {"type": "string", "format": "binary"}
IMAGES = {kind: {"schema": BINARY} for kind in ("image/png", "image/jpeg", "image/webp")}
VERSION = {
    "type": "string",
    "nullable": True,
    "pattern": "^[0-9a-f]{16}$",
}


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def _ref(kind: str, name: str) -> dict[str, str]:
    return {"$ref": f"#/components/{kind}/{name}"}


def build() -> tuple[int, dict[str, Any]]:
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " Event branding for runners (migration 0035): public events say whether a logo or "
        "cover exists with a short cache-busting version, an unauthenticated route streams a "
        "published event's images, and organizers can remove an image."
    )
    props = spec["components"]["schemas"]["PublicEvent"]["properties"]
    props["hasLogo"] = {"type": "boolean"}
    props["hasCover"] = {"type": "boolean"}
    props["logoVersion"] = {
        **VERSION,
        "description": (
            "Changes with each logo upload; null without a logo. A digest, never the object "
            "key. Pass it as v to the branding image route."
        ),
    }
    props["coverVersion"] = {**VERSION, "description": "As logoVersion, for the cover."}

    paths = spec["paths"]
    paths["/events/{eventId}/branding/{kind}"] = {
        "get": {
            "x-runtime-status": "implemented",
            "tags": ["Public"],
            "summary": "Read a published event's logo or cover",
            "operationId": "getPublicEventBranding",
            "description": (
                "No authentication; served through the public LOGIN principal (503 when not "
                "configured). Published events of active organizations only. A draft, "
                "archived or unknown event, an unknown kind and a missing image all answer "
                "the same 404 (a malformed event id or an over-long v is 422). With v equal "
                "to the current version a browser may cache the response for a year "
                "(immutable) and a shared cache for a day; otherwise for five minutes. The "
                "object key is never returned."
            ),
            "parameters": [
                _ref("parameters", "EventId"),
                {
                    "name": "kind",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                    "description": "logo or cover; anything else is a 404.",
                },
                {
                    "name": "v",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string", "maxLength": 32},
                    "description": "logoVersion or coverVersion from the public event.",
                },
            ],
            "responses": {
                "200": {
                    "description": "The image, with nosniff and a public Cache-Control.",
                    "content": IMAGES,
                },
                "404": _ref("responses", "NotFound"),
                "422": _ref("responses", "Unprocessable"),
                "503": _ref("responses", "FeatureUnavailable"),
            },
        }
    }
    organizer = paths["/organizer/events/{eventId}/branding/{kind}"]
    put = organizer["put"]
    organizer["delete"] = {
        "x-runtime-status": "implemented",
        "tags": put["tags"],
        "summary": "Remove an event logo or cover image",
        "operationId": "deleteEventBranding",
        "security": put["security"],
        "description": (
            "The event no longer shows the image; removing one that is not set changes "
            "nothing. Audited as event.branding_removed. After the change commits the stored "
            "file is deleted (best effort: a failed delete leaves an unreferenced file and "
            "never fails the request). Replacing an image deletes the old file the same way."
        ),
        "parameters": put["parameters"],
        "responses": {
            "200": {
                "description": "Event with hasLogo/hasCover updated.",
                "content": put["responses"]["200"]["content"],
            },
            **{code: put["responses"][code] for code in ("401", "403", "404", "422", "503")},
        },
        "x-required-roles": put["x-required-roles"],
        "x-scope-source": put["x-scope-source"],
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
