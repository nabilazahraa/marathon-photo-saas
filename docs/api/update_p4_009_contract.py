"""Write the next additive OpenAPI version for P4-009 roster editing.

Adds the q search to the roster list (now in bib order), POST /organizer/events/{eventId}/
registrations (add one runner by hand) and the import preview counts. Run from any directory:
python docs/api/update_p4_009_contract.py
"""

import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
STANDARD = {
    "401": {"$ref": "#/components/responses/Unauthorized"},
    "403": {"$ref": "#/components/responses/Forbidden"},
    "404": {"$ref": "#/components/responses/NotFound"},
    "409": {"$ref": "#/components/responses/Conflict"},
    "422": {"$ref": "#/components/responses/Unprocessable"},
    "503": {"$ref": "#/components/responses/FeatureUnavailable"},
}
CREATE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["bibNumber", "email"],
    "description": "P4-009: one runner added by hand, checked by the roster import rules.",
    "properties": {
        "bibNumber": {
            "type": "string",
            "minLength": 1,
            "maxLength": 32,
            "description": "Trimmed; letters, digits and hyphens, starting with a letter or digit.",
        },
        "email": {"type": "string", "minLength": 3, "maxLength": 320},
        "displayName": {"type": "string", "nullable": True, "maxLength": 200},
        "raceCategory": {
            "type": "string",
            "nullable": True,
            "maxLength": 120,
            "description": "One of the event's active race codes when the event has races.",
        },
        "status": {"type": "string", "enum": ["active", "withdrawn"], "default": "active"},
    },
}
COUNT = {"type": "integer", "minimum": 0, "nullable": True}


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
        " P4-009 lets a roster import update runners already on the roster, adds one runner "
        "by hand, and lists the roster in bib order with a search."
    )
    schemas = spec["components"]["schemas"]
    schemas["RegistrationCreate"] = CREATE
    imports = schemas["RosterImport"]["properties"]
    imports["newCount"] = {**COUNT, "description": "While uploaded: rows that add a runner."}
    imports["updateCount"] = {
        **COUNT,
        "description": "While uploaded: rows that change a runner already on the roster.",
    }
    imports["emailChangeCount"] = {
        **COUNT,
        "description": (
            "While uploaded: updated runners whose email changes (signed out, codes voided, "
            "face data cleared, as for the email correction)."
        ),
    }
    imports["signInEndCount"] = {
        **COUNT,
        "description": "While uploaded: active runners the file makes withdrawn (signed out).",
    }
    imports["tooManyChanges"] = {
        "type": "boolean",
        "nullable": True,
        "description": (
            "While uploaded: more than 1,000 runners' email or status would change; the commit "
            "is refused (422)."
        ),
    }
    imports["impact"] = {
        "type": "string",
        "nullable": True,
        "pattern": "^[0-9a-f]{32}$",
        "description": "While uploaded: send as the commit's impact parameter.",
    }

    item = spec["paths"]["/organizer/events/{eventId}/registrations"]
    listing = item["get"]
    listing["parameters"].append(
        {
            "name": "q",
            "in": "query",
            "required": False,
            "schema": {"type": "string", "maxLength": 100, "nullable": True},
            "description": (
                "P4-009: case-insensitive part of a bib, name or email; blank means no search."
            ),
        }
    )
    listing["description"] = (
        listing.get("description", "").rstrip()
        + " P4-009: in bib order (numeric bibs by value, then the others as text); an unknown "
        "cursor is 404."
    ).strip()
    commit = spec["paths"]["/organizer/events/{eventId}/registrations/imports/{importId}/commit"]
    commit["post"].setdefault("parameters", []).append(
        {
            "name": "impact",
            "in": "query",
            "required": False,
            "schema": {"type": "string", "pattern": "^[0-9a-f]{32}$", "nullable": True},
            "description": (
                "P4-009: the preview's impact token. When the registrations the commit would "
                "change differ from those previewed, 409 and nothing changes."
            ),
        }
    )
    commit["post"]["description"] = (
        commit["post"].get("description", "").rstrip()
        + " P4-009: a row whose bib is already on the roster updates that registration (email "
        "and status from the file; a blank name or race keeps the current value). A "
        "privacy-deleted registration fails the batch (bib_number.deleted_in_event); a "
        "disputed one keeps its status. 409 also when the roster changed while the commit "
        "waited or since the preview (impact); 422 above 1,000 email or status changes; "
        "nothing is changed then."
    ).strip()
    item["post"] = {
        "x-runtime-status": "implemented",
        "tags": ["Organizer"],
        "summary": "Add one runner to an event's roster",
        "operationId": "createEventRegistration",
        "security": [{"StaffJwt": []}],
        "parameters": [{"$ref": "#/components/parameters/EventId"}],
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/RegistrationCreate"}}
            },
        },
        "responses": {
            "201": {
                "description": "The new registration.",
                "content": {
                    "application/json": {"schema": {"$ref": "#/components/schemas/Registration"}}
                },
            },
            **STANDARD,
        },
        "description": (
            "Implemented in P4-009. Owner/admin with roster rights for the event; photographers "
            "and billing members get 403. 409 when the bib is already on the roster (any "
            "status). Audited without bib or email."
        ),
    }
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
