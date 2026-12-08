"""P4-003 event face-data retention sweep (owner decision, 7 Dec 2026, retention_deletion).

Event face data is deleted at gallery close (event archived) or 90 days after the event,
whichever is first, and when the organizer's attestation is revoked with none active
(``marathon.event_face_data_state``). For a due event the sweep, in order:

1. through ``marathon.request_face_data_deletion`` (a definer scoped to the caller's
   organization; the worker has no write right on event configs), switches indexing
   and search off and records the collection and per-face deletion requests;
2. waits while any face job for the event still holds a live lease, so an in-flight
   IndexFaces call cannot recreate the collection after it is deleted;
3. deletes the provider collection and records confirmation
   (``marathon.confirm_face_collection_deleted``) only after the provider confirms it
   or reports it absent.

Faces individually marked for deletion on an event that is not due are deleted face by
face; only the ids the provider confirms are marked deleted. Enrolled selfie faces whose
deletion was requested (consent withdrawal, inactive registration; P4-003 step 2) are
deleted the same way and confirmed through ``marathon.confirm_face_enrollment_deleted``;
the worker reads and marks them only through definers (it holds no enrollment rights).
Every step is idempotent and safe to retry. Logs carry fixed codes only: no collection,
face id or object key.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from marathon_api.database import mutation_timeouts
from marathon_api.worker.face_indexing import REKOGNITION_PROVIDER as PROVIDER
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


_CONFIG = """SELECT face_collection_reference, collection_deleted_at
    FROM marathon.event_ai_configs
    WHERE organization_id=:org AND event_id=:event AND provider=:provider"""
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
        # The function re-checks the deadline itself and is a no-op when not due.
        requested = bool(
            session.scalar(text("SELECT marathon.request_face_data_deletion(:event)"), params)
        )
        busy = bool(session.scalar(text(_LIVE_LEASE), params))
        faces = tuple(
            str(v)
            for v in session.scalars(text(_PENDING_FACES), {**params, "limit": MAX_DELETE_BATCH})
        )
        enrolled = {
            str(row[1]): UUID(str(row[0]))
            for row in session.execute(
                text(
                    "SELECT enrollment_id, provider_face_reference "
                    "FROM marathon.pending_face_enrollment_deletions(:event, :limit)"
                ),
                {**params, "limit": 1000},
            )
        }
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
            deleted = session.scalar(
                text("SELECT marathon.confirm_face_collection_deleted(:event)"), params
            )
        if deleted is None:
            return FaceRetentionResult()
        return FaceRetentionResult(collections_deleted=1, faces_deleted=int(deleted))
    if not faces and not enrolled:
        return FaceRetentionResult()
    requested_ids = tuple(sorted(set(faces) | set(enrolled)))[:MAX_DELETE_BATCH]
    try:
        confirmed = provider.delete_faces(collection, requested_ids)
    except Exception:
        _log.warning("face_delete_retry")
        return FaceRetentionResult(pending=1)
    if not confirmed:
        return FaceRetentionResult(pending=1)
    with database.tenant(organization) as session:
        mutation_timeouts(session)
        marked = session.execute(
            text("""UPDATE marathon.detected_faces SET provider_deleted_at=clock_timestamp()
            WHERE organization_id=:org AND event_id=:event
              AND provider_face_reference=ANY(:confirmed)
              AND provider_deletion_requested_at IS NOT NULL AND provider_deleted_at IS NULL
            RETURNING id"""),
            {**params, "confirmed": sorted(confirmed)},
        ).all()
        confirmed_enrollments = [enrolled[f] for f in sorted(confirmed) if f in enrolled]
        marked_enrollments = (
            int(
                session.scalar(
                    text("SELECT marathon.confirm_face_enrollment_deleted(:event, :ids)"),
                    {**params, "ids": confirmed_enrollments},
                )
                or 0
            )
            if confirmed_enrollments
            else 0
        )
    return FaceRetentionResult(
        faces_deleted=len(marked) + marked_enrollments,
        pending=1 if len(confirmed) < len(set(faces) | set(enrolled)) else 0,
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
