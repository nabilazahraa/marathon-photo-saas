from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import jwt
from jwt import PyJWKClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from marathon_api.database import Database
from marathon_api.errors import denied, unavailable
from marathon_api.models import AppUser, Assignment, Event, Membership, Organization


class StaffVerifier(Protocol):
    def verify(self, token: str) -> str: ...


class CognitoVerifier:
    """Access tokens only; never accept a client-selected issuer or signing algorithm."""

    def __init__(self, issuer: str, client_id: str):
        self.issuer = issuer.rstrip("/")
        self.client_id = client_id
        self.jwks = (
            PyJWKClient(f"{self.issuer}/.well-known/jwks.json", timeout=5) if self.issuer else None
        )

    def verify(self, token: str) -> str:
        if self.jwks is None or not self.client_id:
            raise unavailable()
        try:
            key = self.jwks.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={
                    "verify_aud": False,
                    "require": ["exp", "iat", "iss", "sub", "token_use", "client_id"],
                },
            )
            if claims["token_use"] != "access" or claims["client_id"] != self.client_id:
                raise denied(401)
            subject = claims["sub"]
            if not isinstance(subject, str) or not subject:
                raise denied(401)
            return subject
        except jwt.PyJWTError:
            raise denied(401) from None


@dataclass(frozen=True)
class Staff:
    user_id: UUID
    organizations: frozenset[UUID]
    subject: str


def resolve_staff(db: Database, subject: str) -> Staff:
    with Session(db.identity) as session, session.begin():
        user = session.scalar(
            select(AppUser).where(AppUser.auth_subject == subject, AppUser.status == "active")
        )
        if user is None:
            raise denied(401)
        rows = session.execute(
            text("SELECT * FROM marathon.list_user_memberships(:user)"), {"user": user.id}
        ).all()
        return Staff(user.id, frozenset(row.organization_id for row in rows), subject)


def membership(session: Session, staff: Staff, organization_id: UUID) -> Membership:
    if organization_id not in staff.organizations:
        raise denied()
    member = session.scalar(
        select(Membership)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(
            Membership.user_id == staff.user_id,
            Membership.organization_id == organization_id,
            Membership.status == "active",
            Organization.status == "active",
        )
    )
    if member is None:
        raise denied()
    return member


def authorize_event(
    session: Session, member: Membership, event_id: UUID, capability: str = "metadata"
) -> Event:
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.organization_id == member.organization_id)
    )
    if event is None:
        raise denied(404)
    if member.role in {"owner", "admin"}:
        return event
    # Owner/admin-only capabilities: rosters, match review, staff assignment, event edits.
    if capability in {"roster", "review", "staff", "manage"}:
        raise denied()
    if capability == "billing" and member.role != "billing":
        raise denied()
    assignment = session.scalar(
        select(Assignment).where(
            Assignment.event_id == event_id,
            Assignment.membership_id == member.id,
            Assignment.organization_id == member.organization_id,
            Assignment.status == "active",
        )
    )
    if assignment is None:
        raise denied()
    if capability == "upload" and assignment.event_role not in {
        "manager",
        "editor",
        "photographer",
    }:
        raise denied()
    if capability == "upload" and member.role != "photographer":
        raise denied()
    return event


ORG_ADMIN_ROLES = frozenset({"owner", "admin"})


def require_org_admin(member: Membership) -> None:
    if member.role not in ORG_ADMIN_ROLES:
        raise denied()
