"""P3-021 organizer photo deletion: irreversible, audited, idempotent tombstones.

Owners and admins only (the existing "review" capability); photographers, editors,
viewers and billing members are denied. No row is ever deleted: a tombstone in
marathon.photo_deletions (migration 0017) hides the photo from every API and participant
path through restrictive RLS, and the worker purges its storage within 24 hours. Usage is
kept; only a platform admin can reverse it.
"""

from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import select, text

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import BulkPhotoDeletionRequest

router = APIRouter(prefix="/events/{event_id}/photos", tags=["Photo deletion"])


def _delete(event_id: UUID, photo_ids: list[UUID], actor: Staff, context: AppContext) -> None:
    org, _ = event_scope(context, actor, event_id, "review")
    with staff_transaction(context.db, actor, org) as (session, member):
        session.scalar(
            select(Event)
            .where(Event.organization_id == org, Event.id == event_id)
            .with_for_update(read=True)
        )
        authorize_event(session, member, event_id, "review")
        if (
            session.scalar(text("SELECT current_setting('transaction_isolation')"))
            != "read committed"
        ):
            raise unavailable()
        params = dict(org=org, event=event_id, photos=sorted(photo_ids))
        # Same lock order as publication and the worker's result application: photos
        # sorted by id. Tombstoned photos are invisible here (restrictive RLS).
        live = list(
            session.execute(
                text("""SELECT id,publication_status FROM marathon.photos
            WHERE organization_id=:org AND event_id=:event AND id=ANY(:photos)
            ORDER BY id FOR UPDATE"""),
                params,
            ).mappings()
        )
        already = set(
            session.scalars(
                text("""SELECT photo_id FROM marathon.photo_deletions
            WHERE organization_id=:org AND event_id=:event AND photo_id=ANY(:photos)"""),
                params,
            )
        )
        # Unknown, other-event and other-tenant ids fail the whole request unchanged.
        if {row["id"] for row in live} | already != set(photo_ids):
            raise denied(404)
        if not live:
            return
        created = set(
            session.scalars(
                text("""INSERT INTO marathon.photo_deletions
            (organization_id,event_id,photo_id,source,deleted_by_user_id)
            SELECT :org,:event,p,'organizer',:actor FROM unnest(CAST(:live AS uuid[])) AS p
            ON CONFLICT DO NOTHING RETURNING photo_id"""),
                {**params, "actor": actor.user_id, "live": [row["id"] for row in live]},
            )
        )
        # A concurrent request that tombstoned first owns the audit row.
        for row in live:
            if row["id"] in created:
                record_audit(
                    session,
                    organization_id=org,
                    event_id=event_id,
                    actor_user_id=actor.user_id,
                    action="photo.deleted",
                    resource_type="photo",
                    resource_id=row["id"],
                    metadata={"source": "organizer", "from": row["publication_status"]},
                )


# Declare the static batch path before the UUID route.
@router.post("/deletions", status_code=204, response_class=Response)
def bulk_delete_photos(
    event_id: UUID, body: BulkPhotoDeletionRequest, actor: StaffDep, context: ContextDep
) -> Response:
    _delete(event_id, body.photo_ids, actor, context)
    return Response(status_code=204)


@router.delete("/{photo_id}", status_code=204, response_class=Response)
def delete_photo(event_id: UUID, photo_id: UUID, actor: StaffDep, context: ContextDep) -> Response:
    _delete(event_id, [photo_id], actor, context)
    return Response(status_code=204)
