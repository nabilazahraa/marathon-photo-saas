"""Generate the next OpenAPI version with the live P4-003 face consent and search routes.

Per the P4-P6 shared contract, run at the last rebase before merge: it reads the highest
existing marathon_photo_openapi_v0_N.yaml and writes v0_(N+1), so two PRs never claim the
same version. The separate selfie upload path is removed: the selfie travels in the
enrollment request, is normalised in memory and never stored.
"""

import copy
import re
import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import face

HERE = Path(__file__).resolve().parent
SCOPE = (
    "Verified participant session cookie -> live server session bound to organization, "
    "event and registration (created only from the emailed code sent to the roster email); "
    "no request field names a registration, event, face or similarity."
)
REASONS = (
    "Refusals carry a fixed reason code: face_search_unavailable (503), consent_required, "
    "policy_version_mismatch, already_enrolled, enrollment_required, search_rejected (409), "
    "selfie_face_required (422), rate_limited (429) or provider_unavailable (503). No face "
    "id, similarity value or provider detail is returned or logged."
)
SCHEMAS = (
    "FaceConsentRequest",
    "FaceConsentState",
    "FaceConsentsView",
    "FaceEnrollmentView",
    "FaceSearchView",
)


def latest() -> tuple[int, Path]:
    found = {
        int(m.group(1)): path
        for path in HERE.glob("marathon_photo_openapi_v0_*.yaml")
        if (m := re.fullmatch(r"marathon_photo_openapi_v0_(\d+)\.yaml", path.name))
    }
    number = max(found)
    return number, found[number]


def _ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def _json(name: str, description: str) -> dict:
    return {"description": description, "content": {"application/json": {"schema": _ref(name)}}}


def _errors(*codes: str) -> dict:
    names = {
        "401": "Unauthorized",
        "403": "Forbidden",
        "404": "NotFound",
        "409": "Conflict",
        "413": "PayloadTooLarge",
        "422": "Unprocessable",
        "429": "RateLimited",
        "503": "FeatureUnavailable",
    }
    return {code: {"$ref": f"#/components/responses/{names[code]}"} for code in codes}


def _op(old: dict | None, **fields: object) -> dict:
    op = {
        key: value
        for key, value in (old or {}).items()
        if key not in {"x-gated", "x-runtime-status", "responses", "description", "summary"}
    }
    op.update(
        {
            "x-runtime-status": "implemented",
            "security": [{"ParticipantSession": []}],
            "x-scope-source": SCOPE,
        }
    )
    op.update(fields)
    return op


def build() -> tuple[int, dict]:
    helpers = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    number, source = latest()
    spec = yaml.safe_load(source.read_text(encoding="utf-8"))
    spec["info"]["version"] = f"0.{number + 1}.0"
    spec["info"]["description"] += (
        " P4-003 implements face consents, one enrolled selfie face per registration and "
        "face search (owner decisions, 7 Dec 2026): strong matches are shown at once with "
        "no staff review, weak matches are never stored, every search is recorded, and "
        "withdrawal deletes the enrolled face from the provider on its confirmation."
    )
    app = FastAPI()
    app.include_router(face.router)
    live = helpers["oas30"](app.openapi()["components"]["schemas"])
    for name in SCHEMAS:
        spec["components"]["schemas"][name] = live[name]

    paths = spec["paths"]
    old_consent = paths["/participant/consents"]["post"]
    tags = copy.deepcopy(old_consent.get("tags", ["Participant"]))
    paths["/participant/consents"] = {
        "get": _op(
            None,
            tags=tags,
            operationId="listParticipantFaceConsents",
            summary="Latest face consent per kind and whether face search is open",
            responses={
                "200": _json("FaceConsentsView", "Latest grant or withdrawal per kind."),
                **_errors("401", "503"),
            },
        ),
        "post": _op(
            old_consent,
            summary="Grant or withdraw face enrollment or face search consent",
            requestBody={
                "required": True,
                "content": {"application/json": {"schema": _ref("FaceConsentRequest")}},
            },
            responses={
                "201": _json("FaceConsentsView", "Recorded in the consent ledger."),
                **_errors("401", "403", "409", "422", "503"),
            },
            description=(
                "Requires the web Origin header. Enrollment and search consent are separate "
                "ledger entries. A grant must name the current policy version; a withdrawal "
                "is always accepted and, in the same transaction, revokes the enrollment, "
                "rejects open searches and face matches. The enrolled face is then deleted "
                "from the provider by the worker and recorded only on its confirmation. " + REASONS
            ),
        ),
    }
    old_enroll = paths["/participant/face-enrollments"]["post"]
    paths["/participant/face-enrollments"] = {
        "get": _op(
            None,
            tags=tags,
            operationId="getFaceEnrollment",
            summary="The participant's own enrollment status",
            responses={
                "200": _json("FaceEnrollmentView", "none when nothing is enrolled."),
                **_errors("401", "503"),
            },
        ),
        "post": _op(
            old_enroll,
            summary="Enrol one selfie face for this registration",
            requestBody={
                "required": True,
                "content": {
                    "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                    "image/png": {"schema": {"type": "string", "format": "binary"}},
                },
            },
            responses={
                "201": _json("FaceEnrollmentView", "Enrolled."),
                **_errors("401", "403", "409", "413", "422", "429", "503"),
            },
            description=(
                "Requires the web Origin header, current face-enrollment consent and an event "
                "with face search open (organizer attestation, not past gallery close or 90 "
                "days). The selfie (JPEG or PNG, at most 4 MiB) is normalised in memory and "
                "never stored. Exactly one face must be found. One enrolled face per "
                "registration: replacing it needs staff action. " + REASONS
            ),
        ),
    }
    del paths["/participant/face-search/uploads"]
    old_query = paths["/participant/face-search/queries"]["post"]
    paths["/participant/face-search/queries"] = {
        "post": _op(
            old_query,
            summary="Search this event's photos with the enrolled face",
            responses={
                "201": _json("FaceSearchView", "Completed search and its published photos."),
                **_errors("401", "403", "409", "429", "503"),
            },
            description=(
                "Requires the web Origin header, current face-search consent and an active "
                "enrollment. The search is recorded with the configured similarity threshold "
                "before the provider call, runs only against the session event's collection, "
                "and stores matches at or above the threshold as face evidence (no staff "
                "review); the database refuses evidence below it. Returns published photos "
                "the participant may view. Rate limited per registration. " + REASONS
            ),
        )
    }
    old_get = paths.pop("/participant/face-search/requests/{uploadId}")["get"]
    paths["/participant/face-search/requests/{searchId}"] = {
        "get": _op(
            old_get,
            summary="Status of one of the participant's own searches",
            parameters=[
                {
                    "name": "searchId",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string", "format": "uuid"},
                }
            ],
            responses={
                "200": _json("FaceSearchView", "Own search; others are 404."),
                **_errors("401", "404", "503"),
            },
        )
    }
    # Step 3: the gallery lists strong face matches at once, with checkout's rule.
    gallery = paths["/participant/photos"]["get"]
    before = "when it has an approved current match (bib, face or manual) to that registration"
    if before not in gallery["description"]:
        raise SystemExit("participant gallery description changed; update P4-003 step 3 text")
    gallery["description"] = gallery["description"].replace(
        before,
        "when checkout accepts its current match to that registration: approved by staff "
        "(bib, face or manual), or a strong face match, shown at once without staff review; "
        "a rejected match hides it",
    )
    return number + 1, spec


if __name__ == "__main__":
    version, document = build()
    (HERE / f"marathon_photo_openapi_v0_{version}.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
