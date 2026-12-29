"""P4-004 staff privacy controls (organizer and admin).

Roster email correction (FR-AUT-06): a participant whose roster email is wrong gets no
access until an organizer owner or admin with roster rights for the event corrects it
here; an email is never changed on a bib alone and there is no participant recovery flow
(owner decision, 7 Dec 2026). The change voids the registration's open sign-in codes and
revokes its live sessions in the same transaction, and is audited without the email values.

Face settings (part 2): owners and admins turn an event's face indexing and selfie search
on or off. Turning indexing on records their attestation; turning it off revokes it, which
makes the event's face data due for deletion (migration 0019), and cannot be undone. All
writes go through marathon.set_event_face_features (migration 0027).

Enrolled faces (part 3): owners and admins clear a registration's enrolled face on the
runner's request (consent and earlier matches stay), and a roster email correction clears it
too and withdraws the registration's face consents, because the face may belong to the wrong
person. Each cleared enrollment is recorded by marathon.record_face_enrollment_clearances
(migration 0028); selfie enrollment accepts a new face only after such a record. The worker's
retention sweep deletes the face from the provider.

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
    FaceEnrollmentClearedView,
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
        # Lock order: runner's consent lock, then the event's bib lock, then the registration,
        # the order the participant consent, enrollment and search paths and the worker's
        # match writer use. A future registration status edit must take the runner lock
        # first too: the 0012 inactive-registration trigger takes it after the row lock.
        lock_runner(session, org, event_id, registration_id)
        lock_bib_event(session, org, event_id)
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
        # P4-010: one email, one runner; runners sign in with their email alone.
        if session.scalar(
            select(Registration.id)
            .where(
                Registration.organization_id == org,
                Registration.event_id == event_id,
                Registration.email_normalized == email,
                Registration.status != "deleted",
                Registration.id != registration_id,
            )
            .limit(1)
        ):
            raise denied(409)
        registration.email_normalized = email
        registration.updated_at = datetime.now(UTC)
        apply_email_change(session, org, event_id, registration_id, actor.user_id)
        session.flush()
        return _view(registration)


def apply_email_change(
    session: Session,
    org: UUID,
    event_id: UUID,
    registration_id: UUID,
    actor_user_id: UUID,
    source: str | None = None,
) -> None:
    """What a registration email change must do, in the caller's transaction (P4-004).

    The caller has changed the email and holds, in this order, the runner's consent lock,
    the event's bib lock and the registration row. Open sign-in codes are voided, live
    sessions revoked, the enrolled face, face consents and face searches cleared (the face
    may be the wrong person's), and the change audited without email values. A roster
    import that changes an email (P4-009) calls this for each such registration."""
    now = datetime.now(UTC)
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
    faces = _clear_faces(session, org, event_id, registration_id, actor_user_id, "email_change")
    metadata: dict[str, MetadataValue] = {
        "sessions_revoked": revoked,
        "codes_voided": voided,
        **faces,
    }
    if source is not None:
        metadata["source"] = source
    record_audit(
        session,
        organization_id=org,
        actor_user_id=actor_user_id,
        action="registration.email_changed",
        resource_type="registration",
        resource_id=registration_id,
        event_id=event_id,
        metadata=metadata,
        # marathon.photo_downloadable (0038) compares this with the runner's consents. The
        # caller holds the consent lock, so every earlier consent is committed and older.
        clock_time=True,
    )


_LOCK_RUNNER = text("SELECT marathon.lock_runner_consent(:o, :e, :r)")
# Same key as 0012's lock_bib_event (as routers/matches.py takes it).
_LOCK_BIB_EVENT = text("""SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
    'bib-event:'||CAST(:o AS text)||':'||CAST(:e AS text),0))""")

# The latest face consent of each kind, withdrawn where it is a grant. The withdrawal
# trigger (0012) would also revoke the enrollment and reject open searches; this runs after
# those steps, so the audit counts what this request did. Earlier face matches are hidden
# by the trigger's revision rules, not deleted.
_WITHDRAW_FACE_CONSENTS = text("""
INSERT INTO marathon.participant_consent_events
  (organization_id, event_id, registration_id, consent_kind, action, policy_version)
SELECT c.organization_id, c.event_id, c.registration_id, c.consent_kind, 'withdrawn',
       c.policy_version
FROM (SELECT DISTINCT ON (consent_kind) organization_id, event_id, registration_id,
        consent_kind, action, policy_version
      FROM marathon.participant_consent_events
      WHERE organization_id = :o AND event_id = :e AND registration_id = :r
        AND consent_kind IN ('face_enrollment', 'face_search')
      ORDER BY consent_kind, consent_version DESC) c
WHERE c.action = 'granted'
""")
_STOP_SEARCHES = text("""
UPDATE marathon.face_search_requests
SET status = 'rejected', processed_at = GREATEST(clock_timestamp(), requested_at)
WHERE organization_id = :o AND event_id = :e AND registration_id = :r
  AND status IN ('authorized', 'processing')
""")
# Same transitions as the v0.2 withdrawal trigger: a face held by the provider goes to
# deletion_pending, which the worker's retention sweep deletes; one never indexed is revoked.
_REVOKE_ENROLLMENTS = text("""
UPDATE marathon.face_enrollments
SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                  ELSE 'deletion_pending' END,
    revoked_at = COALESCE(revoked_at, clock_timestamp()),
    provider_deletion_requested_at = CASE WHEN provider_face_reference IS NULL
      THEN provider_deletion_requested_at
      ELSE COALESCE(provider_deletion_requested_at, clock_timestamp()) END
WHERE organization_id = :o AND event_id = :e AND registration_id = :r
  AND status IN ('pending', 'active')
""")
# The only writer of clearances (0028 definer; checks the actor is an active owner/admin).
_RECORD_CLEARANCES = text(
    "SELECT marathon.record_face_enrollment_clearances(:e, :r, :actor, :reason)"
)


def lock_runner(session: Session, org: UUID, event_id: UUID, registration_id: UUID) -> None:
    session.execute(_LOCK_RUNNER, {"o": org, "e": event_id, "r": registration_id})


def lock_bib_event(session: Session, org: UUID, event_id: UUID) -> None:
    session.execute(_LOCK_BIB_EVENT, {"o": org, "e": event_id})


def _count(session: Session, statement: Any, params: dict[str, object]) -> int:
    return int(cast(CursorResult[Any], session.execute(statement, params)).rowcount)


def _clear_faces(
    session: Session,
    org: UUID,
    event_id: UUID,
    registration_id: UUID,
    actor_user_id: UUID,
    reason: str,
) -> dict[str, MetadataValue]:
    """Take the registration's enrolled face out of service and record the clearance.

    The caller holds the runner's consent lock, so an enrollment or search in flight
    finishes first. An email change also withdraws the face consents; a staff request
    keeps them and the matches already found (owner decision, 8 Dec 2026).
    """
    params: dict[str, object] = {"o": org, "e": event_id, "r": registration_id}
    stopped = _count(session, _STOP_SEARCHES, params)
    revoked = _count(session, _REVOKE_ENROLLMENTS, params)
    withdrawn = 0
    if reason == "email_change":
        withdrawn = _count(session, _WITHDRAW_FACE_CONSENTS, params)
    cleared = int(
        session.scalar(_RECORD_CLEARANCES, {**params, "reason": reason, "actor": actor_user_id})
        or 0
    )
    return {
        "face_consents_withdrawn": withdrawn,
        "face_searches_stopped": stopped,
        "faces_revoked": revoked,
        "faces_cleared": cleared,
    }


@router.post(
    "/organizer/events/{event_id}/registrations/{registration_id}/face-enrollment/clear",
    response_model=FaceEnrollmentClearedView,
)
def clear_face_enrollment(
    event_id: UUID, registration_id: UUID, actor: StaffDep, context: ContextDep
) -> FaceEnrollmentClearedView:
    """Clear a registration's enrolled face on the runner's request, so they can enrol again.

    Owners and admins of the event (event management rights). The runner's face consent
    and the photos already found by face stay. Repeating it changes nothing and is not
    audited again.
    """
    org, _ = event_scope(context, actor, event_id, "manage")
    with mapped_db_errors(), staff_transaction(context.db, actor, org) as (session, member):
        authorize_event(session, member, event_id, "manage")
        lock_runner(session, org, event_id, registration_id)
        found = session.scalar(
            select(Registration.id)
            .where(
                Registration.organization_id == org,
                Registration.event_id == event_id,
                Registration.id == registration_id,
            )
            .with_for_update(key_share=True)
        )
        if found is None:
            raise denied(404)
        faces = _clear_faces(
            session, org, event_id, registration_id, actor.user_id, "staff_request"
        )
        if faces["faces_cleared"] or faces["faces_revoked"] or faces["face_searches_stopped"]:
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="registration.face_enrollment_cleared",
                resource_type="registration",
                resource_id=registration_id,
                event_id=event_id,
                metadata=faces,
            )
        return FaceEnrollmentClearedView.model_validate(
            {
                "facesCleared": faces["faces_cleared"],
                "searchesStopped": faces["face_searches_stopped"],
            }
        )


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
