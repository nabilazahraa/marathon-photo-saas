"""P3-021 storage purge for tombstoned photos through migration 0017's fenced interface.

Runs inside the existing scheduled recovery invocation (RecoveryScope.purge_deleted_photos);
it adds no queue, function or schedule. A claim commits before provider calls. The purge
transaction holds the tombstone lock through the deletions and the acknowledgement. Keys
come only from the database, are checked against the tenant/event scope, and are never
returned, logged or accepted from an invocation. Every step is idempotent: deleting an
absent object succeeds, so a crash or retry repeats safely.
"""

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


class VariantStore(Protocol):
    def delete_variant(self, key: str) -> None: ...


@dataclass(frozen=True)
class PhotoPurgeResult:
    claimed: int = 0
    completed: int = 0
    pending: int = 0


_DELETED = """SELECT EXISTS (SELECT 1 FROM marathon.photo_deletions
    WHERE organization_id=:org AND event_id=:event AND photo_id=:photo)"""


def photo_deleted(session: Session, organization: UUID, event: UUID, photo: UUID) -> bool:
    """Processors skip tombstoned photos: no original read, render or DetectText call."""
    return bool(session.scalar(text(_DELETED), dict(org=organization, event=event, photo=photo)))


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
    claimed = completed = pending = 0
    deadline = monotonic() + 45
    for _ in range(limit):
        if monotonic() >= deadline or not has_budget():
            break
        token = uuid4()
        with database.tenant(organization) as session:
            mutation_timeouts(session)
            photo = session.scalar(
                text("SELECT photo_id FROM marathon.claim_photo_purge(:event,:token)"),
                dict(event=event, token=token),
            )
        if photo is None:
            break
        claimed += 1
        identity = dict(event=event, photo=photo, token=token)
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
                for row in rows:
                    key, kind = row["object_key"], row["object_kind"]
                    namespace = _validate_key(key, organization, event)
                    if kind == "original" and namespace == Namespace.ORIGINALS:
                        store = originals(organization, event)
                        try:
                            etag = store.head_etag(key)
                        except OriginalMissing:
                            continue
                        store.delete(key, etag=etag)
                    elif kind == "variant" and namespace in {
                        Namespace.PREVIEWS,
                        Namespace.THUMBNAILS,
                    }:
                        variants(organization, event).delete_variant(key)
                    else:
                        raise RuntimeError("purge_scope_unavailable")
                if not session.scalar(
                    text("SELECT marathon.finish_photo_purge(:event,:photo,:token,'completed')"),
                    identity,
                ):
                    raise RuntimeError("purge_lease_unavailable")
            completed += 1
        except Exception:
            # Partial provider success is safe to repeat: the tombstone and keys are
            # permanent and deleting an absent object is a no-op.
            pending += 1
            try:
                with database.tenant(organization) as session:
                    mutation_timeouts(session)
                    session.execute(
                        text("SELECT marathon.finish_photo_purge(:event,:photo,:token,'retry')"),
                        identity,
                    )
            except Exception:
                pass
    return PhotoPurgeResult(claimed, completed, pending)
