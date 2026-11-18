"""Provider-resolved staff subjects, shared by admin and organizer invitations (P2-019).

Runs on an identity-role session: the app role cannot read app_users.
"""

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from marathon_api.errors import denied, unavailable
from marathon_api.identity import IdentityProvisioner
from marathon_api.models import AppUser


def find_or_provision_user(
    session: Session, provisioner: IdentityProvisioner | None, email_normalized: str
) -> AppUser:
    if provisioner is None:
        raise unavailable()
    subject = provisioner.ensure_user(email_normalized)
    if not subject or not subject.strip():
        raise unavailable()
    # email_normalized is not unique in v0.2; an ambiguous match is refused, never guessed.
    users = list(
        session.scalars(
            select(AppUser).where(AppUser.email_normalized == email_normalized).limit(2)
        )
    )
    if len(users) > 1 or any(user.auth_subject != subject for user in users):
        raise denied(409)
    user = session.scalar(select(AppUser).where(AppUser.auth_subject == subject))
    if user is None:
        # Same-subject provisioning races converge on the unique subject, never email.
        session.execute(
            insert(AppUser)
            .values(id=uuid4(), auth_subject=subject, email_normalized=email_normalized)
            .on_conflict_do_nothing(index_elements=["auth_subject"])
        )
        user = session.scalar(select(AppUser).where(AppUser.auth_subject == subject))
    if user is None or user.status != "active":
        raise denied(409)
    return user
