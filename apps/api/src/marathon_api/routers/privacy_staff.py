"""P4-004 staff privacy controls (organizer and admin).

Roster email correction (FR-AUT-06): a participant whose roster email is wrong gets no
access until an organizer owner or admin with roster rights for the event corrects it
here; an email is never changed on a bib alone and there is no participant recovery flow
(owner decision, 7 Dec 2026). The change voids the registration's open sign-in codes and
revokes its live sessions in the same transaction, and is audited without the email values.
Face settings and clearing an enrolled face follow once P4-003 merges.

Registered in main.py by the P4-P6 shared contract; this task edits only this module.
"""

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import CursorResult, select, update

from marathon_api import roster
from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import Event, ParticipantChallenge, ParticipantSession, Registration
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import RegistrationView
from marathon_api.schemas_privacy_staff import RegistrationEmailChange

router = APIRouter(prefix="/v1", tags=["Staff privacy"])


def _normalized(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 320 or not roster.EMAIL.fullmatch(email):
        raise denied(422)
    return email


def _view(registration: Registration) -> RegistrationView:
    return RegistrationView(
        id=registration.id,
        bib_number=registration.bib_number,
        email=registration.email_normalized,
        display_name=registration.display_name,
        race_category=registration.race_category,
        status=registration.status,
    )


@router.put(
    "/organizer/events/{event_id}/registrations/{registration_id}/email",
    response_model=RegistrationView,
)
def change_registration_email(
    event_id: UUID,
    registration_id: UUID,
    body: RegistrationEmailChange,
    actor: StaffDep,
    context: ContextDep,
) -> RegistrationView:
    email = _normalized(body.email)
    org, _ = event_scope(context, actor, event_id, "roster")
    # Owner/admin only (the roles that may already edit the roster), rechecked under locks.
    with mapped_db_errors(), staff_transaction(context.db, actor, org) as (session, member):
        session.scalar(select(Event).where(Event.id == event_id).with_for_update(read=True))
        authorize_event(session, member, event_id, "roster")
        registration = session.scalar(
            select(Registration)
            .where(
                Registration.organization_id == org,
                Registration.event_id == event_id,
                Registration.id == registration_id,
            )
            .with_for_update()
        )
        if registration is None:
            raise denied(404)
        if registration.status == "deleted":
            # Never put personal data back on a privacy-deleted record.
            raise HTTPException(status.HTTP_409_CONFLICT, "Registration is deleted")
        if registration.email_normalized == email:
            return _view(registration)
        now = datetime.now(UTC)
        registration.email_normalized = email
        registration.updated_at = now
        scope = (
            (ParticipantSession.organization_id == org)
            & (ParticipantSession.event_id == event_id)
            & (ParticipantSession.registration_id == registration_id)
        )
        revoked = cast(
            CursorResult[Any],
            session.execute(
                update(ParticipantSession)
                .where(
                    scope,
                    ParticipantSession.revoked_at.is_(None),
                    ParticipantSession.expires_at > now,
                )
                .values(revoked_at=now)
            ),
        ).rowcount
        voided = cast(
            CursorResult[Any],
            session.execute(
                update(ParticipantChallenge)
                .where(
                    ParticipantChallenge.organization_id == org,
                    ParticipantChallenge.event_id == event_id,
                    ParticipantChallenge.registration_id == registration_id,
                    ParticipantChallenge.consumed_at.is_(None),
                    ParticipantChallenge.expires_at > now,
                )
                .values(consumed_at=now)
            ),
        ).rowcount
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="registration.email_changed",
            resource_type="registration",
            resource_id=registration_id,
            event_id=event_id,
            metadata={"sessions_revoked": revoked, "codes_voided": voided},
        )
        session.flush()
        return _view(registration)
