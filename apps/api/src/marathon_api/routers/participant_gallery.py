"""P4-002 participant gallery: the signed-in runner's own photos.

Scope comes only from the server session (event and registration); no bib, registration
or event supplied by the browser is read. A photo appears when it is published and has
a current match to the session's registration that checkout accepts: approved by staff
(bib, face or manual), or a strong face match (P4-003 step 3) or a bib read on a person in
the photo (P4-012), both shown at once without staff review. A staff rejection hides the
photo. Only watermarked derivatives are returned, as short-lived signed links; originals and
object keys never leave the server.

P4-011: the runner can hide a photo their face found but that is not them ("This isn't me").
It records a rejection of that one match, as staff would in match review, so the photo leaves
the gallery and checkout and a later selfie does not bring it back; staff can undo it in match
review. Only a photo shown without staff approval (a candidate match found by face, or since
P4-012 by a bib read on a person; not a staff-approved one), not bought on its own and not in
a payment already started.

Registered in main.py by the P4-P6 shared contract; this task edits only this module.
"""

import base64
import binascii
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import text

from marathon_api.audit import record_audit
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep
from marathon_api.entitlements_routes import LIVE_ENTITLEMENT
from marathon_api.errors import denied, unavailable
from marathon_api.orders_routes import (
    Refused,
    lock_registration,
    open_items,
    participant_scope,
    refusal,
    refused,
)
from marathon_api.participant import live_session
from marathon_api.routers.participant import participant_token
from marathon_api.schemas_participant_gallery import PhotoPage, PhotoPreview
from marathon_api.storage import S3Storage, StorageError, create_storage
from marathon_api.worker.preview_storage import PREVIEW_URL_SECONDS, PreviewSigner
from marathon_api.worker.previews import WATERMARK_VERSION, valid_variant

router = APIRouter(prefix="/v1/participant", tags=["ParticipantGallery"])

PAGE_SIZE = 24
MAX_PAGE_SIZE = 48
MAX_CURSOR_LENGTH = 200

# Published photos the registration may buy (the rule of marathon.photo_purchasable,
# migrations 0021 and 0034): a staff-approved current match, or a candidate match backed by
# active evidence at its current revision that needs no staff review - face evidence (owner
# decision 7 Dec 2026, P4-003) or bib evidence from a number read on a person (owner decision
# 12 Dec 2026, P4-012) - and no rejected current match. Bib candidates read off a person (a
# banner, sign or other background) still wait for staff. Each photo is one row however
# many sources matched it. Also a completed preview job and both derivatives at the current
# watermark version, so totalCount counts exactly the photos that can be shown. Restrictive
# RLS hides deleted photos from the API role. Inlined rather than calling photo_purchasable
# per row; test_face_gallery_p4_003 and test_bib_auto_show_p4_012 check the two agree.
# The two parts of the rule are named because the "photos ready" email (P6-069) asks them for
# every runner of an event at once: what makes a match `c` show its photo, and what makes a
# photo `p` ready to be shown.
MATCH_SHOWN = """(c.decision='approved' OR (c.decision='candidate' AND EXISTS (
            SELECT 1 FROM marathon.photo_match_evidence e
            WHERE (e.organization_id,e.event_id,e.match_id)=(c.organization_id,c.event_id,c.id)
              AND e.is_active AND e.evaluated_revision=c.evaluated_revision
              AND (e.source_kind='face' OR (e.source_kind='bib' AND EXISTS (
                SELECT 1 FROM marathon.detected_bib_placements b
                WHERE (b.organization_id,b.event_id,b.photo_id,b.detected_bib_id)
                  =(e.organization_id,e.event_id,e.photo_id,e.detected_bib_id)
                  AND b.on_person))))))"""
PHOTO_READY = """EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
        WHERE (j.organization_id,j.event_id,j.photo_id)=(p.organization_id,p.event_id,p.id)
          AND j.job_kind='preview' AND j.status='completed')
      AND (SELECT count(*) FROM marathon.photo_variants v
        WHERE (v.organization_id,v.event_id,v.photo_id)=(p.organization_id,p.event_id,p.id)
          AND v.watermark_version=:watermark) = 2"""
ELIGIBLE = f"""FROM marathon.photos p
    WHERE p.organization_id=:org AND p.event_id=:event AND p.publication_status='published'
      AND EXISTS (SELECT 1 FROM marathon.current_photo_registration_matches c
        WHERE (c.organization_id,c.event_id,c.photo_id)=(p.organization_id,p.event_id,p.id)
          AND c.registration_id=:registration
          AND {MATCH_SHOWN})
      AND NOT EXISTS (SELECT 1 FROM marathon.current_photo_registration_matches r
        WHERE (r.organization_id,r.event_id,r.photo_id)=(p.organization_id,p.event_id,p.id)
          AND r.registration_id=:registration AND r.decision='rejected')
      AND {PHOTO_READY}"""

_VARIANT_COLUMNS = ("private_object_key", "width_px", "height_px", "watermark_version")


def _variant_columns(kind: str, prefix: str) -> str:
    # kind, prefix and columns are constants of this module, never request input.
    return ",".join(
        f"(SELECT v.{column} FROM marathon.photo_variants v WHERE "
        "(v.organization_id,v.event_id,v.photo_id)=(p.organization_id,p.event_id,p.id) "
        f"AND v.variant_kind='{kind}') AS {prefix}_{column}"
        for column in _VARIANT_COLUMNS
    )


# Shown without a staff approval (face evidence, or since P4-012 a bib read on a person): the
# one current match of the photo and registration (0012: one row per pair) is still a
# candidate. Eligibility already requires such evidence for a candidate. The wire name
# foundByFace predates P4-012 and is kept; it marks every photo the runner may hide.
_FOUND_BY_FACE = """EXISTS (SELECT 1 FROM marathon.current_photo_registration_matches f
        WHERE (f.organization_id,f.event_id,f.photo_id)=(p.organization_id,p.event_id,p.id)
          AND f.registration_id=:registration AND f.decision='candidate') AS found_by_face"""

_SELECT = (
    "SELECT p.id,p.captured_at,p.created_at,"
    + _FOUND_BY_FACE
    + ","
    + _variant_columns("thumbnail", "thumb")
    + ","
    + _variant_columns("watermarked_preview", "preview")
    + " "
    + ELIGIBLE
)
_ORDER = " ORDER BY p.created_at DESC, p.id DESC LIMIT :limit"
_AFTER = " AND (p.created_at, p.id) < (:after_created, :after_id)"


def _encode_cursor(created_at: datetime, photo_id: UUID) -> str:
    raw = json.dumps([created_at.isoformat(), str(photo_id)], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).rstrip(b"=").decode()


def _decode_cursor(value: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        created, photo = json.loads(raw)
        moment = datetime.fromisoformat(created)
        if moment.tzinfo is None:
            raise ValueError
        return moment, UUID(photo)
    except (ValueError, TypeError, binascii.Error):
        raise denied(422) from None


def _signer(context: ContextDep, org: UUID, event: UUID) -> PreviewSigner:
    # Local storage has no delivery route, as for staff previews.
    try:
        storage = create_storage(context.config, org, event, purpose="preview")
    except StorageError:
        raise unavailable() from None
    if not isinstance(storage, S3Storage):
        raise unavailable()
    return PreviewSigner(storage)


def _valid(row: Any, prefix: str, kind: str, org: UUID, event: UUID) -> bool:
    key = row[f"{prefix}_private_object_key"]
    return key is not None and valid_variant(
        key,
        org,
        event,
        kind,
        row[f"{prefix}_width_px"],
        row[f"{prefix}_height_px"],
        row[f"{prefix}_watermark_version"],
    )


@router.get("/photos", response_model=PhotoPage)
def list_my_photos(
    request: Request,
    context: ContextDep,
    cursor: Annotated[str | None, Query(max_length=MAX_CURSOR_LENGTH)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = PAGE_SIZE,
) -> PhotoPage:
    locator = context.credentials.verify(participant_token(request))
    after = _decode_cursor(cursor) if cursor is not None else None
    org = locator.organization_id
    with context.db.tenant(org) as session:
        scope = live_session(session, locator)
        event = scope.event_id
        params: dict[str, Any] = {
            "org": org,
            "event": event,
            "registration": scope.registration_id,
            "watermark": WATERMARK_VERSION,
            "limit": limit + 1,
        }
        query = _SELECT
        if after is not None:
            query += _AFTER
            params.update(after_created=after[0], after_id=after[1])
        rows = session.execute(text(query + _ORDER), params).mappings().all()
        total = session.scalar(text("SELECT count(*) " + ELIGIBLE), params) or 0
    page, more = rows[:limit], len(rows) > limit
    items: list[PhotoPreview] = []
    if page:
        signer = _signer(context, org, event)
        for row in page:
            if not (
                _valid(row, "thumb", "thumbnail", org, event)
                and _valid(row, "preview", "watermarked_preview", org, event)
            ):
                continue
            # The app clock signs the link, so the stated expiry uses it too.
            expires = datetime.now(UTC) + timedelta(seconds=PREVIEW_URL_SECONDS)
            try:
                preview = signer.sign(row["preview_private_object_key"], org, event)
                thumbnail = signer.sign(row["thumb_private_object_key"], org, event)
            except StorageError:
                raise unavailable() from None
            items.append(
                PhotoPreview(
                    photoId=row["id"],
                    previewUrl=preview,
                    previewExpiresAt=expires,
                    capturedAt=row["captured_at"],
                    thumbnailUrl=thumbnail,
                    thumbnailExpiresAt=expires,
                    foundByFace=bool(row["found_by_face"]),
                )
            )
    next_cursor = None
    if more:
        last = page[-1]
        next_cursor = _encode_cursor(last["created_at"], last["id"])
    return PhotoPage(items=items, nextCursor=next_cursor, totalCount=total)


# Same advisory key as 0012's lock_bib_event and match review (routers/matches.py): a
# rejection serializes with recognition writes and staff review of the event's matches.
_BIB_EVENT_LOCK = text("""SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
    'bib-event:'||CAST(:o AS text)||':'||CAST(:e AS text),0))""")
# The registration's current match of the photo, shown without staff approval: a candidate
# (so shown because of face evidence or a bib read on a person, P4-012) on a photo the runner
# may still buy, which photo_purchasable checks. Locked for
# the update. A staff-created (manual) row is staff's: it must keep its reviewer (v0.2 CHECK).
_UNREVIEWED_MATCH = text("""SELECT m.id FROM marathon.photo_registration_matches m
    JOIN marathon.bib_rematch_state s USING (organization_id, event_id)
    WHERE m.organization_id=:o AND m.event_id=:e AND m.registration_id=:r AND m.photo_id=:p
      AND m.is_active AND m.evaluated_revision=s.revision AND m.decision='candidate'
      AND m.source_kind<>'manual'
      AND marathon.photo_purchasable(:o, :e, :r, :p)
    FOR UPDATE OF m""")
# Fixed text in the match's review history; staff see it in match review. Match review
# (routers/matches.py, P4-013) recognises the runner's own hides by this exact text, so a
# reword leaves older hides reading "Removed automatically" there.
NOT_ME_REASON = "The runner said this photo is not them"


@router.post(
    "/photos/{photo_id}/not-me",
    status_code=204,
    responses={
        404: {"description": "Not a photo shown to the runner without staff approval"},
        409: {"description": "Refused (already_owned, in_open_order); the body has the reason"},
    },
)
def not_me(photo_id: UUID, request: Request, context: ContextDep) -> Response:
    """Hide a photo found by the runner's face or bib, without staff approval, that is not them.

    Records a rejection of that one match, without a staff reviewer: the photo leaves the
    gallery and checkout, and a later selfie or bib read keeps it hidden. Staff can undo it in match
    review. Repeating it after the photo is hidden answers 404.
    """
    try:
        _not_me(photo_id, request, context)
    except Refused as exc:
        return refusal(request, exc)
    return Response(status_code=204)


def _not_me(photo_id: UUID, request: Request, context: AppContext) -> None:
    with participant_scope(request, context, mutation=True) as (session, scope):
        params = {
            "o": scope.organization_id,
            "e": scope.event_id,
            "r": scope.registration_id,
            "p": photo_id,
        }
        # Lock order: the runner's order lock (checkout and payments start under it), then
        # the event's match lock, then the match row, as match review takes them.
        lock_registration(session, scope)
        session.execute(_BIB_EVENT_LOCK, params)
        if session.scalar(text("SELECT current_setting('transaction_isolation')")) != (
            "read committed"
        ):
            raise unavailable()
        match_id = session.scalar(_UNREVIEWED_MATCH, params)
        if match_id is None:
            raise denied(404)
        # A photo bought on its own stays downloadable; one in a payment already started
        # must stay downloadable once paid. All-photos access and orders not yet at payment
        # do not stop it (checkout re-checks each photo).
        if session.scalar(
            text(
                f"""SELECT EXISTS (SELECT 1 FROM marathon.download_entitlements e
                    WHERE {LIVE_ENTITLEMENT} AND e.access_kind='photo' AND e.photo_id=:p)"""
            ),
            params,
        ):
            raise refused("already_owned")
        if photo_id in open_items(session, scope)[1]:
            raise refused("in_open_order")
        session.execute(
            # No reviewer: the history must not name a staff member who once reset it.
            text("""UPDATE marathon.photo_registration_matches SET decision='rejected',
                reviewed_by_membership_id=NULL, reviewed_at=NULL, review_reason=:reason
                WHERE organization_id=:o AND event_id=:e AND id=:id"""),
            {**params, "id": match_id, "reason": NOT_ME_REASON},
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="match.rejected_by_participant",
            resource_type="photo_match",
            resource_id=match_id,
            event_id=scope.event_id,
            metadata={"registrationId": scope.registration_id},
        )
