from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select, text

from marathon_api import admin as platform_admin
from marathon_api.auth import Staff, membership
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope, selected_org
from marathon_api.gallery_modes import event_views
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
from marathon_api.schemas import (
    EventList,
    EventView,
    OrganizationList,
    OrganizationView,
    StaffViewer,
)

router = APIRouter(prefix="/v1/organizer")


def _organization_views(actor: Staff, context: AppContext) -> list[OrganizationView]:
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
    return items


@router.get("/organizations", response_model=OrganizationList)
def organizations(actor: StaffDep, context: ContextDep) -> OrganizationList:
    return OrganizationList(items=_organization_views(actor, context))


@router.get("/viewer", response_model=StaffViewer)
def viewer(actor: StaffDep, context: ContextDep) -> StaffViewer:
    """P6-014: the dashboard's navigation context in one call instead of two (the membership
    list and a platform-admin probe). The memberships are the same as /organizations."""
    return StaffViewer(
        platform_admin=platform_admin.is_platform_admin(context.db, actor.user_id),
        organizations=_organization_views(actor, context),
    )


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
            items=event_views(session, rows[:100], manager=member.role in {"owner", "admin"}),
            next_cursor=str(rows[99].id) if len(rows) > 100 else None,
        )


@router.get("/events/{event_id}", response_model=EventView)
def event(event_id: UUID, actor: StaffDep, context: ContextDep) -> EventView:
    return event_scope(context, actor, event_id, "metadata")[1]


router.include_router(uploads.router)

router.include_router(previews.router)
router.include_router(previews.batch_router)  # P6-014
router.include_router(matches.router)

router.include_router(publication.router)
router.include_router(photo_deletion.router)
router.include_router(progress.router)
router.include_router(photo_library.router)
