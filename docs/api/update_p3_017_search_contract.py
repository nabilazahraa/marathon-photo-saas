"""Generate v0.16 from preserved v0.15: add the match review registrationId filter (photoId already documented)."""

from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent

FILTERS = [
    {
        "name": "photoId",
        "in": "query",
        "description": "Only matches for this photo.",
        "schema": {"type": "string", "format": "uuid"},
    },
    {
        "name": "registrationId",
        "in": "query",
        "description": (
            "Only matches for this registration. The dashboard's bib search first resolves an "
            "exact bib (leading zeros kept) to its registration through the roster bibNumber "
            "filter."
        ),
        "schema": {"type": "string", "format": "uuid"},
    },
]


def build() -> dict:
    spec = yaml.safe_load((HERE / "marathon_photo_openapi_v0_15.yaml").read_text(encoding="utf-8"))
    spec["info"]["version"] = "0.16.0"
    spec["info"]["description"] += (
        " P3-017 documents the match review photoId filter and adds a registrationId filter "
        "for bib search."
    )
    operation = spec["paths"]["/organizer/events/{eventId}/matches"]["get"]
    names = {p.get("name") for p in operation["parameters"]}
    operation["parameters"] += [f for f in FILTERS if f["name"] not in names]
    return spec


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_16.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
