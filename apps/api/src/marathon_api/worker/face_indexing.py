"""Persisted face-indexing eligibility: P3-015 synthetic and P4-003 attested real events.

No configuration writer, provider client, enrollment or participant search lives
here. For the synthetic path NULL retention keeps v0.2's existing meaning. The real
path (``indexing_config``) requires the organizer attestation and the event face-data
deadline from migration 0019.
"""

from uuid import UUID

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.worker.face_provider import collection_id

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


REKOGNITION_PROVIDER = "aws_rekognition"

_GATE = """SELECT a.face_collection_reference, s.delete_after,
        p.original_object_key, p.original_sha256
    FROM marathon.event_ai_configs a
    JOIN marathon.photos p ON (p.organization_id,p.event_id)=(a.organization_id,a.event_id)
    CROSS JOIN LATERAL marathon.event_face_data_state(a.organization_id,a.event_id) s
    WHERE a.organization_id=:org AND a.event_id=:event AND p.id=:photo
      AND a.provider=:provider AND a.face_collection_reference=:collection
      AND a.face_indexing_enabled AND a.collection_deletion_requested_at IS NULL
      AND a.collection_deleted_at IS NULL
      AND s.attested AND NOT s.due
      AND NOT EXISTS(SELECT 1 FROM marathon.photo_deletions d
          WHERE (d.organization_id,d.event_id,d.photo_id)=(p.organization_id,p.event_id,p.id))
      AND EXISTS(SELECT 1 FROM marathon.photo_usage_events u
          WHERE (u.organization_id,u.event_id,u.photo_id)=
            (p.organization_id,p.event_id,p.id) AND u.usage_kind='accepted_original')
      AND EXISTS(SELECT 1 FROM marathon.photo_validation_jobs v
          JOIN marathon.photo_upload_sessions s2 ON
            (s2.organization_id,s2.event_id,s2.id)=
            (v.organization_id,v.event_id,v.upload_session_id)
          WHERE (v.organization_id,v.event_id,v.photo_id)=
            (p.organization_id,p.event_id,p.id) AND v.status='accepted'
            AND v.validated_sha256=p.original_sha256 AND s2.status='completed'
            AND s2.upload_batch_id=p.upload_batch_id
            AND s2.object_key=p.original_object_key)"""


def indexing_config(
    session: Session, organization: UUID, event: UUID, photo: UUID, *, lock: bool = False
) -> RowMapping | None:
    """The single real-provider indexing gate, under the caller's tenant RLS.

    ``lock`` first takes the event's advisory lock in shared mode; the
    deletion-request function takes it exclusively,
    function also takes, so indexing results and a deletion request serialize.
    """
    if lock:
        session.execute(
            text("SELECT pg_advisory_xact_lock_shared(marathon.face_event_lock_key(:org,:event))"),
            dict(org=organization, event=event),
        )
    return (
        session.execute(
            text(_GATE),
            dict(
                org=organization,
                event=event,
                photo=photo,
                provider=REKOGNITION_PROVIDER,
                collection=collection_id(organization, event),
            ),
        )
        .mappings()
        .one_or_none()
    )


def face_index_eligible(session: Session, organization: UUID, event: UUID, photo: UUID) -> bool:
    """Scheduling gate: the synthetic P3-015 contract or an attested real event."""
    return (
        eligible_photo(session, organization, event, photo) is not None
        or indexing_config(session, organization, event, photo) is not None
    )
