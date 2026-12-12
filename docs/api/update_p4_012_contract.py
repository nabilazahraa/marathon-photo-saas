"""Generate the next OpenAPI version for P4-012 bib matches shown without staff review.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1). No schema or
path changes; descriptions only:
- the gallery: a bib read on a person shows without staff review, and foundByFace (wire name
  kept) marks every photo shown without staff approval, which the runner may hide;
- not-me: also for photos found by a bib read on a person;
- match review: bib candidates read on a person are already shown; staff may still reject.
"""

import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def add(operation: dict[str, Any], sentence: str) -> None:
    operation["description"] = (operation.get("description", "").rstrip() + " " + sentence).strip()


def build() -> tuple[int, dict[str, Any]]:
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P4-012 shows a runner's bib match without staff review when the number was read on "
        "a person in the photo; numbers on banners and other background text still wait for "
        "staff."
    )
    paths = spec["paths"]
    add(
        paths["/participant/photos"]["get"],
        "P4-012: a photo whose bib was read on a person in it is also listed at once, without "
        "staff review; a bib read off a person (a banner, sign or other background) waits for "
        "staff. foundByFace (name kept) marks every photo listed without staff approval, found "
        "by face or by such a bib read, which the runner may hide with not-me.",
    )
    not_me = paths["/participant/photos/{photoId}/not-me"]["post"]
    not_me["summary"] = "Hide a photo found without staff approval that is not the runner"
    add(
        not_me,
        "P4-012: also for a photo found by the runner's bib read on a person (any photo listed "
        "with foundByFace); a staff-approved photo still answers 404.",
    )
    for path, item in paths.items():
        if path.startswith("/organizer/events/{eventId}/matches/{matchId}/reject"):
            add(
                item["post"],
                "P4-012: bib candidates read on a person are already shown to the runner; "
                "rejecting one hides that photo for good, even after a new read.",
            )
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
