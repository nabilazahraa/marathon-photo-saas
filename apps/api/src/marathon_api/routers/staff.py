"""Organizer staff management (P2-008): memberships, invitations and event assignments.

Owners and admins only. Admins cannot grant, change or revoke owner/admin memberships.
Nobody changes their own membership. Invited memberships grant no organization access.
P2-019 activation requires exact-subject authentication and explicit acceptance.
"""

from uuid import UUID, uuid4

from fastapi import APIRouter
from sqlalchemy import func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import ORG_ADMIN_ROLES, membership, require_org_admin
from marathon_api.deps import ContextDep, StaffDep, event_scope, selected_org
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import AppUser, Assignment, Membership
from marathon_api.onboarding import invalidate_assignments, staff_transaction
from marathon_api.schemas import (
    MemberList,
    MemberStatusView,
    MemberUpdate,
    MemberView,
    StaffAssignmentList,
    StaffAssignmentUpdate,
    StaffAssignmentView,
    StaffInvitationCreate,
    StaffInvitationView,
)
from marathon_api.users import find_or_provision_user

router = APIRouter(prefix="/v1/organizer")
MAX_MEMBERS = 500


def _may_manage(actor_role: str, *roles: str | None) -> bool:
    """Admins may not touch owner/admin roles; owners may manage any role."""
    return actor_role == "owner" or not any(role in ORG_ADMIN_ROLES for role in roles)


@router.get("/organizations/{organization_id}/members", response_model=MemberList)
def list_members(organization_id: UUID, actor: StaffDep, context: ContextDep) -> MemberList:
    org = selected_org(actor, organization_id)
    with context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        rows = list(
            session.scalars(
                select(Membership)
                .where(Membership.organization_id == org)
                .order_by(Membership.created_at, Membership.id)
                .limit(MAX_MEMBERS)
            )
        )
        members = [(m.id, m.user_id, m.role, m.status, m.created_at) for m in rows]
    with Session(context.db.identity) as identity, identity.begin():
        # Copy values inside the session: commit expires ORM instances.
        users = {
            row.id: (row.email_normalized, row.display_name)
            for row in identity.execute(
                select(AppUser.id, AppUser.email_normalized, AppUser.display_name).where(
                    AppUser.id.in_([m[1] for m in members])
                )
            )
        }
    return MemberList(
        items=[
            MemberView(
                membership_id=mid,
                user_id=uid,
                email=users[uid][0],
                display_name=users[uid][1],
                role=role,
                status=status,
                created_at=created,
            )
            for mid, uid, role, status, created in members
            if uid in users
        ]
    )


@router.post(
    "/organizations/{organization_id}/invitations",
    status_code=201,
    response_model=StaffInvitationView,
)
def invite_member(
    organization_id: UUID, body: StaffInvitationCreate, actor: StaffDep, context: ContextDep
) -> StaffInvitationView:
    org = selected_org(actor, organization_id)
    # Authorize before any identity lookup or provisioning side effect.
    with context.db.tenant(org) as session:
        member = membership(session, actor, org)
        require_org_admin(member)
        if not _may_manage(member.role, body.role):
            raise denied()
    with mapped_db_errors(), Session(context.db.identity) as identity, identity.begin():
        user_id = find_or_provision_user(identity, context.provisioner, body.email_normalized).id
    with staff_transaction(context.db, actor, org) as (session, member):
        if not _may_manage(member.role, body.role):
            raise denied()
        existing = session.scalar(
            select(Membership)
            .where(Membership.organization_id == org, Membership.user_id == user_id)
            .with_for_update()
        )
        if existing is not None:
            if existing.status != "revoked" or not _may_manage(member.role, existing.role):
                raise denied(409)
            existing.role, existing.status = body.role, "invited"
            invalidate_assignments(session, existing, actor.user_id)
            membership_id = existing.id
        else:
            membership_id = uuid4()
            session.execute(
                insert(Membership).values(
                    id=membership_id,
                    organization_id=org,
                    user_id=user_id,
                    role=body.role,
                    status="invited",
                )
            )
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="membership.invited",
            resource_type="organization_membership",
            resource_id=membership_id,
            metadata={"role": body.role},
        )
    return StaffInvitationView(membership_id=membership_id, organization_id=org, role=body.role)


@router.patch(
    "/organizations/{organization_id}/members/{membership_id}", response_model=MemberStatusView
)
def update_member(
    organization_id: UUID,
    membership_id: UUID,
    body: MemberUpdate,
    actor: StaffDep,
    context: ContextDep,
) -> MemberStatusView:
    if body.role is None and body.status is None:
        raise denied(422)
    org = selected_org(actor, organization_id)
    with staff_transaction(context.db, actor, org) as (session, member):
        target = session.scalar(
            select(Membership)
            .where(Membership.organization_id == org, Membership.id == membership_id)
            .with_for_update()
        )
        if target is None:
            raise denied(404)
        if target.id == member.id or not _may_manage(member.role, target.role, body.role):
            raise denied()
        if target.status == "revoked":
            raise denied(409)
        loses_owner = (
            target.role == "owner"
            and target.status == "active"
            and (body.status == "revoked" or (body.role is not None and body.role != "owner"))
        )
        if loses_owner:
            others = session.scalar(
                select(func.count())
                .select_from(Membership)
                .where(
                    Membership.organization_id == org,
                    Membership.role == "owner",
                    Membership.status == "active",
                    Membership.id != target.id,
                )
            )
            if not others:
                raise denied(409)
        changes: dict[str, bool | int | UUID | str] = {}
        if body.role is not None and body.role != target.role:
            target.role = changes["role"] = body.role
        if body.status is not None:
            target.status = changes["status"] = body.status
        if changes:
            invalidate_assignments(session, target, actor.user_id)
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="membership.updated",
            resource_type="organization_membership",
            resource_id=target.id,
            metadata=changes,
        )
        return MemberStatusView(membership_id=target.id, role=target.role, status=target.status)


@router.get("/events/{event_id}/staff", response_model=StaffAssignmentList)
def list_event_staff(event_id: UUID, actor: StaffDep, context: ContextDep) -> StaffAssignmentList:
    org, _ = event_scope(context, actor, event_id, "staff")
    with context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        rows = session.scalars(
            select(Assignment)
            .where(Assignment.organization_id == org, Assignment.event_id == event_id)
            .order_by(Assignment.membership_id)
        )
        return StaffAssignmentList(items=[StaffAssignmentView.model_validate(r) for r in rows])


@router.put("/events/{event_id}/staff/{membership_id}", response_model=StaffAssignmentView)
def assign_event_staff(
    event_id: UUID,
    membership_id: UUID,
    body: StaffAssignmentUpdate,
    actor: StaffDep,
    context: ContextDep,
) -> StaffAssignmentView:
    org, _ = event_scope(context, actor, event_id, "staff")
    with staff_transaction(context.db, actor, org) as (session, _):
        target = session.scalar(
            select(Membership)
            .where(Membership.organization_id == org, Membership.id == membership_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if target is None:
            raise denied(404)
        if target.status == "revoked" and body.status == "active":
            raise denied(409)
        # Photographers get photographer assignments only, and only photographers get them.
        if (target.role == "photographer") != (body.event_role == "photographer"):
            raise denied(422)
        session.execute(
            pg_insert(Assignment)
            .values(
                id=uuid4(),
                organization_id=org,
                event_id=event_id,
                membership_id=membership_id,
                event_role=body.event_role,
                status=body.status,
            )
            .on_conflict_do_update(
                index_elements=["organization_id", "event_id", "membership_id"],
                set_={"event_role": body.event_role, "status": body.status},
            )
        )
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="staff_assignment.saved",
            resource_type="organization_membership",
            resource_id=membership_id,
            event_id=event_id,
            metadata={"eventRole": body.event_role, "status": body.status},
        )
    return StaffAssignmentView(
        membership_id=membership_id,
        event_id=event_id,
        event_role=body.event_role,
        status=body.status,
    )
