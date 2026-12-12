"""Generate the next OpenAPI version for P4-010 face match corrections.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- PhotoPreview gains foundByFace;
- POST /participant/photos/{photoId}/not-me ("This isn't me");
- the match review and gallery descriptions say what P4-010 changed.
"""

import copy
import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
REF = "#/components/responses/"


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
        " P4-010 lets a runner hide a photo their face found that is not them, and keeps the "
        "photos found by a face staff cleared on the runner's request."
    )
    preview = spec["components"]["schemas"]["PhotoPreview"]["properties"]
    preview["foundByFace"] = {
        "type": "boolean",
        "title": "Foundbyface",
        "default": False,
        "description": (
            "P4-010: shown because the runner's face found it (no staff approval), so the "
            "runner may hide it with POST .../not-me."
        ),
    }
    paths = spec["paths"]
    add(
        paths["/participant/photos"]["get"],
        "P4-010: foundByFace marks photos shown because of face evidence. A photo the runner "
        "hid with not-me, like one staff rejected, is not listed. Photos found by a face staff "
        "cleared on the runner's request stay listed while the runner's face consents stand.",
    )
    download = paths["/participant/photos/{photoId}/download"]["post"]
    paths["/participant/photos/{photoId}/not-me"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["ParticipantGallery"],
            "summary": "Hide a photo the runner's face found that is not them",
            "operationId": "rejectFaceMatchAsParticipant",
            "security": [{"ParticipantSession": []}],
            "description": (
                'P4-010 "This isn\'t me". Rechecks the live session and the site Origin. The '
                "photo must be in the runner's gallery because of face evidence (a current "
                "candidate match with active face evidence, not a staff approval). Records a "
                "rejection of that one match without a staff reviewer (review history and audit "
                "entry match.rejected_by_participant, no participant values), so the photo "
                "leaves the gallery and checkout and a later selfie search keeps it hidden. "
                "Staff can undo it in match review. 409 already_owned when the photo was bought "
                "on its own; 409 in_open_order when it is in a payment already started; 404 "
                "when it is not a photo the runner's face found (including after it is hidden)."
            ),
            "parameters": [{"$ref": "#/components/parameters/PhotoId"}],
            "responses": {
                "204": {"description": "Hidden."},
                "401": {"$ref": REF + "Unauthorized"},
                "403": {"$ref": REF + "Forbidden"},
                "404": {"$ref": REF + "NotFound"},
                "409": {"$ref": REF + "Conflict"},
                "422": {"$ref": REF + "Unprocessable"},
            },
            "x-scope-source": copy.deepcopy(download["x-scope-source"]),
        }
    }
    for path, item in paths.items():
        if path.startswith("/organizer/events/{eventId}/matches/{matchId}/reject"):
            add(
                item["post"],
                "P4-010: also used for face matches (strong face matches are shown without "
                "staff review; rejecting one hides that photo for good, even after a new "
                "selfie). A rejection with no reviewer was made by the runner (not-me).",
            )
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
