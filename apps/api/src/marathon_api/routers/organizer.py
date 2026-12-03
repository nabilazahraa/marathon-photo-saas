from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select, text

from marathon_api.auth import membership
from marathon_api.deps import ContextDep, StaffDep, event_scope, selected_org
from marathon_api.errors import unavailable
from marathon_api.models import Assignment, Event
from marathon_api.routers import (
    matches,
    photo_deletion,
    photo_library,
    previews,
    progress,
    publication,
    uploads,
)
from marathon_api.schemas import EventList, EventView, OrganizationList, OrganizationView

router = APIRouter(prefix="/v1/organizer")


@router.get("/organizations", response_model=OrganizationList)
def organizations(actor: StaffDep, context: ContextDep) -> OrganizationList:
    items = []
    for organization_id in sorted(actor.organizations):
        with context.db.tenant(organization_id) as session:
            member = membership(session, actor, organization_id)
            name = session.scalar(
                text("SELECT name FROM marathon.organizations WHERE id=:id"),
                {"id": organization_id},
            )
            items.append(
                OrganizationView(
                    organization_id=organization_id,
                    organization_name=str(name),
                    role=member.role,
                )
            )
    return OrganizationList(items=items)


@router.get("/events", response_model=EventList)
def events(
    actor: StaffDep,
    context: ContextDep,
    organization_id: Annotated[UUID, Query(alias="organizationId")],
    cursor: UUID | None = None,
) -> EventList:
    organization_id = selected_org(actor, organization_id)
    with context.db.tenant(organization_id) as session:
        member = membership(session, actor, organization_id)
        query = select(Event).where(Event.organization_id == organization_id)
        if member.role not in {"owner", "admin"}:
            query = query.join(
                Assignment,
                (Assignment.event_id == Event.id)
                & (Assignment.organization_id == Event.organization_id),
            ).where(Assignment.membership_id == member.id, Assignment.status == "active")
        if cursor:
            query = query.where(Event.id > cursor)
        rows = list(session.scalars(query.order_by(Event.id).limit(101)))
        return EventList(
            items=[EventView.model_validate(row) for row in rows[:100]],
            next_cursor=str(rows[99].id) if len(rows) > 100 else None,
        )


@router.get("/events/{event_id}", response_model=EventView)
def event(event_id: UUID, actor: StaffDep, context: ContextDep) -> EventView:
    return event_scope(context, actor, event_id, "metadata")[1]


# Permission checks remain real even where later-phase capabilities are unavailable.
@router.get("/events/{event_id}/orders")
def orders(event_id: UUID, actor: StaffDep, context: ContextDep) -> None:
    event_scope(context, actor, event_id, "billing")
    raise unavailable()


router.include_router(uploads.router)

router.include_router(previews.router)
router.include_router(matches.router)

router.include_router(publication.router)
router.include_router(photo_deletion.router)
router.include_router(progress.router)
router.include_router(photo_library.router)
