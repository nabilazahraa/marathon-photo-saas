"""P6-039 platform inspection. Every database function checks the live admin grant.

These routes never impersonate an organizer, mint memberships or use the tenant LOGIN.
Only explicit metadata and aggregate counts leave the definer functions.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import text

from marathon_api import admin
from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.errors import denied
from marathon_api.event_reviews import add_review_states
from marathon_api.schemas import AdminOrganizationView
from marathon_api.schemas_admin_overview import (
    AdminActivityPage,
    AdminActivityRow,
    AdminEventDetail,
    AdminEventDetails,
    AdminEventEdit,
    AdminEventPage,
    AdminEventRow,
    AdminOverview,
    AdminStaffPage,
    AdminStaffRow,
    EventStatus,
)
from marathon_api.schemas_statistics import AdminStatistics

router = APIRouter()
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/overview", response_model=AdminOverview)
def overview(actor: StaffDep, context: ContextDep) -> AdminOverview:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        data = session.scalar(text("SELECT marathon.admin_overview(:a)"), {"a": actor.user_id})
        return AdminOverview.model_validate(data)


@router.get("/events", response_model=AdminEventPage)
def events(
    actor: StaffDep,
    context: ContextDep,
    organization_id: Annotated[UUID | None, Query(alias="organizationId")] = None,
    status: EventStatus | None = None,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Limit = 50,
    cursor: UUID | None = None,
) -> AdminEventPage:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        rows = (
            session.execute(
                text("SELECT * FROM marathon.admin_browse_events(:a,:o,:s,:q,:n,:c)"),
                {
                    "a": actor.user_id,
                    "o": organization_id,
                    "s": status,
                    "q": q,
                    "n": limit + 1,
                    "c": cursor,
                },
            )
            .mappings()
            .all()
        )
        items = [AdminEventRow.model_validate(row) for row in rows[:limit]]
        add_review_states(session, actor.user_id, items)
        return AdminEventPage(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@router.get("/organizations/{organization_id}/overview", response_model=AdminOverview)
def organization_overview(
    organization_id: UUID, actor: StaffDep, context: ContextDep
) -> AdminOverview:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        return AdminOverview.model_validate(
            session.scalar(
                text("SELECT marathon.admin_overview(:a,:o)"),
                {"a": actor.user_id, "o": organization_id},
            )
        )


@router.get("/organizations/{organization_id}/details", response_model=AdminOrganizationView)
def organization_details(
    organization_id: UUID, actor: StaffDep, context: ContextDep
) -> AdminOrganizationView:
    rows = admin.list_organizations(context.db, actor.user_id)
    row = next((row for row in rows if row.id == organization_id), None)
    if row is None:
        raise denied(404)
    return AdminOrganizationView.model_validate(row)


@router.get("/organizations/{organization_id}/staff", response_model=AdminStaffPage)
def organization_staff(
    organization_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    limit: Limit = 50,
    cursor: UUID | None = None,
) -> AdminStaffPage:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        rows = (
            session.execute(
                text("SELECT * FROM marathon.admin_organization_staff(:a,:o,:n,:c)"),
                {"a": actor.user_id, "o": organization_id, "n": limit + 1, "c": cursor},
            )
            .mappings()
            .all()
        )
        items = [AdminStaffRow.model_validate(row) for row in rows[:limit]]
        return AdminStaffPage(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@router.get("/events/{event_id}", response_model=AdminEventDetails)
def event_details(event_id: UUID, actor: StaffDep, context: ContextDep) -> AdminEventDetails:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        params = {"a": actor.user_id, "e": event_id}
        event = session.scalar(text("SELECT marathon.admin_event_detail(:a,:e)"), params)
        counts = session.scalar(text("SELECT marathon.admin_overview(:a,NULL,:e)"), params)
        detail = AdminEventDetail.model_validate(event)
        add_review_states(session, actor.user_id, [detail])
        return AdminEventDetails(
            event=detail,
            overview=AdminOverview.model_validate(counts),
        )


@router.put("/events/{event_id}/details", response_model=AdminEventDetail)
def edit_event_details(
    event_id: UUID, body: AdminEventEdit, actor: StaffDep, context: ContextDep
) -> AdminEventDetail:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        session.execute(
            text("SELECT marathon.admin_update_event_details(:a,:e,:v,:n,:s,:t,:l)"),
            {
                "a": actor.user_id,
                "e": event_id,
                "v": body.expected_version,
                "n": body.name,
                "s": body.starts_at,
                "t": body.timezone_name,
                "l": body.location_label,
            },
        )
        detail = AdminEventDetail.model_validate(
            session.scalar(
                text("SELECT marathon.admin_event_detail(:a,:e)"),
                {"a": actor.user_id, "e": event_id},
            )
        )
        add_review_states(session, actor.user_id, [detail])
        return detail


@router.get("/activity", response_model=AdminActivityPage)
def activity(
    actor: StaffDep,
    context: ContextDep,
    organization_id: Annotated[UUID | None, Query(alias="organizationId")] = None,
    event_id: Annotated[UUID | None, Query(alias="eventId")] = None,
    limit: Limit = 50,
    cursor: Annotated[str | None, Query(max_length=100)] = None,
) -> AdminActivityPage:
    before, after = None, None
    if cursor is not None:
        try:
            timestamp, identifier = cursor.split("|")
            before, after = datetime.fromisoformat(timestamp), UUID(identifier)
            if before.tzinfo is None:
                raise ValueError
        except ValueError:
            raise denied(422) from None
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        rows = (
            session.execute(
                text("SELECT * FROM marathon.admin_activity(:a,:o,:e,:n,:b,:c)"),
                {
                    "a": actor.user_id,
                    "o": organization_id,
                    "e": event_id,
                    "n": limit + 1,
                    "b": before,
                    "c": after,
                },
            )
            .mappings()
            .all()
        )
        items = [AdminActivityRow.model_validate(row) for row in rows[:limit]]
        next_cursor = (
            f"{items[-1].occurred_at.isoformat()}|{items[-1].id}" if len(rows) > limit else None
        )
        return AdminActivityPage(items=items, next_cursor=next_cursor)


@router.get("/statistics", response_model=AdminStatistics)
def statistics(
    actor: StaffDep,
    context: ContextDep,
    days: Annotated[Literal["7", "30", "90"], Query()] = "30",
    event_id: Annotated[UUID | None, Query(alias="eventId")] = None,
) -> AdminStatistics:
    """P6-065: daily totals of visits, sign-ins, galleries and orders."""
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        data = session.scalar(
            text("SELECT marathon.admin_statistics(:a,:d,:e)"),
            {"a": actor.user_id, "d": int(days), "e": event_id},
        )
        return AdminStatistics.model_validate(data)
