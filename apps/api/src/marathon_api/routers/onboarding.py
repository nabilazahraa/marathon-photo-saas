"""Authenticated self-invitations, outside normal organizer authorization."""

from uuid import UUID

from fastapi import APIRouter

from marathon_api.deps import ContextDep, StaffDep
from marathon_api.onboarding import accept_invitation, list_invitations
from marathon_api.schemas import InvitationAcceptance, InvitationAcceptanceView, OwnInvitationList

router = APIRouter(prefix="/v1/staff/invitations")


@router.get("", response_model=OwnInvitationList)
def invitations(actor: StaffDep, context: ContextDep) -> OwnInvitationList:
    return OwnInvitationList(items=list_invitations(context.db, actor))


@router.post("/{membership_id}/accept", response_model=InvitationAcceptanceView)
def accept(
    membership_id: UUID, body: InvitationAcceptance, actor: StaffDep, context: ContextDep
) -> InvitationAcceptanceView:
    return accept_invitation(context.db, actor, membership_id, body.invitation_revision)
