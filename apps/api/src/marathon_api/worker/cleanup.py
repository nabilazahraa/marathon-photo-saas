"""Bounded rejected-object recovery using existing immutable validation receipts.

No bucket enumeration, byte reads or unconditional deletion. Migration 0013
provides the scoped boolean-only reference safety lookup. The
receipt is durable retry intent, not a new queue job: migration 0011 forbids setting
cleanup_status on a rejected receipt. A fresh pass revisits missing objects cheaply
via HEAD. Each pass uses a keyset cursor and must eventually restart from None.
"""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from uuid import UUID

from sqlalchemy import text

from marathon_api.database import mutation_timeouts, root_mutation_transaction
from marathon_api.storage import Namespace, _validate_key
from marathon_api.worker.originals import OriginalMissing, OriginalStore
from marathon_api.worker.publication import TenantDatabase


@dataclass(frozen=True)
class CleanupResult:
    scanned: int
    cleaned: int
    protected: int
    pending: int
    cursor: UUID | None


def sweep_rejected(
    database: TenantDatabase,
    stores: Callable[[UUID, UUID], OriginalStore],
    *,
    organization: UUID,
    event: UUID,
    after: UUID | None = None,
    limit: int = 25,
    has_budget: Callable[[], bool] = lambda: True,
) -> CleanupResult:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid_cleanup_limit")
    params = dict(org=organization, event=event, after=after, limit=limit)
    with database.tenant(organization) as session:
        mutation_timeouts(session)
        identifiers = list(
            session.scalars(
                text("""SELECT id
            FROM marathon.photo_validation_jobs
            WHERE organization_id=:org AND event_id=:event AND status='rejected'
              AND (CAST(:after AS uuid) IS NULL OR id>CAST(:after AS uuid))
            ORDER BY id LIMIT :limit"""),
                params,
            )
        )
    scanned = cleaned = protected = pending = 0
    cursor = after
    deadline = monotonic() + 30
    for identifier in identifiers:
        if monotonic() >= deadline or not has_budget():
            break
        scanned += 1
        cursor = identifier
        try:
            with database.tenant(organization) as session, root_mutation_transaction(session):
                mutation_timeouts(session)
                # Bounded SDK calls can outlive the ordinary staff idle limit.
                session.execute(
                    text("SELECT set_config('idle_in_transaction_session_timeout','180000ms',true)")
                )
                row = (
                    session.execute(
                        text("""SELECT s.id AS upload_id,s.object_key
                    FROM marathon.photo_validation_jobs j JOIN marathon.photo_upload_sessions s
                      ON (s.organization_id,s.event_id,s.id)=
                         (j.organization_id,j.event_id,j.upload_session_id)
                    WHERE j.organization_id=:org AND j.event_id=:event AND j.id=:id
                      AND j.status='rejected' AND s.status='completed'
                    FOR UPDATE OF j SKIP LOCKED"""),
                        {**params, "id": identifier},
                    )
                    .mappings()
                    .one_or_none()
                )
                state = "pending"
                if row is not None:
                    key = row["object_key"]
                    if _validate_key(key, organization, event) != Namespace.ORIGINALS:
                        raise ValueError("cleanup_scope_unavailable")
                    # Same lock as EVERY photo insert/key change. Terminal rejected
                    # receipts are permanent tombstones in guard_original_reference.
                    session.execute(
                        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                        {"key": "photo-original:" + key},
                    )
                    # Boolean-only lookup also protects malformed legacy cross-tenant references.
                    referenced = session.scalar(
                        text("SELECT marathon.upload_original_referenced(:event,:upload)"),
                        {"event": event, "upload": row["upload_id"]},
                    )
                    if referenced:
                        state = "protected"
                    else:
                        store = stores(organization, event)
                        try:
                            etag = store.head_etag(key)
                        except OriginalMissing:
                            pass
                        else:
                            store.delete(key, etag=etag)
                        state = "cleaned"
            # Count only after transaction exit: failed commit remains pending.
            if state == "cleaned":
                cleaned += 1
            elif state == "protected":
                protected += 1
            else:
                pending += 1
        except Exception:
            # Receipt survives provider/DB failures. Retrying this page or a new
            # full pass is safe, including death after DELETE before commit.
            pending += 1
    return CleanupResult(scanned, cleaned, protected, pending, cursor)
