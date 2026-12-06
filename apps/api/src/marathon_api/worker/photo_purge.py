"""P3-021 storage purge for tombstoned photos through migration 0017's fenced interface.

Runs inside the existing scheduled recovery invocation (RecoveryScope.purge_deleted_photos);
it adds no queue, function or schedule. Each run sweeps every event with due deletions
(``purge_all_deleted_photos``). A claim commits before provider calls. The purge
transaction holds the tombstone lock through the deletions and the acknowledgement. Keys
come only from the database (recorded variants plus the pre-upload ledger), are all
checked against the tenant/event scope before anything is deleted, and are never
returned, logged or accepted from an invocation. Every step is idempotent: deleting an
absent object succeeds, so a crash or retry repeats safely.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import mutation_timeouts
from marathon_api.storage import Namespace, _validate_key
from marathon_api.worker.originals import OriginalMissing, OriginalStore
from marathon_api.worker.publication import TenantDatabase

_log = logging.getLogger("marathon.worker.photo_purge")


class VariantStore(Protocol):
    def delete_variant(self, key: str) -> None: ...


@dataclass(frozen=True)
class PhotoPurgeResult:
    claimed: int = 0
    completed: int = 0
    pending: int = 0
    scope_errors: int = 0
    scopes: int = 0


class _ScopeError(Exception):
    pass


_DELETED = """SELECT EXISTS (SELECT 1 FROM marathon.photo_deletions
    WHERE organization_id=:org AND event_id=:event AND photo_id=:photo)"""


def photo_deleted(session: Session, organization: UUID, event: UUID, photo: UUID) -> bool:
    """Processors skip tombstoned photos: no original read, render or DetectText call."""
    return bool(session.scalar(text(_DELETED), dict(org=organization, event=event, photo=photo)))


def _finish(
    database: TenantDatabase, organization: UUID, identity: dict[str, object], result: str
) -> None:
    try:
        with database.tenant(organization) as session:
            mutation_timeouts(session)
            session.execute(
                text("SELECT marathon.finish_photo_purge(:event,:photo,:token,:result)"),
                {**identity, "result": result},
            )
    except Exception:
        pass


def purge_deleted_photos(
    database: TenantDatabase,
    originals: Callable[[UUID, UUID], OriginalStore],
    variants: Callable[[UUID, UUID], VariantStore],
    *,
    organization: UUID,
    event: UUID,
    limit: int = 25,
    has_budget: Callable[[], bool] = lambda: True,
) -> PhotoPurgeResult:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid_purge_limit")
    claimed = completed = pending = scope_errors = 0
    deadline = monotonic() + 45
    for _ in range(limit):
        if monotonic() >= deadline or not has_budget():
            break
        token = uuid4()
        try:
            with database.tenant(organization) as session:
                mutation_timeouts(session)
                photo = session.scalar(
                    text("SELECT photo_id FROM marathon.claim_photo_purge(:event,:token)"),
                    dict(event=event, token=token),
                )
        except Exception:
            # A failed claim must not abort the rest of the recovery invocation.
            _log.warning("photo_purge_claim_failed")
            break
        if photo is None:
            break
        claimed += 1
        identity: dict[str, object] = dict(event=event, photo=photo, token=token)
        try:
            with database.tenant(organization) as session:
                mutation_timeouts(session)
                session.execute(
                    text("SELECT set_config('idle_in_transaction_session_timeout','150000ms',true)")
                )
                rows = (
                    session.execute(
                        text("SELECT * FROM marathon.lock_photo_purge(:event,:photo,:token)"),
                        identity,
                    )
                    .mappings()
                    .all()
                )
                if not rows:
                    raise RuntimeError("purge_claim_unavailable")
                # Validate every key before deleting anything (no partial deletion of a
                # photo whose recorded keys are inconsistent).
                planned: list[tuple[str, str]] = []
                for row in rows:
                    key, kind = row["object_key"], row["object_kind"]
                    try:
                        namespace = _validate_key(key, organization, event)
                    except ValueError:
                        raise _ScopeError() from None
                    if kind == "original" and namespace == Namespace.ORIGINALS:
                        planned.append(("original", key))
                    elif kind == "variant" and namespace in {
                        Namespace.PREVIEWS,
                        Namespace.THUMBNAILS,
                    }:
                        planned.append(("variant", key))
                    else:
                        raise _ScopeError()
                for kind, key in planned:
                    if kind == "original":
                        store = originals(organization, event)
                        try:
                            etag = store.head_etag(key)
                        except OriginalMissing:
                            continue
                        store.delete(key, etag=etag)
                    else:
                        variants(organization, event).delete_variant(key)
                if not session.scalar(
                    text("SELECT marathon.finish_photo_purge(:event,:photo,:token,'completed')"),
                    identity,
                ):
                    raise RuntimeError("purge_lease_unavailable")
            completed += 1
        except _ScopeError:
            scope_errors += 1
            _log.warning("photo_purge_key_out_of_scope")
            _finish(database, organization, identity, "scope_error")
        except Exception:
            # Partial provider success is safe to repeat: the tombstone and keys are
            # permanent and deleting an absent object is a no-op.
            pending += 1
            _log.warning("photo_purge_retry")
            _finish(database, organization, identity, "retry")
    return PhotoPurgeResult(claimed, completed, pending, scope_errors, 1 if claimed else 0)


def purge_all_deleted_photos(
    database: TenantDatabase,
    originals: Callable[[UUID, UUID], OriginalStore],
    variants: Callable[[UUID, UUID], VariantStore],
    *,
    session_organization: UUID,
    scope_limit: int = 20,
    limit: int = 25,
    has_budget: Callable[[], bool] = lambda: True,
) -> PhotoPurgeResult:
    """Sweep every event with due deletions (oldest first), each in its own tenant scope.

    ``session_organization`` only opens the listing session; the definer function
    returns (organization, event) identifiers across tenants and nothing else.
    """
    if type(scope_limit) is not int or not 1 <= scope_limit <= 100:
        raise ValueError("invalid_purge_scope_limit")
    try:
        with database.tenant(session_organization) as session:
            mutation_timeouts(session)
            scopes = [
                (row[0], row[1])
                for row in session.execute(
                    text(
                        "SELECT organization_id,event_id FROM marathon.list_photo_purge_scopes(:n)"
                    ),
                    dict(n=scope_limit),
                )
            ]
    except Exception:
        # A failed listing must not abort the rest of the recovery invocation.
        _log.warning("photo_purge_scope_list_failed")
        scopes = []
    claimed = completed = pending = scope_errors = 0
    for organization, event in scopes:
        if not has_budget():
            break
        result = purge_deleted_photos(
            database,
            originals,
            variants,
            organization=organization,
            event=event,
            limit=limit,
            has_budget=has_budget,
        )
        claimed += result.claimed
        completed += result.completed
        pending += result.pending
        scope_errors += result.scope_errors
    return PhotoPurgeResult(claimed, completed, pending, scope_errors, len(scopes))
