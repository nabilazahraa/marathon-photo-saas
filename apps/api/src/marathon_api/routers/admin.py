"""Platform-admin routes (P2-007). Authorization happens inside the database functions:
a valid staff token only identifies the actor; the functions refuse non-admins (403)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import text

from marathon_api import admin
from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.errors import denied
from marathon_api.routers import admin_overview, admin_reviews
from marathon_api.schemas import (
    AdminFailedJob,
    AdminFailedJobList,
    AdminFeeContract,
    AdminFeeContractView,
    AdminJobRetryRequest,
    AdminJobRetryView,
    AdminOrganizationCreate,
    AdminOrganizationList,
    AdminOrganizationStatusChange,
    AdminOrganizationStatusView,
    AdminOrganizationView,
    AdminOwnerInvitation,
    AdminOwnerInvitationView,
    AdminPhotoUsageReversalRequest,
    AdminPhotoUsageReversalView,
    AdminSavedFeeContract,
    FailedJobCategory,
)

router = APIRouter(prefix="/v1/admin")
router.include_router(admin_overview.router)
router.include_router(admin_reviews.router)


@router.get("/failed-jobs", response_model=AdminFailedJobList)
def list_failed_jobs(
    actor: StaffDep,
    context: ContextDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[
        str | None,
        Query(
            max_length=64,
            pattern=r"^(processing|validation|duplicate_cleanup|publication|bib_rematch|upload_cleanup):"
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
        ),
    ] = None,
) -> AdminFailedJobList:
    category, identifier = cursor.split(":") if cursor else (None, None)
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        rows = (
            session.execute(
                text("SELECT * FROM marathon.admin_list_failed_jobs(:actor,:limit,:category,:id)"),
                {
                    "actor": actor.user_id,
                    "limit": limit + 1,
                    "category": category,
                    "id": identifier,
                },
            )
            .mappings()
            .all()
        )
        items = [AdminFailedJob.model_validate(row) for row in rows[:limit]]
    after = f"{items[-1].category}:{items[-1].job_id}" if len(rows) > limit else None
    return AdminFailedJobList(items=items, next_cursor=after)


@router.post("/failed-jobs/{category}/{job_id}/retry", response_model=AdminJobRetryView)
def retry_failed_job(
    category: FailedJobCategory,
    job_id: UUID,
    body: AdminJobRetryRequest,
    actor: StaffDep,
    context: ContextDep,
) -> AdminJobRetryView:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        row = (
            session.execute(
                text("SELECT * FROM marathon.admin_retry_failed_job(:actor,:category,:id)"),
                {"actor": actor.user_id, "category": category, "id": job_id},
            )
            .mappings()
            .one()
        )
        return AdminJobRetryView.model_validate(row)


@router.post("/photos/{photo_id}/usage-reversal", response_model=AdminPhotoUsageReversalView)
def reverse_photo_usage(
    photo_id: UUID,
    body: AdminPhotoUsageReversalRequest,
    actor: StaffDep,
    context: ContextDep,
) -> AdminPhotoUsageReversalView:
    """P3-021 billing correction: one reversed_original per photo, platform admins only.

    The database function resolves the tenant, tombstones the photo and writes the
    platform audit; a repeat call returns reversed=false and changes nothing.
    """
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        row = (
            session.execute(
                text("SELECT * FROM marathon.admin_reverse_photo_usage(:actor,:photo,:reason)"),
                {"actor": actor.user_id, "photo": photo_id, "reason": body.reason},
            )
            .mappings()
            .one()
        )
        return AdminPhotoUsageReversalView.model_validate(row)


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
