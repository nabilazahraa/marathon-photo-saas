"""Self-service invitations; authentication never activates a membership."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, membership, require_org_admin
from marathon_api.database import Database, mutation_timeouts, root_mutation_transaction
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import Assignment, Membership, Organization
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


def _lock_identity(db: Database, session: Session, actor: Staff, org: UUID) -> None:
    # Ticket issuance has no lasting authorization lock. The tenant backend consumes
    # it and owns the actual user SHARE lock through its own commit or rollback.
    target = session.execute(
        text("SELECT pg_backend_pid(), pg_current_xact_id()::text, session_user")
    ).one()
    with Session(db.identity) as identity, identity.begin():
        mutation_timeouts(identity)
        ticket = identity.scalar(
            text(
                "SELECT marathon.issue_mutation_identity_ticket("
                ":subject,:org,:pid,CAST(:xid AS xid8),CAST(:login AS name))"
            ),
            {
                "subject": actor.subject,
                "org": org,
                "pid": target[0],
                "xid": target[1],
                "login": target[2],
            },
        )
    user = session.scalar(
        text("SELECT marathon.lock_mutation_identity(:ticket)"), {"ticket": ticket}
    )
    if user != actor.user_id:
        raise denied(401)


@contextmanager
def _mutation_transaction(db: Database, actor: Staff, org: UUID) -> Iterator[Session]:
    with (
        db.mutation_admission(org),
        mapped_db_errors(),
        db.tenant(org) as session,
        root_mutation_transaction(session),
    ):
        mutation_timeouts(session)
        _lock_identity(db, session, actor, org)
        yield session


@contextmanager
def staff_transaction(
    db: Database, actor: Staff, organization_id: UUID
) -> Iterator[tuple[Session, Membership]]:
    """Guard owner/admin writes: identity -> organization -> actor -> resource.

    All authorization locks belong to the tenant transaction (migration 0008).
    Early capability checks avoid queuing callers who already lack authority;
    authoritative checks are repeated after locking. Resource writes and audits
    must stay inside this context. No separate backend retains authorization.
    The organization lock is taken before ANY membership or event/resource lock.
    This prevents mutual owner removal and actor/target lock cycles, and conflicts with status
    changes. Recheck authority after waiting; RLS alone checks only tenant identity.
    NO KEY UPDATE still serializes staff/status writes, but permits the FK KEY SHARE
    locks taken by event audit inserts. UPDATE would cycle with an event row lock.
    """
    # Non-locking capability rejection precedes admission and every blocking row lock.
    with db.tenant(organization_id) as preflight:
        mutation_timeouts(preflight)
        require_org_admin(membership(preflight, actor, organization_id))
    with _mutation_transaction(db, actor, organization_id) as session:
        # Repeat before row locking in case authority changed during ticket issuance.
        require_org_admin(membership(session, actor, organization_id))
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
    # Read-only eligibility discovery rejects unrelated callers before blocking locks.
    with Session(db.identity) as identity, identity.begin():
        mutation_timeouts(identity)
        org = identity.scalar(
            text("SELECT organization_id FROM marathon.resolve_own_invitation(:actor, :member)"),
            {"actor": actor.user_id, "member": membership_id},
        )
    if org is None:
        raise denied(404)
    with _mutation_transaction(db, actor, org) as session:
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
