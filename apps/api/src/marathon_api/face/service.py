"""Consent, selfie enrollment and face search for the signed-in participant.

Every call is scoped to the live participant session (organization, event, registration
from the signed locator and live session row); nothing here reads a client identity
field, and a match never signs anyone in or widens a session. Provider calls happen only
after the consent, enrollment, session and event checks, inside a transaction that holds
the runner's consent lock (so a withdrawal waits for the call to finish) and the event
face lock in shared mode (so a deletion request cannot interleave). The v0.2 triggers
re-check consent, enrollment, session and event settings on every write.

Face ids, similarity values and the selfie never appear in logs, errors or responses.
"""

import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from marathon_api.errors import denied
from marathon_api.face.settings import FaceSettings
from marathon_api.models import ParticipantSession
from marathon_api.worker.face_provider import (
    FaceProviderError,
    SelfieProvider,
    SelfieRejected,
    collection_id,
)

log = logging.getLogger("marathon.face_search")

ConsentKind = Literal["face_enrollment", "face_search"]
Reason = Literal[
    "face_search_unavailable",
    "consent_required",
    "policy_version_mismatch",
    "already_enrolled",
    "enrollment_required",
    "selfie_face_required",
    "rate_limited",
    "search_rejected",
    "provider_unavailable",
]
STALE_PENDING_SECONDS = 120


class FaceRefused(Exception):
    """A refusal the participant page can explain; the body carries a fixed reason."""

    def __init__(self, reason: Reason, status: int = 409):
        super().__init__(reason)
        self.reason: Reason = reason
        self.status = status


Tenant = Callable[[], AbstractContextManager[Session]]


def _trigger_refusal(exc: BaseException) -> bool:
    """A v0.2 guard refusal (plain RAISE EXCEPTION, SQLSTATE P0001)."""
    return isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) == "P0001"


def _params(scope: ParticipantSession) -> dict[str, UUID]:
    return {"o": scope.organization_id, "e": scope.event_id, "r": scope.registration_id}


def lock_runner(session: Session, scope: ParticipantSession) -> None:
    """The v0.2 consent lock: grant, withdrawal, enrollment and search serialize on it."""
    session.execute(text("SELECT marathon.lock_runner_consent(:o,:e,:r)"), _params(scope))


def lock_event_shared(session: Session, scope: ParticipantSession) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock_shared(marathon.face_event_lock_key(:o,:e))"),
        _params(scope),
    )


def provider_timeouts(session: Session) -> None:
    """Bounded waits; the provider call itself is bounded by the client timeouts."""
    session.execute(
        text(
            "SELECT pg_catalog.set_config('lock_timeout','3000ms',true), "
            "pg_catalog.set_config('statement_timeout','5000ms',true), "
            "pg_catalog.set_config('idle_in_transaction_session_timeout','30000ms',true)"
        )
    )


_GATE = """SELECT a.face_collection_reference FROM marathon.event_ai_configs a
    CROSS JOIN LATERAL marathon.event_face_data_state(a.organization_id, a.event_id) s
    WHERE a.organization_id=:o AND a.event_id=:e AND a.provider='aws_rekognition'
      AND a.face_collection_reference=:collection
      AND a.face_indexing_enabled AND a.face_search_enabled
      AND a.collection_deletion_requested_at IS NULL AND a.collection_deleted_at IS NULL
      AND s.attested AND NOT s.due"""


def search_collection(session: Session, scope: ParticipantSession) -> str | None:
    """The event's own collection when face search is open for it, else None."""
    collection = collection_id(scope.organization_id, scope.event_id)
    found = session.scalar(text(_GATE), {**_params(scope), "collection": collection})
    return collection if found == collection else None


_LATEST = """SELECT id, action, policy_version, recorded_at, expires_at
    FROM marathon.participant_consent_events
    WHERE organization_id=:o AND event_id=:e AND registration_id=:r AND consent_kind=:kind
    ORDER BY consent_version DESC LIMIT 1"""


def latest_consent(
    session: Session, scope: ParticipantSession, kind: ConsentKind
) -> RowMapping | None:
    return session.execute(text(_LATEST), {**_params(scope), "kind": kind}).mappings().first()


def current_grant(
    session: Session, scope: ParticipantSession, kind: ConsentKind, now: datetime
) -> UUID | None:
    row = latest_consent(session, scope, kind)
    if row is None or row["action"] != "granted":
        return None
    if row["expires_at"] is not None and row["expires_at"] <= now:
        return None
    return UUID(str(row["id"]))


def db_now(session: Session) -> datetime:
    value = session.scalar(text("SELECT clock_timestamp()"))
    assert isinstance(value, datetime)
    return value


# ---------------------------------------------------------------------------------------
# Consents


def record_consent(
    session: Session,
    scope: ParticipantSession,
    settings: FaceSettings,
    kind: ConsentKind,
    action: Literal["granted", "withdrawn"],
    policy_version: str,
) -> None:
    """Append to the consent ledger. Withdrawal is always accepted; the v0.2 trigger
    revokes enrollment, rejects open searches and face matches in the same transaction."""
    if action == "granted" and policy_version != settings.consent_policy_version:
        raise FaceRefused("policy_version_mismatch")
    lock_runner(session, scope)
    # The session was checked before the lock; a roster email change holding the lock may
    # have revoked it since, and a grant must not pass to the corrected runner (P4-004
    # part 3 security review M1).
    still_live = session.scalar(
        text("""SELECT 1 FROM marathon.participant_sessions
            WHERE organization_id=:o AND event_id=:e AND registration_id=:r AND id=:s
              AND revoked_at IS NULL AND expires_at > clock_timestamp()"""),
        {**_params(scope), "s": scope.id},
    )
    if still_live is None:
        raise denied(401)
    session.execute(
        text("""INSERT INTO marathon.participant_consent_events
            (organization_id, event_id, registration_id, consent_kind, action, policy_version)
            VALUES (:o, :e, :r, :kind, :action, :version)"""),
        {
            **_params(scope),
            "kind": kind,
            "action": action,
            "version": settings.consent_policy_version if action == "granted" else policy_version,
        },
    )


# ---------------------------------------------------------------------------------------
# Enrollment


@dataclass(frozen=True)
class PendingEnrollment:
    enrollment_id: UUID
    collection: str


# cleared: staff recorded a clearance for this enrollment (P4-004 part 3, migration 0028).
_ENROLLMENTS = """SELECT id, status, created_at,
      EXISTS (SELECT 1 FROM marathon.face_enrollment_clearances k
        WHERE (k.organization_id, k.event_id, k.face_enrollment_id)
            = (face_enrollments.organization_id, face_enrollments.event_id,
               face_enrollments.id)) AS cleared
    FROM marathon.face_enrollments
    WHERE organization_id=:o AND event_id=:e AND registration_id=:r
    ORDER BY created_at DESC, id FOR UPDATE"""
_ENROLLMENTS_READ = _ENROLLMENTS.removesuffix(" FOR UPDATE")


def enrollment_status(session: Session, scope: ParticipantSession) -> str:
    """The latest non-failed enrollment's status, or "none" when the runner may enrol:
    no enrollment yet, the latest one is out of service and staff cleared it (P4-004
    part 3), or it is a stale pending attempt; the same rules as _enrollment_refusals."""
    row = session.execute(
        text("""SELECT status, created_at,
              EXISTS (SELECT 1 FROM marathon.face_enrollment_clearances k
                WHERE (k.organization_id, k.event_id, k.face_enrollment_id)
                    = (f.organization_id, f.event_id, f.id)) AS cleared
            FROM marathon.face_enrollments f
            WHERE organization_id=:o AND event_id=:e AND registration_id=:r
              AND status <> 'failed' ORDER BY created_at DESC, id LIMIT 1"""),
        _params(scope),
    ).first()
    if row is None:
        return "none"
    status, created_at, cleared = str(row[0]), row[1], row[2]
    if cleared and status in ("revoked", "deletion_pending", "deleted"):
        return "none"
    if status == "pending" and (db_now(session) - created_at).total_seconds() > (
        STALE_PENDING_SECONDS
    ):
        # An attempt that never finished (process ended mid-call): begin_enrollment counts
        # it as failed and accepts a new one, so the page offers the form again.
        return "none"
    return status


def precheck_enrollment(
    session: Session, scope: ParticipantSession, settings: FaceSettings
) -> None:
    """Read-only refusals checked before the selfie is decoded (no lock, no write).

    begin_enrollment repeats every check under the runner lock; this only keeps unentitled
    or rate-limited callers from spending image-decoding memory.
    """
    if search_collection(session, scope) is None:
        raise FaceRefused("face_search_unavailable", 503)
    now = db_now(session)
    if current_grant(session, scope, "face_enrollment", now) is None:
        raise FaceRefused("consent_required")
    rows = session.execute(text(_ENROLLMENTS_READ), _params(scope)).mappings().all()
    _enrollment_refusals(rows, now, settings, mark_stale=None)


def _enrollment_refusals(
    rows: Sequence[RowMapping],
    now: datetime,
    settings: FaceSettings,
    mark_stale: Callable[[UUID], None] | None,
) -> None:
    recent = 0
    for row in rows:
        age = (now - row["created_at"]).total_seconds()
        if row["status"] == "pending" and age > STALE_PENDING_SECONDS:
            if mark_stale is not None:
                # An attempt that never finished (process ended mid-call) counts as failed.
                mark_stale(row["id"])
        elif row["status"] != "failed" and not (
            row["cleared"] and row["status"] in ("revoked", "deletion_pending", "deleted")
        ):
            # One enrolled face per registration; only a staff clearance lets a runner
            # replace it. A pending or active face is never treated as cleared.
            raise FaceRefused("already_enrolled")
        if age < 3600:
            recent += 1
    if recent >= settings.enrollments_per_hour:
        raise FaceRefused("rate_limited", 429)


def begin_enrollment(
    session: Session, scope: ParticipantSession, settings: FaceSettings
) -> PendingEnrollment:
    """Record a pending enrollment before the provider call (committed by the caller)."""
    lock_runner(session, scope)
    collection = search_collection(session, scope)
    if collection is None:
        raise FaceRefused("face_search_unavailable", 503)
    now = db_now(session)
    grant = current_grant(session, scope, "face_enrollment", now)
    if grant is None:
        raise FaceRefused("consent_required")
    rows = session.execute(text(_ENROLLMENTS), _params(scope)).mappings().all()

    def mark_stale(enrollment_id: UUID) -> None:
        session.execute(
            text("""UPDATE marathon.face_enrollments SET status='failed'
                WHERE organization_id=:o AND event_id=:e AND id=:id"""),
            {**_params(scope), "id": enrollment_id},
        )

    _enrollment_refusals(rows, now, settings, mark_stale)
    enrollment_id = uuid4()
    session.execute(
        text("""INSERT INTO marathon.face_enrollments
            (id, organization_id, event_id, registration_id, consent_event_id, binding_method,
             status, source_image_deleted_at)
            VALUES (:id, :o, :e, :r, :grant, 'verified_selfie', 'pending', clock_timestamp())"""),
        {**_params(scope), "id": enrollment_id, "grant": grant},
    )
    return PendingEnrollment(enrollment_id, collection)


def complete_enrollment(
    session: Session,
    scope: ParticipantSession,
    pending: PendingEnrollment,
    image: bytes,
    provider: SelfieProvider,
) -> str:
    """Index the selfie and activate the enrollment in one transaction.

    Returns the provider face id so the caller can delete it if the commit fails.
    """
    provider_timeouts(session)
    lock_event_shared(session, scope)
    lock_runner(session, scope)
    still = session.scalar(
        text("""SELECT status FROM marathon.face_enrollments
            WHERE organization_id=:o AND event_id=:e AND registration_id=:r AND id=:id
            FOR UPDATE"""),
        {**_params(scope), "id": pending.enrollment_id},
    )
    if still != "pending" or search_collection(session, scope) != pending.collection:
        raise FaceRefused("face_search_unavailable", 503)
    if current_grant(session, scope, "face_enrollment", db_now(session)) is None:
        raise FaceRefused("consent_required")
    face_id = provider.index_selfie(
        pending.collection, image, f"enrollment-{pending.enrollment_id.hex}"
    )
    try:
        session.execute(
            text("""UPDATE marathon.face_enrollments
                SET status='active', provider_face_reference=:face
                WHERE organization_id=:o AND event_id=:e AND id=:id AND status='pending'"""),
            {**_params(scope), "id": pending.enrollment_id, "face": face_id},
        )
    except BaseException:
        _delete_quietly(provider, pending.collection, face_id)
        raise
    return face_id


def fail_enrollment(session: Session, keys: dict[str, UUID], enrollment_id: UUID) -> None:
    """Record a failed attempt; keys come from the live session that began it."""
    session.execute(
        text("""UPDATE marathon.face_enrollments SET status='failed'
            WHERE organization_id=:o AND event_id=:e AND id=:id AND status='pending'"""),
        {**keys, "id": enrollment_id},
    )


def _delete_quietly(provider: SelfieProvider, collection: str, face_id: str) -> None:
    try:
        provider.delete_faces(collection, (face_id,))
    except Exception:
        # Fixed code only; the collection deletion at the event deadline is the backstop.
        log.warning("face_enrollment_compensation_failed")


def compensate(provider: SelfieProvider, collection: str, face_id: str | None) -> None:
    if face_id is not None:
        _delete_quietly(provider, collection, face_id)


def enroll(
    tenant: Tenant,
    scope_of: Callable[[Session], ParticipantSession],
    settings: FaceSettings,
    image: bytes,
    provider: SelfieProvider,
) -> None:
    """Pending row (committed), provider call and activation, or a recorded failure."""
    with tenant() as session:
        scope = scope_of(session)
        keys = _params(scope)
        pending = begin_enrollment(session, scope, settings)
    face_id: str | None = None
    try:
        with tenant() as session:
            scope = scope_of(session)
            face_id = complete_enrollment(session, scope, pending, image, provider)
    except BaseException as exc:
        compensate(provider, pending.collection, face_id)
        with tenant() as session:
            fail_enrollment(session, keys, pending.enrollment_id)
        if isinstance(exc, SelfieRejected):
            raise FaceRefused("selfie_face_required", 422) from None
        if isinstance(exc, FaceProviderError):
            raise FaceRefused("provider_unavailable", 503) from None
        if _trigger_refusal(exc):
            raise FaceRefused("consent_required") from None
        raise


# ---------------------------------------------------------------------------------------
# Search


@dataclass(frozen=True)
class SearchResult:
    search_id: UUID
    status: str
    match_count: int
    photo_ids: tuple[UUID, ...]


def begin_search(session: Session, scope: ParticipantSession, settings: FaceSettings) -> UUID:
    """Record the search request before any provider call (committed by the caller)."""
    lock_runner(session, scope)
    if settings.match_threshold is None or search_collection(session, scope) is None:
        raise FaceRefused("face_search_unavailable", 503)
    now = db_now(session)
    grant = current_grant(session, scope, "face_search", now)
    if grant is None:
        raise FaceRefused("consent_required")
    enrollment = session.scalar(
        text("""SELECT id FROM marathon.face_enrollments
            WHERE organization_id=:o AND event_id=:e AND registration_id=:r
              AND status='active' AND revoked_at IS NULL"""),
        _params(scope),
    )
    if enrollment is None:
        raise FaceRefused("enrollment_required")
    recent = session.scalar(
        text("""SELECT count(*) FROM marathon.face_search_requests
            WHERE organization_id=:o AND event_id=:e AND registration_id=:r
              AND requested_at > clock_timestamp() - interval '1 hour'"""),
        _params(scope),
    )
    if int(recent or 0) >= settings.searches_per_hour:
        raise FaceRefused("rate_limited", 429)
    search_id = uuid4()
    session.execute(
        text("""INSERT INTO marathon.face_search_requests
            (id, organization_id, event_id, registration_id, participant_session_id,
             face_enrollment_id, consent_event_id, status, match_threshold)
            VALUES (:id, :o, :e, :r, :session, :enrollment, :grant, 'authorized', :threshold)"""),
        {
            **_params(scope),
            "id": search_id,
            "session": scope.id,
            "enrollment": enrollment,
            "grant": grant,
            "threshold": settings.match_threshold,
        },
    )
    return search_id


def run_search(
    session: Session, scope: ParticipantSession, search_id: UUID, provider: SelfieProvider
) -> SearchResult:
    provider_timeouts(session)
    lock_event_shared(session, scope)
    lock_runner(session, scope)
    request = (
        session.execute(
            text("""SELECT q.status, q.match_threshold, e.provider_face_reference
                FROM marathon.face_search_requests q
                JOIN marathon.face_enrollments e ON (e.organization_id, e.event_id,
                  e.registration_id, e.id) = (q.organization_id, q.event_id,
                  q.registration_id, q.face_enrollment_id)
                WHERE q.organization_id=:o AND q.event_id=:e AND q.registration_id=:r
                  AND q.id=:id FOR UPDATE OF q"""),
            {**_params(scope), "id": search_id},
        )
        .mappings()
        .first()
    )
    collection = search_collection(session, scope)
    if (
        request is None
        or request["status"] != "authorized"
        or request["provider_face_reference"] is None
        or collection is None
    ):
        raise FaceRefused("search_rejected")
    # The v0.2 guard re-checks consent, enrollment, session and event settings here.
    session.execute(
        text("""UPDATE marathon.face_search_requests SET status='processing'
            WHERE organization_id=:o AND event_id=:e AND id=:id"""),
        {**_params(scope), "id": search_id},
    )
    threshold = Decimal(request["match_threshold"])
    matches = provider.search_faces(collection, str(request["provider_face_reference"]), threshold)
    # Weak matches are dropped and never stored; the database refuses them as well.
    faces = {m.face_id: m.similarity for m in matches if m.similarity >= threshold}
    found = (
        session.execute(
            text("""SELECT id, provider_face_reference FROM marathon.detected_faces
                WHERE organization_id=:o AND event_id=:e
                  AND provider_face_reference = ANY(:refs)
                  AND provider_deletion_requested_at IS NULL AND provider_deleted_at IS NULL"""),
            {**_params(scope), "refs": list(faces)},
        )
        .mappings()
        .all()
        if faces
        else []
    )
    matched: set[UUID] = set()
    for row in found:
        # Below-threshold evidence is refused by the database as well (0026).
        session.execute(
            text("SELECT marathon.contribute_face_search_match(:id, :face, :similarity)"),
            {
                "id": search_id,
                "face": row["id"],
                "similarity": faces[row["provider_face_reference"]],
            },
        )
        matched.add(row["id"])
    photo_ids = (
        tuple(
            UUID(str(p))
            for p in session.scalars(
                text("""SELECT DISTINCT d.photo_id FROM marathon.detected_faces d
                JOIN marathon.photos p ON (p.organization_id, p.event_id, p.id)
                  = (d.organization_id, d.event_id, d.photo_id)
                WHERE d.organization_id=:o AND d.event_id=:e AND d.id = ANY(:faces)
                  AND p.publication_status='published'
                  AND marathon.photo_purchasable(:o, :e, :r, d.photo_id)
                ORDER BY d.photo_id"""),
                {**_params(scope), "faces": list(matched)},
            )
        )
        if matched
        else ()
    )
    # Count only what the participant can see, so the count reveals nothing more.
    count = len(photo_ids)
    session.execute(
        text("""UPDATE marathon.face_search_requests
            SET status='completed', processed_at=GREATEST(clock_timestamp(), requested_at),
                result_count=:count
            WHERE organization_id=:o AND event_id=:e AND id=:id"""),
        {**_params(scope), "id": search_id, "count": count},
    )
    return SearchResult(search_id, "completed", count, photo_ids)


def fail_search(session: Session, keys: dict[str, UUID], search_id: UUID) -> None:
    """Record a failed search; keys come from the live session that began it."""
    session.execute(
        text("""UPDATE marathon.face_search_requests
            SET status='failed', processed_at=GREATEST(clock_timestamp(), requested_at)
            WHERE organization_id=:o AND event_id=:e AND id=:id
              AND status IN ('authorized','processing')"""),
        {**keys, "id": search_id},
    )


def search(
    tenant: Tenant,
    scope_of: Callable[[Session], ParticipantSession],
    settings: FaceSettings,
    provider: SelfieProvider,
) -> SearchResult:
    with tenant() as session:
        scope = scope_of(session)
        keys = _params(scope)
        search_id = begin_search(session, scope, settings)
    try:
        with tenant() as session:
            return run_search(session, scope_of(session), search_id, provider)
    except BaseException as exc:
        with tenant() as session:
            fail_search(session, keys, search_id)
        if isinstance(exc, FaceProviderError):
            raise FaceRefused("provider_unavailable", 503) from None
        if _trigger_refusal(exc):
            raise FaceRefused("search_rejected") from None
        raise


def search_status(session: Session, scope: ParticipantSession, search_id: UUID) -> RowMapping:
    row = (
        session.execute(
            text("""SELECT id, status, result_count, requested_at, processed_at
                FROM marathon.face_search_requests
                WHERE organization_id=:o AND event_id=:e AND registration_id=:r AND id=:id"""),
            {**_params(scope), "id": search_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise FaceRefused("search_rejected", 404)
    return row
