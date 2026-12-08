"""Generate the next OpenAPI version for the P4-002 follow-up: public events show prepaid.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1), so the
version is the next free one at the last rebase before merge (shared contract). Pass
--base N to rebuild from a specific version. Change: PublicEvent.galleryMode becomes free,
prepaid or paid (derived, migration 0029 and P5-006's helper), matching OrganizerEvent.
"""

import argparse
import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
NAME = re.compile(r"^marathon_photo_openapi_v0_(\d+)\.yaml$")
DERIVED = {
    "type": "string",
    "enum": ["free", "prepaid", "paid"],
    "description": (
        "Derived (P5-006, migration 0029): free when the event is free, prepaid when the "
        "organizer prepaid the gallery, otherwise paid. The same value organizer event views show."
    ),
}


def latest_version() -> int:
    return max(int(m.group(1)) for p in HERE.iterdir() if (m := NAME.match(p.name)))


def build(base: int) -> dict[str, Any]:
    spec: dict[str, Any] = yaml.safe_load(
        (HERE / f"marathon_photo_openapi_v0_{base}.yaml").read_text(encoding="utf-8")
    )
    spec["info"]["version"] = f"0.{base + 1}.0"
    spec["info"]["description"] += (
        " The P4-002 follow-up shows the derived gallery mode (free, prepaid or paid) in "
        "public event views too."
    )
    properties = spec["components"]["schemas"]["PublicEvent"]["properties"]
    if properties["galleryMode"].get("enum") != ["paid", "free"]:
        raise SystemExit("PublicEvent.galleryMode changed; update this script")
    properties["galleryMode"] = DERIVED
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
