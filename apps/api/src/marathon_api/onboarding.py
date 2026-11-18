"""Self-service invitations; authentication never activates a membership."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, require_org_admin
from marathon_api.database import Database
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import AppUser, Assignment, Membership, Organization
from marathon_api.schemas import InvitationAcceptanceView, OwnInvitationView


def invalidate_assignments(session: Session, member: Membership, actor: UUID) -> None:
    """Caller holds the membership lock. Assignment writers take the same lock."""
    events = list(
        session.scalars(
            update(Assignment)
            .where(
                Assignment.organization_id == member.organization_id,
                Assignment.membership_id == member.id,
                Assignment.status == "active",
            )
            .values(status="revoked")
            .returning(Assignment.event_id)
        )
    )
    for event in events:
        record_audit(
            session,
            organization_id=member.organization_id,
            actor_user_id=actor,
            event_id=event,
            action="staff_assignment.invalidated",
            resource_type="organization_membership",
            resource_id=member.id,
        )


def list_invitations(db: Database, actor: Staff) -> list[OwnInvitationView]:
    with Session(db.identity) as session, session.begin():
        return [
            OwnInvitationView.model_validate(row)
            for row in session.execute(
                text("SELECT * FROM marathon.list_user_invitations(:actor)"),
                {"actor": actor.user_id},
            )
        ]


@contextmanager
def _active_identity(db: Database, actor: Staff) -> Iterator[Session]:
    with Session(db.identity) as identity, identity.begin():
        # First in the lock order; held until the tenant transaction commits/rolls back.
        user = identity.scalar(
            select(AppUser)
            .where(AppUser.id == actor.user_id, AppUser.status == "active")
            .with_for_update(read=True)
        )
        if user is None:
            raise denied(401)
        yield identity


@contextmanager
def staff_transaction(
    db: Database, actor: Staff, organization_id: UUID
) -> Iterator[tuple[Session, Membership]]:
    """Serialize staff writes: identity -> organization -> actor -> target -> assignments.

    The organization lock is taken before ANY membership lock. This prevents mutual
    owner removal and actor/target lock cycles, and conflicts with organization status
    changes. Recheck authority after waiting; RLS alone checks only tenant identity.
    NO KEY UPDATE still serializes staff/status writes, but permits the FK KEY SHARE
    locks taken by event audit inserts. UPDATE would cycle with an event row lock.
    """
    with _active_identity(db, actor), mapped_db_errors(), db.tenant(organization_id) as session:
        organization = session.scalar(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update(key_share=True)
        )
        if organization is None or organization.status != "active":
            raise denied()
        member = session.scalar(
            select(Membership)
            .where(
                Membership.organization_id == organization_id,
                Membership.user_id == actor.user_id,
                Membership.status == "active",
            )
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        if member is None:
            raise denied()
        require_org_admin(member)
        yield session, member


def accept_invitation(
    db: Database, actor: Staff, membership_id: UUID, revision: int
) -> InvitationAcceptanceView:
    with _active_identity(db, actor) as identity:
        return _accept_in_tenant(db, identity, actor, membership_id, revision)


def _accept_in_tenant(
    db: Database, identity: Session, actor: Staff, membership_id: UUID, revision: int
) -> InvitationAcceptanceView:
    org = identity.scalar(
        text("SELECT organization_id FROM marathon.resolve_own_invitation(:actor, :member)"),
        {"actor": actor.user_id, "member": membership_id},
    )
    if org is None:
        raise denied(404)
    with mapped_db_errors(), db.tenant(org) as session:
        # Same organization-before-membership ordering as all organizer staff writes.
        organization = session.scalar(
            select(Organization).where(Organization.id == org).with_for_update(key_share=True)
        )
        member = session.scalar(
            select(Membership)
            .where(Membership.id == membership_id, Membership.organization_id == org)
            .with_for_update()
        )
        if (
            organization is None
            or organization.status != "active"
            or member is None
            or member.user_id != actor.user_id
            or member.status not in {"invited", "active"}
        ):
            raise denied(404)
        if member.invitation_revision != revision:
            raise denied(409)
        if member.status == "invited":
            member.status = "active"
            session.flush()
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="membership.accepted",
                resource_type="organization_membership",
                resource_id=member.id,
                metadata={"role": member.role, "invitationRevision": revision},
            )
        return InvitationAcceptanceView(
            membership_id=member.id,
            organization_id=org,
            role=member.role,
            invitation_revision=revision,
        )
