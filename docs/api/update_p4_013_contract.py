"""Generate the next OpenAPI version for P4-013 match review grouped by runner.

Reads the highest existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1):
- the runners with photo matches, in bib number order, with what waits for staff;
- MatchView gains shownWithoutReview, and currentEligibility now follows
  marathon.photo_purchasable (candidates shown without review count).
Schemas are taken from the live application. No database change.
"""

import re
import runpy
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI

from marathon_api.routers import matches

HERE = Path(__file__).resolve().parent
LIVE_SCHEMAS = ("MatchView", "MatchRunner", "MatchRunnerPage")
SCOPE = (
    "Verified Cognito subject, active app user, organization and owner/admin membership, "
    "event scoped under FORCE RLS. Live authorization locks last through tenant commit."
)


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


def _query(name: str, schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {
        "name": name,
        "in": "query",
        "required": False,
        "schema": schema,
        "description": description,
    }


def build() -> tuple[int, dict[str, Any]]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P4-013 adds match review grouped by runner: the runners with photo matches in bib "
        "number order, with what waits for staff, what the runner sees and what was rejected; "
        "each match says whether it is shown without staff review."
    )
    app = FastAPI()
    app.include_router(matches.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in LIVE_SCHEMAS:
        spec["components"]["schemas"][name] = live[name]
    paths = spec["paths"]
    listing = paths["/organizer/events/{eventId}/matches"]["get"]
    listing["description"] = (
        "currentEligibility: the runner can see and buy the photo now "
        "(marathon.photo_purchasable). shownWithoutReview: a current candidate with face "
        "evidence or a bib read on a person, shown to the runner without staff review; staff "
        "may still reject it. Other current candidates wait for staff."
    )
    paths["/organizer/events/{eventId}/match-runners"] = {
        "get": {
            "tags": ["Match review"],
            "summary": "Runners with photo matches",
            "operationId": "listMatchRunners",
            "security": [{"StaffJwt": []}],
            "description": (
                "One row per runner with at least one photo match. Numeric bibs first in "
                "number order (leading zeros ignored: 7, 0010, 12), then other bibs in text "
                "order. waiting: current candidates without evidence that skips review "
                "(face, or a bib read on a person). shown: current approved matches and "
                "candidates shown without review. rejected: rejected by staff. "
                "hiddenByRunner: rejected by the runner (no staff reviewer). Up to three "
                "photo ids, waiting ones first, for thumbnails. Read only and not audited."
            ),
            "parameters": [
                _ref("parameters", "EventId"),
                _query(
                    "waiting",
                    {"type": "boolean", "default": False},
                    "Only runners with matches waiting for staff.",
                ),
                _query(
                    "registrationId",
                    {"type": "string", "format": "uuid"},
                    "Only this runner (an empty page when they have no matches).",
                ),
                _query(
                    "limit",
                    {"type": "integer", "minimum": 1, "maximum": 50, "default": 12},
                    "Runners per page.",
                ),
                _query(
                    "offset",
                    {"type": "integer", "minimum": 0, "maximum": 100000, "default": 0},
                    "Runners to skip.",
                ),
            ],
            "responses": {
                "200": {
                    "description": "A page of runners.",
                    "content": {"application/json": {"schema": _ref("schemas", "MatchRunnerPage")}},
                },
                "401": _ref("responses", "Unauthorized"),
                "403": _ref("responses", "Forbidden"),
                "404": _ref("responses", "NotFound"),
                "422": _ref("responses", "Unprocessable"),
                "503": _ref("responses", "FeatureUnavailable"),
            },
            "x-runtime-status": "implemented",
            "x-required-roles": {"organization": ["owner", "admin"], "event": []},
            "x-scope-source": SCOPE,
        }
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
