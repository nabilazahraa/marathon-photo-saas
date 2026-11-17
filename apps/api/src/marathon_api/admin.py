"""Platform-admin service (S8/S12). All access goes through migration 0002's functions.

The API never reads platform_admins or sets a tenant context for admin work: each
function verifies that the actor is an active platform admin and writes its own
platform_audit_events row in the same transaction.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from marathon_api.database import Database
from marathon_api.errors import denied, unavailable
from marathon_api.identity import IdentityProvisioner
from marathon_api.models import AppUser

# SQLSTATE -> HTTP status. Anything else propagates and becomes a generic 503.
SQLSTATE_STATUS = {
    "42501": 403,  # insufficient_privilege: not an active platform admin
    "P0002": 404,  # no_data_found: unknown or closed organization
    "23503": 404,  # foreign_key_violation: event not in that organization, unknown user
    "22023": 409,  # invalid_parameter_value: forbidden transition, contract not a draft
    "23505": 409,  # unique_violation: duplicate id, slug or membership
    "23514": 422,  # check_violation
    "22001": 422,  # string_data_right_truncation
}


def _status_for(exc: DBAPIError) -> int | None:
    return SQLSTATE_STATUS.get(getattr(exc.orig, "sqlstate", None) or "")


@contextmanager
def admin_session(db: Database) -> Iterator[Session]:
    try:
        with Session(db.identity) as session, session.begin():
            yield session
    except DBAPIError as exc:
        status = _status_for(exc)
        if status is None:
            raise
        raise HTTPException(status_code=status, detail="Request denied") from None


def _require_admin(session: Session, actor: UUID) -> None:
    # Gate before any side effect (for example identity provisioning). Raises 42501.
    session.execute(
        text("SELECT 1 FROM marathon.admin_list_organizations(:actor) LIMIT 1"), {"actor": actor}
    )


def list_organizations(db: Database, actor: UUID) -> list[Any]:
    with admin_session(db) as session:
        return list(
            session.execute(
                text("SELECT * FROM marathon.admin_list_organizations(:actor)"), {"actor": actor}
            ).all()
        )


def create_organization(db: Database, actor: UUID, org_id: UUID, name: str, slug: str) -> Any:
    with admin_session(db) as session:
        return session.execute(
            text("SELECT * FROM marathon.admin_create_organization(:actor, :id, :name, :slug)"),
            {"actor": actor, "id": org_id, "name": name, "slug": slug},
        ).one()


def set_organization_status(db: Database, actor: UUID, org_id: UUID, status: str) -> str:
    with admin_session(db) as session:
        return str(
            session.scalar(
                text("SELECT marathon.admin_set_organization_status(:actor, :org, :status)"),
                {"actor": actor, "org": org_id, "status": status},
            )
        )


def invite_owner(
    db: Database,
    provisioner: IdentityProvisioner | None,
    actor: UUID,
    org_id: UUID,
    email_normalized: str,
) -> UUID:
    with admin_session(db) as session:
        _require_admin(session, actor)
        # email_normalized is not unique in v0.2; an ambiguous match is refused, never guessed.
        users = list(
            session.scalars(
                select(AppUser).where(AppUser.email_normalized == email_normalized).limit(2)
            )
        )
        if len(users) > 1:
            raise denied(409)
        user: AppUser | None
        if users:
            user = users[0]
        else:
            if provisioner is None:
                raise unavailable()
            subject = provisioner.ensure_user(email_normalized)
            user = session.scalar(select(AppUser).where(AppUser.auth_subject == subject))
            if user is None:
                user_id = session.scalar(
                    text(
                        "INSERT INTO marathon.app_users(auth_subject, email_normalized) "
                        "VALUES (:subject, :email) RETURNING id"
                    ),
                    {"subject": subject, "email": email_normalized},
                )
                user = session.get(AppUser, user_id)
        if user is None or user.status != "active":
            raise denied(409)
        membership_id = session.scalar(
            text("SELECT marathon.admin_add_organization_owner(:actor, :org, :user)"),
            {"actor": actor, "org": org_id, "user": user.id},
        )
        return UUID(str(membership_id))


def save_fee_contract(
    db: Database, actor: UUID, org_id: UUID, event_id: UUID, terms: dict[str, Any]
) -> UUID:
    with admin_session(db) as session:
        contract_id = session.scalar(
            text(
                "SELECT marathon.admin_upsert_fee_contract(:actor, :org, :event, :tier, "
                ":registered, :fixed, :included, :extra, :currency)"
            ),
            {"actor": actor, "org": org_id, "event": event_id, **terms},
        )
        return UUID(str(contract_id))
