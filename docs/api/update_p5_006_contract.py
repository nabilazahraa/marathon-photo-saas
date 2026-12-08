"""Generate the next OpenAPI version for P5-006: event views use the derived gallery mode.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1). Changes:
- updateOrganizerEvent: the request body loses galleryMode (removed request field; the
  P5-001 gallery-mode endpoint is the only writer of free, prepaid or paid);
- OrganizerEvent.galleryMode: free, prepaid or paid (derived), so a prepaid event is never
  shown as paid. PublicEvent is unchanged until Track A's public view uses the helper.
"""

import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
DERIVED = {
    "type": "string",
    "enum": ["free", "prepaid", "paid"],
    "description": (
        "Derived (P5-006): free when the event is free, prepaid when the organizer prepaid "
        "the gallery, otherwise paid. Changed only through PUT "
        "/organizer/events/{eventId}/gallery-mode."
    ),
}


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def build() -> tuple[int, dict[str, Any]]:
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P5-006 removes galleryMode from the event PATCH (the gallery-mode endpoint is its "
        "only writer) and shows the derived mode (free, prepaid or paid) in organizer event "
        "views."
    )
    spec["components"]["schemas"]["OrganizerEvent"]["properties"]["galleryMode"] = DERIVED
    patch = spec["paths"]["/organizer/events/{eventId}"]["patch"]
    body = patch["requestBody"]["content"]["application/json"]["schema"]
    del body["properties"]["galleryMode"]
    patch["description"] = (
        patch.get("description", "").rstrip()
        + " galleryMode is not accepted (P5-006; use PUT /organizer/events/{eventId}/gallery-mode)."
    ).strip()
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
