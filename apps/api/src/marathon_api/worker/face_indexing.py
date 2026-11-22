"""Persisted eligibility for P3-015 synthetic event-photo indexing only.

No configuration writer, provider client, enrollment or participant search lives
here. NULL retention keeps v0.2's existing meaning; no retention duration is set.
"""

from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

SYNTHETIC_PROVIDER = "synthetic_p3_015"


def collection_reference(organization: UUID, event: UUID) -> str:
    return f"synthetic:p3-015:{organization.hex}:{event.hex}"


def eligible_photo(
    session: Session, organization: UUID, event: UUID, photo: UUID
) -> RowMapping | None:
    """Resolve canonical accepted evidence under the caller's active tenant RLS.

    A queue scope alone proves nothing. Both the acceptance ledger and terminal
    validation receipt/checksum must agree with this exact photo. Search is a
    separate operation and its flag is deliberately not required for indexing.
    """
    return (
        session.execute(
            text("""SELECT a.face_collection_reference,a.face_retention_until
            FROM marathon.event_ai_configs a
            JOIN marathon.photos p ON (p.organization_id,p.event_id)=
                (a.organization_id,a.event_id)
            WHERE a.organization_id=:org AND a.event_id=:event AND p.id=:photo
              AND a.provider=:provider AND a.face_collection_reference=:collection
              AND a.face_indexing_enabled AND a.collection_deletion_requested_at IS NULL
              AND a.collection_deleted_at IS NULL
              AND (a.face_retention_until IS NULL OR
                   a.face_retention_until>clock_timestamp())
              AND EXISTS(SELECT 1 FROM marathon.photo_usage_events u
                  WHERE (u.organization_id,u.event_id,u.photo_id)=
                    (p.organization_id,p.event_id,p.id) AND u.usage_kind='accepted_original')
              AND EXISTS(SELECT 1 FROM marathon.photo_validation_jobs v
                  JOIN marathon.photo_upload_sessions s ON
                    (s.organization_id,s.event_id,s.id)=
                    (v.organization_id,v.event_id,v.upload_session_id)
                  WHERE (v.organization_id,v.event_id,v.photo_id)=
                    (p.organization_id,p.event_id,p.id) AND v.status='accepted'
                    AND v.validated_sha256=p.original_sha256 AND s.status='completed'
                    AND s.upload_batch_id=p.upload_batch_id
                    AND s.object_key=p.original_object_key)"""),
            dict(
                org=organization,
                event=event,
                photo=photo,
                provider=SYNTHETIC_PROVIDER,
                collection=collection_reference(organization, event),
            ),
        )
        .mappings()
        .one_or_none()
    )
