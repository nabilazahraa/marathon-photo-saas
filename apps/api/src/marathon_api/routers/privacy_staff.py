"""P4-004 staff privacy controls (organizer and admin).

Roster email correction (FR-AUT-06): a participant whose roster email is wrong gets no
access until an organizer owner or admin with roster rights for the event corrects it
here; an email is never changed on a bib alone and there is no participant recovery flow
(owner decision, 7 Dec 2026). The change voids the registration's open sign-in codes and
revokes its live sessions in the same transaction, and is audited without the email values.

Face settings (part 2): owners and admins turn an event's face indexing and selfie search
on or off. Turning indexing on records their attestation; turning it off revokes it, which
makes the event's face data due for deletion (migration 0019), and cannot be undone. All
writes go through marathon.set_event_face_features (migration 0026). Clearing an enrolled
face follows once selfie enrollment (P4-003 step 2) exists.

Registered in main.py by the P4-P6 shared contract; this task edits only this module.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import CursorResult, select, text, update
from sqlalchemy.orm import Session

from marathon_api import roster
from marathon_api.audit import MetadataValue, record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import Event, ParticipantChallenge, ParticipantSession, Registration
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import RegistrationView
from marathon_api.schemas_privacy_staff import (
    FaceSettingsChange,
    FaceSettingsView,
    RegistrationEmailChange,
)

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


# The attestation wording the organizer confirms (shown by the dashboard). A new wording
# gets a new version; an existing attestation keeps the version it was given under.
ATTESTATION_VERSION = "2026-12-07.1"
FACE_RETENTION = timedelta(days=90)

_FACE_STATE = text("""
SELECT e.status, e.starts_at, a.provider, a.face_collection_reference,
       a.face_indexing_enabled, a.face_search_enabled,
       a.collection_deletion_requested_at, a.collection_deleted_at,
       s.delete_after, s.due,
       (SELECT f.attested_at FROM marathon.event_face_attestations f
         WHERE (f.organization_id, f.event_id) = (e.organization_id, e.id)
           AND f.revoked_at IS NULL) AS attested_at,
       (SELECT f.attestation_version FROM marathon.event_face_attestations f
         WHERE (f.organization_id, f.event_id) = (e.organization_id, e.id)
           AND f.revoked_at IS NULL) AS attestation_version,
       EXISTS (SELECT 1 FROM marathon.event_face_attestations f
         WHERE (f.organization_id, f.event_id) = (e.organization_id, e.id)
           AND f.revoked_at IS NOT NULL) AS turned_off_before
FROM marathon.events e
LEFT JOIN marathon.event_ai_configs a
  ON (a.organization_id, a.event_id) = (e.organization_id, e.id)
LEFT JOIN LATERAL marathon.event_face_data_state(e.organization_id, e.id) s ON true
WHERE e.organization_id = :org AND e.id = :event
""")


def _face_view(session: Session, org: UUID, event_id: UUID) -> FaceSettingsView:
    row = session.execute(_FACE_STATE, {"org": org, "event": event_id}).mappings().one()
    real = row["provider"] in (None, "aws_rekognition")
    canonical = f"marathon-{org.hex}-{event_id.hex}"
    # The function refuses other collection names, and cannot fill in a missing name on an
    # existing row; the view must not offer either.
    usable = row["provider"] is None or (real and row["face_collection_reference"] == canonical)
    deletion = row["collection_deletion_requested_at"] is not None
    attested = row["attested_at"] is not None
    now = datetime.now(UTC)
    within_window = row["starts_at"] is None or row["starts_at"] + FACE_RETENTION > now
    can_turn_on = (
        usable
        and row["status"] != "archived"
        and not deletion
        and not (row["turned_off_before"] and not attested)
        and (not row["due"] if row["due"] is not None else within_window)
    )
    return FaceSettingsView.model_validate(
        {
            # On only under an active attestation, whatever an older row says.
            "indexingEnabled": bool(row["face_indexing_enabled"]) and real and attested,
            "searchEnabled": bool(row["face_search_enabled"]) and real and attested,
            "attested": attested,
            "attestedAt": row["attested_at"],
            "attestationVersion": row["attestation_version"],
            "turnedOffBefore": row["turned_off_before"],
            "deleteAfter": row["delete_after"] if real else None,
            "deletionRequested": deletion and real,
            "deletionConfirmed": row["collection_deleted_at"] is not None and real,
            "canTurnOn": can_turn_on,
            "currentAttestationVersion": ATTESTATION_VERSION,
        }
    )


@router.get("/organizer/events/{event_id}/face-settings", response_model=FaceSettingsView)
def get_face_settings(event_id: UUID, actor: StaffDep, context: ContextDep) -> FaceSettingsView:
    org, _ = event_scope(context, actor, event_id, "manage")
    # A read: tenant transaction with the membership rechecked, no write admission slot.
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "manage")
        return _face_view(session, org, event_id)


@router.put("/organizer/events/{event_id}/face-settings", response_model=FaceSettingsView)
def change_face_settings(
    event_id: UUID, body: FaceSettingsChange, actor: StaffDep, context: ContextDep
) -> FaceSettingsView:
    if body.search_enabled and not body.indexing_enabled:
        raise denied(422)
    org, _ = event_scope(context, actor, event_id, "manage")
    # Owner/admin only (event management rights), rechecked inside the transaction.
    with mapped_db_errors(), staff_transaction(context.db, actor, org) as (session, member):
        authorize_event(session, member, event_id, "manage")
        before = _face_view(session, org, event_id)
        attesting = body.indexing_enabled and not before.attested
        if attesting and body.attestation_version != ATTESTATION_VERSION:
            # The organizer must confirm the wording the server currently shows.
            raise denied(422)
        result = (
            session.execute(
                text(
                    "SELECT changed, attested, revoked FROM marathon.set_event_face_features("
                    ":event, :actor, :indexing, :search, :version)"
                ),
                {
                    "event": event_id,
                    "actor": actor.user_id,
                    "indexing": body.indexing_enabled,
                    "search": body.search_enabled,
                    "version": ATTESTATION_VERSION if attesting else None,
                },
            )
            .mappings()
            .one()
        )
        if result["changed"]:
            # What the function actually did under its lock, not the earlier read.
            metadata: dict[str, MetadataValue] = {
                "indexing_enabled": body.indexing_enabled,
                "search_enabled": body.search_enabled,
                "attested": bool(result["attested"]),
                "attestation_revoked": bool(result["revoked"]),
            }
            if result["attested"]:
                metadata["attestation_version"] = ATTESTATION_VERSION
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="event.face_settings_changed",
                resource_type="event",
                resource_id=event_id,
                event_id=event_id,
                metadata=metadata,
            )
            session.flush()
        return _face_view(session, org, event_id)
