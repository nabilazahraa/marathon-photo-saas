"""Staff authentication and tenant/event scoping shared by organizer routes."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from marathon_api.auth import Staff, authorize_event, membership, resolve_staff
from marathon_api.context import AppContext, get_context
from marathon_api.errors import denied
from marathon_api.gallery_modes import event_view
from marathon_api.models import Event
from marathon_api.schemas import EventView

bearer = HTTPBearer(auto_error=False)
ContextDep = Annotated[AppContext, Depends(get_context)]


def staff(
    context: ContextDep,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Staff:
    if auth is None or auth.scheme.lower() != "bearer":
        raise denied(401)
    return resolve_staff(context.db, context.staff_verifier.verify(auth.credentials))


StaffDep = Annotated[Staff, Depends(staff)]


def selected_org(actor: Staff, selector: UUID) -> UUID:
    # Return the server-resolved UUID, not the selector, before opening a tenant transaction.
    for organization_id in actor.organizations:
        if organization_id == selector:
            return organization_id
    raise denied()


def event_scope(
    context: AppContext, actor: Staff, event_id: UUID, capability: str
) -> tuple[UUID, EventView]:
    # No client tenant hint is needed for UUID event routes. Search only resolved memberships.
    for organization_id in sorted(actor.organizations):
        with context.db.tenant(organization_id) as session:
            member = membership(session, actor, organization_id)
            if session.get(Event, event_id) is not None:
                event = authorize_event(session, member, event_id, capability)
                return organization_id, event_view(
                    session, event, manager=member.role in {"owner", "admin"}
                )
    raise denied(404)
