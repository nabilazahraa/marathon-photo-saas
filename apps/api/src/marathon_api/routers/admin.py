"""Platform-admin routes (P2-007). Authorization happens inside the database functions:
a valid staff token only identifies the actor; the functions refuse non-admins (403)."""

from uuid import UUID

from fastapi import APIRouter

from marathon_api import admin
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.errors import denied
from marathon_api.schemas import (
    AdminFeeContract,
    AdminFeeContractView,
    AdminOrganizationCreate,
    AdminOrganizationList,
    AdminOrganizationStatusChange,
    AdminOrganizationStatusView,
    AdminOrganizationView,
    AdminOwnerInvitation,
    AdminOwnerInvitationView,
    AdminSavedFeeContract,
)

router = APIRouter(prefix="/v1/admin")


@router.get("/organizations", response_model=AdminOrganizationList)
def list_platform_organizations(actor: StaffDep, context: ContextDep) -> AdminOrganizationList:
    rows = admin.list_organizations(context.db, actor.user_id)
    return AdminOrganizationList(items=[AdminOrganizationView.model_validate(r) for r in rows])


@router.post("/organizations", status_code=201, response_model=AdminOrganizationView)
def create_platform_organization(
    body: AdminOrganizationCreate, actor: StaffDep, context: ContextDep
) -> AdminOrganizationView:
    row = admin.create_organization(context.db, actor.user_id, body.id, body.name, body.slug)
    return AdminOrganizationView.model_validate(row)


@router.post("/organizations/{organization_id}/status", response_model=AdminOrganizationStatusView)
def set_platform_organization_status(
    organization_id: UUID,
    body: AdminOrganizationStatusChange,
    actor: StaffDep,
    context: ContextDep,
) -> AdminOrganizationStatusView:
    status = admin.set_organization_status(context.db, actor.user_id, organization_id, body.status)
    return AdminOrganizationStatusView(organization_id=organization_id, status=status)


@router.post(
    "/organizations/{organization_id}/owner-invitations",
    status_code=201,
    response_model=AdminOwnerInvitationView,
)
def invite_platform_organization_owner(
    organization_id: UUID, body: AdminOwnerInvitation, actor: StaffDep, context: ContextDep
) -> AdminOwnerInvitationView:
    membership_id = admin.invite_owner(
        context.db, context.provisioner, actor.user_id, organization_id, body.email_normalized
    )
    return AdminOwnerInvitationView(membership_id=membership_id, organization_id=organization_id)


# Differs from v0.3's /admin/events/{eventId}/fee-contract: admins have no cross-tenant
# event lookup, so the organization is explicit and the database FK checks the pairing.
@router.get(
    "/organizations/{organization_id}/events/{event_id}/fee-contract",
    response_model=AdminSavedFeeContract,
)
def get_event_fee_contract(
    organization_id: UUID, event_id: UUID, actor: StaffDep, context: ContextDep
) -> AdminSavedFeeContract:
    row = admin.get_fee_contract(context.db, actor.user_id, organization_id, event_id)
    if row is None:
        raise denied(404)
    return AdminSavedFeeContract.model_validate(row)


@router.put(
    "/organizations/{organization_id}/events/{event_id}/fee-contract",
    response_model=AdminFeeContractView,
)
def set_event_fee_contract(
    organization_id: UUID,
    event_id: UUID,
    body: AdminFeeContract,
    actor: StaffDep,
    context: ContextDep,
) -> AdminFeeContractView:
    contract_id = admin.save_fee_contract(
        context.db,
        actor.user_id,
        organization_id,
        event_id,
        {
            "tier": body.participant_tier_limit,
            "registered": body.registered_participant_count,
            "fixed": body.fixed_fee_minor,
            "included": body.included_unique_photo_count,
            "extra": body.per_extra_photo_minor,
            "currency": body.currency,
        },
    )
    return AdminFeeContractView(
        fee_contract_id=contract_id, organization_id=organization_id, event_id=event_id
    )
