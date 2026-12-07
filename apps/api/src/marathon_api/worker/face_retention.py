"""P4-003 event face-data retention sweep (owner decision, 7 Dec 2026, retention_deletion).

Event face data is deleted at gallery close (event archived) or 90 days after the event,
whichever is first, and when the organizer's attestation is revoked with none active
(``marathon.event_face_data_state``). For a due event the sweep, in order:

1. switches indexing and search off and records the collection deletion request and a
   deletion request on every detected face, in one tenant transaction;
2. waits while any face job for the event still holds a live lease, so an in-flight
   IndexFaces call cannot recreate the collection after it is deleted;
3. deletes the provider collection and records confirmation only after the provider
   confirms it (or reports it absent).

Faces individually marked for deletion on an event that is not due are deleted face by
face; only the ids the provider confirms are marked deleted. Every step is idempotent
and safe to retry. Logs carry fixed codes only: no collection, face id or object key.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from marathon_api.database import mutation_timeouts
from marathon_api.worker.face_index import PROVIDER
from marathon_api.worker.face_provider import MAX_DELETE_BATCH, FaceProvider, collection_id
from marathon_api.worker.publication import TenantDatabase

_log = logging.getLogger("marathon.worker.face_retention")


@dataclass(frozen=True)
class FaceRetentionResult:
    scopes: int = 0
    collections_deleted: int = 0
    faces_deleted: int = 0
    pending: int = 0
    scope_errors: int = 0


_CONFIG = """SELECT a.face_collection_reference, a.collection_deletion_requested_at,
        a.collection_deleted_at, s.due
    FROM marathon.event_ai_configs a
    CROSS JOIN LATERAL marathon.event_face_data_state(a.organization_id,a.event_id) s
    WHERE a.organization_id=:org AND a.event_id=:event AND a.provider=:provider
    FOR UPDATE OF a"""
_LIVE_LEASE = """SELECT EXISTS(SELECT 1 FROM marathon.photo_processing_jobs
    WHERE organization_id=:org AND event_id=:event AND job_kind='face_index'
      AND status='running' AND lease_expires_at>clock_timestamp())"""
_PENDING_FACES = """SELECT provider_face_reference FROM marathon.detected_faces
    WHERE organization_id=:org AND event_id=:event AND provider_face_reference IS NOT NULL
      AND provider_deletion_requested_at IS NOT NULL AND provider_deleted_at IS NULL
    ORDER BY provider_face_reference LIMIT :limit"""


def sweep_event(
    database: TenantDatabase, provider: FaceProvider, organization: UUID, event: UUID
) -> FaceRetentionResult:
    collection = collection_id(organization, event)
    params = dict(org=organization, event=event, provider=PROVIDER)
    with database.tenant(organization) as session:
        mutation_timeouts(session)
        row = session.execute(text(_CONFIG), params).mappings().one_or_none()
        if row is None or row["collection_deleted_at"] is not None:
            return FaceRetentionResult()
        if row["face_collection_reference"] != collection:
            # Never act on a reference that is not this event's own collection.
            return FaceRetentionResult(scope_errors=1)
        requested = row["collection_deletion_requested_at"] is not None
        if row["due"] and not requested:
            session.execute(
                text("""UPDATE marathon.event_ai_configs SET face_search_enabled=false,
                    face_indexing_enabled=false,
                    collection_deletion_requested_at=clock_timestamp(),
                    updated_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event"""),
                params,
            )
            session.execute(
                text("""UPDATE marathon.detected_faces
                SET provider_deletion_requested_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event
                  AND provider_deletion_requested_at IS NULL"""),
                params,
            )
            requested = True
        busy = bool(session.scalar(text(_LIVE_LEASE), params))
        faces = tuple(
            str(v)
            for v in session.scalars(text(_PENDING_FACES), {**params, "limit": MAX_DELETE_BATCH})
        )
    if requested:
        if busy:
            return FaceRetentionResult(pending=1)
        try:
            provider.delete_collection(collection)
        except Exception:
            _log.warning("face_collection_delete_retry")
            return FaceRetentionResult(pending=1)
        with database.tenant(organization) as session:
            mutation_timeouts(session)
            session.execute(
                text("""UPDATE marathon.event_ai_configs SET face_indexing_enabled=false,
                    face_search_enabled=false, collection_deleted_at=clock_timestamp(),
                    updated_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event AND provider=:provider
                  AND collection_deletion_requested_at IS NOT NULL
                  AND collection_deleted_at IS NULL"""),
                params,
            )
            deleted = session.execute(
                text("""UPDATE marathon.detected_faces
                SET provider_deletion_requested_at=
                      COALESCE(provider_deletion_requested_at,clock_timestamp()),
                    provider_deleted_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event
                  AND provider_deleted_at IS NULL RETURNING id"""),
                params,
            ).all()
        return FaceRetentionResult(collections_deleted=1, faces_deleted=len(deleted))
    if not faces:
        return FaceRetentionResult()
    try:
        confirmed = provider.delete_faces(collection, faces)
    except Exception:
        _log.warning("face_delete_retry")
        return FaceRetentionResult(pending=1)
    if not confirmed:
        return FaceRetentionResult(pending=1)
    with database.tenant(organization) as session:
        mutation_timeouts(session)
        deleted = session.execute(
            text("""UPDATE marathon.detected_faces SET provider_deleted_at=clock_timestamp()
            WHERE organization_id=:org AND event_id=:event
              AND provider_face_reference=ANY(:confirmed)
              AND provider_deletion_requested_at IS NOT NULL AND provider_deleted_at IS NULL
            RETURNING id"""),
            {**params, "confirmed": sorted(confirmed)},
        ).all()
    return FaceRetentionResult(
        faces_deleted=len(deleted), pending=1 if len(confirmed) < len(faces) else 0
    )


def sweep_face_retention(
    database: TenantDatabase,
    provider: FaceProvider,
    *,
    session_organization: UUID,
    scope_limit: int = 20,
    has_budget: Callable[[], bool] = lambda: True,
) -> FaceRetentionResult:
    """Sweep due events, each in its own tenant scope.

    ``session_organization`` only opens the listing session; the definer function
    returns (organization, event) identifiers across tenants and nothing else.
    """
    if type(scope_limit) is not int or not 1 <= scope_limit <= 100:
        raise ValueError("invalid_face_retention_scope_limit")
    try:
        with database.tenant(session_organization) as session:
            mutation_timeouts(session)
            scopes = [
                (row[0], row[1])
                for row in session.execute(
                    text(
                        "SELECT organization_id,event_id "
                        "FROM marathon.list_face_retention_scopes(:n)"
                    ),
                    dict(n=scope_limit),
                )
            ]
    except Exception:
        _log.warning("face_retention_scope_list_failed")
        scopes = []
    totals = [0, 0, 0, 0]
    for organization, event in scopes:
        if not has_budget():
            break
        try:
            result = sweep_event(database, provider, organization, event)
        except Exception:
            _log.warning("face_retention_scope_failed")
            result = FaceRetentionResult(pending=1)
        totals[0] += result.collections_deleted
        totals[1] += result.faces_deleted
        totals[2] += result.pending
        totals[3] += result.scope_errors
    return FaceRetentionResult(len(scopes), *totals)
