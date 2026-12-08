"""P4-002 participant gallery: the signed-in runner's own photos.

Scope comes only from the server session (event and registration); no bib, registration
or event supplied by the browser is read. A photo appears when it is published and has
a current match to the session's registration that checkout accepts: approved by staff
(bib, face or manual), or a strong face match, shown at once without staff review
(P4-003 step 3). A staff rejection hides the photo. Only watermarked derivatives are returned, as
short-lived signed links; originals and object keys never leave the server.

Registered in main.py by the P4-P6 shared contract; this task edits only this module.
"""

import base64
import binascii
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from sqlalchemy import text

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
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
# migration 0021): a staff-approved current match, or a candidate match backed by active
# face evidence at its current revision (strong face matches need no staff review; owner
# decision 7 Dec 2026, P4-003), and no rejected current match. Bib candidates still wait
# for staff. Each photo is one row however many sources matched it. Also a completed
# preview job and both derivatives at the current watermark version, so totalCount counts
# exactly the photos that can be shown. Restrictive RLS hides deleted photos from the API
# role. Inlined rather than calling photo_purchasable per row; test_face_gallery_p4_003
# checks the two agree.
_ELIGIBLE = """FROM marathon.photos p
    WHERE p.organization_id=:org AND p.event_id=:event AND p.publication_status='published'
      AND EXISTS (SELECT 1 FROM marathon.current_photo_registration_matches c
        WHERE (c.organization_id,c.event_id,c.photo_id)=(p.organization_id,p.event_id,p.id)
          AND c.registration_id=:registration
          AND (c.decision='approved' OR (c.decision='candidate' AND EXISTS (
            SELECT 1 FROM marathon.photo_match_evidence e
            WHERE (e.organization_id,e.event_id,e.match_id)=(c.organization_id,c.event_id,c.id)
              AND e.source_kind='face' AND e.is_active
              AND e.evaluated_revision=c.evaluated_revision))))
      AND NOT EXISTS (SELECT 1 FROM marathon.current_photo_registration_matches r
        WHERE (r.organization_id,r.event_id,r.photo_id)=(p.organization_id,p.event_id,p.id)
          AND r.registration_id=:registration AND r.decision='rejected')
      AND EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
        WHERE (j.organization_id,j.event_id,j.photo_id)=(p.organization_id,p.event_id,p.id)
          AND j.job_kind='preview' AND j.status='completed')
      AND (SELECT count(*) FROM marathon.photo_variants v
        WHERE (v.organization_id,v.event_id,v.photo_id)=(p.organization_id,p.event_id,p.id)
          AND v.watermark_version=:watermark) = 2"""

_VARIANT_COLUMNS = ("private_object_key", "width_px", "height_px", "watermark_version")


def _variant_columns(kind: str, prefix: str) -> str:
    # kind, prefix and columns are constants of this module, never request input.
    return ",".join(
        f"(SELECT v.{column} FROM marathon.photo_variants v WHERE "
        "(v.organization_id,v.event_id,v.photo_id)=(p.organization_id,p.event_id,p.id) "
        f"AND v.variant_kind='{kind}') AS {prefix}_{column}"
        for column in _VARIANT_COLUMNS
    )


_SELECT = (
    "SELECT p.id,p.captured_at,p.created_at,"
    + _variant_columns("thumbnail", "thumb")
    + ","
    + _variant_columns("watermarked_preview", "preview")
    + " "
    + _ELIGIBLE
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
        total = session.scalar(text("SELECT count(*) " + _ELIGIBLE), params) or 0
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
                )
            )
    next_cursor = None
    if more:
        last = page[-1]
        next_cursor = _encode_cursor(last["created_at"], last["id"])
    return PhotoPage(items=items, nextCursor=next_cursor, totalCount=total)
