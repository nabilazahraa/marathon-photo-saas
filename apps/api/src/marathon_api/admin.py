"""Platform-admin service (S8/S12). Access uses narrow database functions.

The API never reads platform_admins or sets a tenant context for admin work: each
function verifies that the actor is an active platform admin. Mutations write their
own platform_audit_events row in the same transaction; reads do not mutate audit.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import Database
from marathon_api.errors import mapped_db_errors
from marathon_api.identity import IdentityProvisioner
from marathon_api.users import find_or_provision_user


@contextmanager
def admin_session(db: Database) -> Iterator[Session]:
    with mapped_db_errors(), Session(db.identity) as session, session.begin():
        yield session


def _require_admin(session: Session, actor: UUID) -> None:
    # Gate before any side effect (for example identity provisioning). Raises 42501.
    session.execute(
        text("SELECT 1 FROM marathon.admin_list_organizations(:actor) LIMIT 1"), {"actor": actor}
    )


def is_platform_admin(db: Database, actor: UUID) -> bool:
    """P6-014: whether the actor is an active platform admin, for dashboard navigation only.

    Uses the same database gate as the admin routes (42501 from the function, mapped to 403).
    It grants nothing: every admin route still checks through its own database function.
    """
    try:
        with admin_session(db) as session:
            _require_admin(session, actor)
    except HTTPException as exc:
        if exc.status_code == 403:
            return False
        raise
    return True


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
        user = find_or_provision_user(session, provisioner, email_normalized)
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


def get_fee_contract(db: Database, actor: UUID, org_id: UUID, event_id: UUID) -> Any:
    with admin_session(db) as session:
        return session.execute(
            text("SELECT * FROM marathon.admin_get_fee_contract(:actor, :org, :event)"),
            {"actor": actor, "org": org_id, "event": event_id},
        ).one_or_none()
