"""Staff user lookup by email, shared by platform-admin and organizer invitations (S13).

Runs on an identity-role session: the app role cannot read app_users.
"""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from marathon_api.errors import denied, unavailable
from marathon_api.identity import IdentityProvisioner
from marathon_api.models import AppUser


def find_or_provision_user(
    session: Session, provisioner: IdentityProvisioner | None, email_normalized: str
) -> AppUser:
    # email_normalized is not unique in v0.2; an ambiguous match is refused, never guessed.
    users = list(
        session.scalars(
            select(AppUser).where(AppUser.email_normalized == email_normalized).limit(2)
        )
    )
    if len(users) > 1:
        raise denied(409)
    user = users[0] if users else None
    if user is None:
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
    return user
