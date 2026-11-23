"""Read-only organizer photo library (P3-017): owner/admin only, keyset-paged.

Projects metadata only: no object keys, source filenames or participant data. Previews
are fetched separately through the signed preview-URL route.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import text

from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.onboarding import _lock_identity
from marathon_api.schemas import PhotoLibraryItem, PhotoLibraryList

router = APIRouter(prefix="/events/{event_id}", tags=["Photo library"])

# Live organization/membership authority and the page share one statement snapshot,
# as in progress.py. A revoked or downgraded actor gets no rows (404).
LIBRARY_SQL = """
WITH authority AS (
  SELECT m.id FROM marathon.events e
  JOIN marathon.organizations o ON o.id=e.organization_id AND o.status='active'
  JOIN marathon.organization_memberships m ON m.organization_id=o.id
  WHERE e.organization_id=:org AND e.id=:event AND m.user_id=:actor AND m.status='active'
    AND m.role IN ('owner','admin')
)
SELECT p.id,p.upload_batch_id,p.publication_status,p.processing_status,
  encode(p.original_sha256,'hex') AS checksum_sha256,p.byte_size,p.mime_type,
  p.width_px,p.height_px,p.captured_at,p.created_at AS uploaded_at,p.published_at,
  b.uploader_membership_id AS photographer_membership_id,u.display_name AS photographer_name
FROM authority
CROSS JOIN marathon.photos p
JOIN marathon.photo_upload_batches b
  ON (b.organization_id,b.event_id,b.id)=(p.organization_id,p.event_id,p.upload_batch_id)
LEFT JOIN marathon.organization_memberships pm
  ON pm.organization_id=b.organization_id AND pm.id=b.uploader_membership_id
LEFT JOIN marathon.app_users u ON u.id=pm.user_id
WHERE p.organization_id=:org AND p.event_id=:event
  AND (CAST(:after AS uuid) IS NULL OR p.id>CAST(:after AS uuid))
  AND (CAST(:publication AS text) IS NULL OR p.publication_status=CAST(:publication AS text))
  AND (CAST(:processing AS text) IS NULL OR p.processing_status=CAST(:processing AS text))
ORDER BY p.id LIMIT :limit
"""

AUTHORITY_SQL = """SELECT 1 FROM marathon.events e
  JOIN marathon.organizations o ON o.id=e.organization_id AND o.status='active'
  JOIN marathon.organization_memberships m ON m.organization_id=o.id
  WHERE e.organization_id=:org AND e.id=:event AND m.user_id=:actor AND m.status='active'
    AND m.role IN ('owner','admin')"""


@router.get("/photos", response_model=PhotoLibraryList)
def list_photos(
    event_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    after: UUID | None = None,
    publication_status: Annotated[
        Literal["hidden", "review", "published"] | None, Query(alias="publicationStatus")
    ] = None,
    processing_status: Annotated[
        Literal["pending", "running", "completed", "failed"] | None,
        Query(alias="processingStatus"),
    ] = None,
) -> PhotoLibraryList:
    org, _ = event_scope(context, actor, event_id, "review")
    params = dict(
        org=org,
        event=event_id,
        actor=actor.user_id,
        after=after,
        publication=publication_status,
        processing=processing_status,
        limit=limit + 1,
    )
    with mapped_db_errors(), context.db.tenant(org) as session:
        mutation_timeouts(session)
        _lock_identity(context.db, session, actor, org)
        rows = session.execute(text(LIBRARY_SQL), params).mappings().all()
        # An empty page must still distinguish "no photos" from "no authority".
        if not rows and session.execute(text(AUTHORITY_SQL), params).first() is None:
            raise denied(404)
    items = [PhotoLibraryItem.model_validate(row) for row in rows[:limit]]
    return PhotoLibraryList(
        items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None
    )
