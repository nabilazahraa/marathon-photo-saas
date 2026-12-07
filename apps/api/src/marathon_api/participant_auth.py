"""Participant sign-in with an emailed one-time code (P4-001, owner decision 7 Dec 2026).

A participant names an event, a bib and an email. When they match an active registration
of a published event, a 6-digit code is created and queued for that registration's email.
The caller always receives a signed challenge handle, so a matched and an unmatched
request look the same from outside; the code is then submitted with that handle only.

The handle carries only the event and challenge ids and a 32-byte secret under its own
HMAC key, in a format distinct from the session locator, so neither can stand in for the
other. It names no organization: on submit the server resolves the tenant from the event
again (migration 0018), so tenant context never comes from client-held data.

Storage and secrets:
- The code is stored only as HMAC(code key, challenge id || handle secret || code) in
  participant_auth_challenges.token_hash. Without the server key a database copy cannot
  be brute-forced offline, and a code is bound to the one challenge it was issued for.
- Keys are derived from the locator signing keys with a per-purpose label, so no new
  secret is needed and a key rotation (new kid) also rotates these keys.
- Emails, codes, bibs and handles never appear in logs, errors or audit metadata.

Limits (fixed windows; counters named below):
- per source and per email address: participant_auth_rate_limits (migration 0018);
- per registration: the registration's own challenge rows (codes sent per hour and failed
  attempts across challenges), read under tenant context with the registration locked;
- per challenge: failed_attempt_count, 5 wrong codes lock that challenge.
"""

import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.database import Database
from marathon_api.errors import denied
from marathon_api.models import Event, ParticipantChallenge, ParticipantSession, Registration
from marathon_api.participant import Credentials, decode, encode

CODE_TTL = timedelta(minutes=10)
CODE_ATTEMPTS = 5
SESSION_TTL = timedelta(hours=2)
REGISTRATION_CODES_PER_HOUR = 5
REGISTRATION_FAILURE_WINDOW = timedelta(minutes=30)
REGISTRATION_FAILURE_LIMIT = 10
# Growing waits (owner decision 7 Dec 2026): from the BACKOFF_START-th failed code in a day,
# sign-in for the registration pauses after its latest failed code for BACKOFF_BASE,
# doubling for every BACKOFF_STEP further failures, up to BACKOFF_MAX. Attempts refused
# during a pause are not counted, so each pause admits one counted guess: about 27 wrong
# codes in the first day and about 20 a day after that (old failures leave the 24-hour
# window, so waits shrink again). A runner is never paused longer
# than BACKOFF_MAX after the last wrong code.
BACKOFF_WINDOW = timedelta(hours=24)
BACKOFF_START = 10
BACKOFF_STEP = 5
BACKOFF_BASE = timedelta(minutes=30)
BACKOFF_MAX = timedelta(hours=4)
EMAIL_REQUESTS_PER_HOUR = 10
SOURCE_REQUESTS_PER_HOUR = 30
SOURCE_ATTEMPTS_PER_WINDOW = 30
SOURCE_ATTEMPT_WINDOW_SECONDS = 900
KEY_LABEL = b"marathon/participant-auth/v1/"
HANDLE_VERSION = "h1"
MAX_HANDLE_LENGTH = 512


def backoff_wait(failures: int) -> timedelta:
    """The pause after the latest failed code, given the day's failed-code count."""
    if failures < BACKOFF_START:
        return timedelta(0)
    steps = min((failures - BACKOFF_START) // BACKOFF_STEP, 8)
    wait: timedelta = BACKOFF_BASE * (1 << steps)
    return min(wait, BACKOFF_MAX)


def normalize_email(value: str) -> str:
    return value.strip().lower()


@dataclass(frozen=True)
class OutgoingCode:
    """A code waiting to be emailed after the response. Never logged or rendered."""

    to: str = field(repr=False)
    code: str = field(repr=False)
    event_name: str = field(repr=False)

    def subject(self) -> str:
        return "Your sign-in code"

    def text_body(self) -> str:
        minutes = int(CODE_TTL.total_seconds() // 60)
        return (
            f"Your sign-in code for {self.event_name} is {self.code}.\n\n"
            f"It expires in {minutes} minutes and works once. If you did not ask for it, "
            "you can ignore this email.\n"
        )


@dataclass(frozen=True)
class Handle:
    kid: str
    event_id: UUID
    challenge_id: UUID
    secret: bytes = field(repr=False)


@dataclass(frozen=True)
class CodeRequestResult:
    handle: str = field(repr=False)
    outgoing: OutgoingCode | None = field(repr=False)


class ParticipantAuth:
    def __init__(self, db: Database, credentials: Credentials):
        self.db = db
        self.credentials = credentials

    # Keys -------------------------------------------------------------------------------
    def _key(self, kid: str, purpose: bytes) -> bytes:
        return hmac.digest(self.credentials.keys[kid], KEY_LABEL + purpose, "sha256")

    def _buckets(self, kind: bytes, value: str) -> list[bytes]:
        """One bucket per configured key, so rotating the active key does not reset any
        counter while the previous key is still configured."""
        message = kind + b"\x00" + value.encode()
        return [
            hmac.digest(self._key(kid, b"rate"), message, "sha256")
            for kid in sorted(self.credentials.keys)
        ]

    def _email_verifier(self, kid: str, email_normalized: str) -> bytes:
        return hmac.digest(self._key(kid, b"email"), email_normalized.encode(), "sha256")

    def _code_hash(self, handle: Handle, code: str) -> bytes:
        message = handle.challenge_id.bytes + handle.secret + code.encode()
        return hmac.digest(self._key(handle.kid, b"code"), message, "sha256")

    # Handles ----------------------------------------------------------------------------
    def _new_handle(self, event_id: UUID) -> Handle:
        return Handle(self.credentials.kid, event_id, uuid4(), secrets.token_bytes(32))

    def _handle_signature(self, kid: str, fields: list[str]) -> bytes:
        return hmac.digest(self._key(kid, b"handle"), "|".join(fields).encode(), "sha256")

    def encode_handle(self, handle: Handle) -> str:
        payload = json.dumps(
            [str(handle.event_id), str(handle.challenge_id)], separators=(",", ":")
        ).encode()
        fields = [HANDLE_VERSION, handle.kid, encode(payload), encode(handle.secret)]
        return ".".join([*fields, encode(self._handle_signature(handle.kid, fields))])

    def decode_handle(self, value: str) -> Handle:
        try:
            if len(value) > MAX_HANDLE_LENGTH:
                raise ValueError
            version, kid, payload, secret, signature = value.split(".")
            if version != HANDLE_VERSION or kid not in self.credentials.keys:
                raise ValueError
            expected = self._handle_signature(kid, [version, kid, payload, secret])
            if not hmac.compare_digest(expected, decode(signature)):
                raise ValueError
            event, challenge = json.loads(decode(payload))
            raw_secret = decode(secret)
            if len(raw_secret) != 32:
                raise ValueError
            return Handle(kid, UUID(event), UUID(challenge), raw_secret)
        except (ValueError, TypeError, KeyError):
            raise denied(401) from None

    # Shared helpers ---------------------------------------------------------------------
    def _hit(self, buckets: list[bytes], window_seconds: int, limit: int) -> bool:
        allowed = True
        with Session(self.db.app) as session, session.begin():
            for bucket in buckets:
                hit = session.scalar(
                    text("SELECT marathon.participant_auth_rate_hit(:b, :w, :l)"),
                    {"b": bucket, "w": window_seconds, "l": limit},
                )
                allowed = allowed and bool(hit)
        return allowed

    def _failures_since(
        self,
        session: Session,
        organization_id: UUID,
        event_id: UUID,
        registration_id: UUID,
        since: datetime,
    ) -> int:
        total = session.scalar(
            select(func.coalesce(func.sum(ParticipantChallenge.failed_attempt_count), 0)).where(
                ParticipantChallenge.organization_id == organization_id,
                ParticipantChallenge.event_id == event_id,
                ParticipantChallenge.registration_id == registration_id,
                ParticipantChallenge.purpose == "login",
                ParticipantChallenge.created_at > since,
            )
        )
        return int(total or 0)

    def _registration_locked(
        self,
        session: Session,
        organization_id: UUID,
        event_id: UUID,
        registration_id: UUID,
        now: datetime,
    ) -> bool:
        if (
            self._failures_since(
                session,
                organization_id,
                event_id,
                registration_id,
                now - REGISTRATION_FAILURE_WINDOW,
            )
            >= REGISTRATION_FAILURE_LIMIT
        ):
            return True
        failures = self._failures_since(
            session, organization_id, event_id, registration_id, now - BACKOFF_WINDOW
        )
        if failures < BACKOFF_START:
            return False
        return now < self._latest_failure(
            session, organization_id, event_id, registration_id, now - BACKOFF_WINDOW
        ) + backoff_wait(failures)

    def _latest_failure(
        self,
        session: Session,
        organization_id: UUID,
        event_id: UUID,
        registration_id: UUID,
        since: datetime,
    ) -> datetime:
        """When the newest challenge with a wrong code was issued (codes live 10 minutes,
        so this is within 10 minutes of the failure itself)."""
        latest = session.scalar(
            select(func.max(ParticipantChallenge.created_at)).where(
                ParticipantChallenge.organization_id == organization_id,
                ParticipantChallenge.event_id == event_id,
                ParticipantChallenge.registration_id == registration_id,
                ParticipantChallenge.purpose == "login",
                ParticipantChallenge.failed_attempt_count > 0,
                ParticipantChallenge.created_at > since,
            )
        )
        return latest if isinstance(latest, datetime) else since

    def _event_organization(self, event_id: UUID) -> UUID | None:
        with Session(self.db.app) as session, session.begin():
            found = session.scalar(
                text("SELECT marathon.participant_event_organization(:e)"), {"e": event_id}
            )
        return found if isinstance(found, UUID) else None

    # Request a code ---------------------------------------------------------------------
    def request_code(
        self, event_id: UUID, bib_number: str, registered_email: str, source: str
    ) -> CodeRequestResult:
        email = normalize_email(registered_email)
        bib = bib_number.strip()
        # Both counters are kept for every request, matched or not, so a 429 reveals
        # nothing about whether a registration exists.
        source_ok = self._hit(
            self._buckets(b"request-source", source), 3600, SOURCE_REQUESTS_PER_HOUR
        )
        email_ok = self._hit(self._buckets(b"request-email", email), 3600, EMAIL_REQUESTS_PER_HOUR)
        if not (source_ok and email_ok):
            raise denied(429)

        kid = self.credentials.kid
        supplied = self._email_verifier(kid, email)
        handle = self._new_handle(event_id)
        organization_id = self._event_organization(event_id)
        if organization_id is None:
            return CodeRequestResult(self.encode_handle(handle), None)

        with self.db.tenant(organization_id) as session:
            by_bib = select(Registration).where(
                Registration.organization_id == organization_id,
                Registration.event_id == event_id,
                Registration.bib_number == bib,
                Registration.status == "active",
            )
            registration = session.scalar(by_bib)
            # Compare keyed verifiers in constant time; an absent registration is compared
            # against a random value so both paths do the same work.
            stored = (
                self._email_verifier(kid, registration.email_normalized)
                if registration is not None
                else secrets.token_bytes(32)
            )
            matched = hmac.compare_digest(supplied, stored) and registration is not None
            now = datetime.now(UTC)
            handle_text = self.encode_handle(handle)
            if not matched or registration is None:
                return CodeRequestResult(handle_text, None)
            # Only a matching request locks the registration (so a bib alone cannot cause
            # lock contention); the row is read again under the lock.
            # populate_existing: the identity map holds the unlocked read; refresh it so a
            # concurrent email correction is seen here, not only by the database trigger.
            registration = session.scalar(
                by_bib.with_for_update().execution_options(populate_existing=True)
            )
            if registration is None or not hmac.compare_digest(
                supplied, self._email_verifier(kid, registration.email_normalized)
            ):
                return CodeRequestResult(handle_text, None)
            if self._registration_locked(session, organization_id, event_id, registration.id, now):
                # Silent: a 429 here would reveal that the registration exists.
                return CodeRequestResult(handle_text, None)
            sent_last_hour = session.scalar(
                select(func.count())
                .select_from(ParticipantChallenge)
                .where(
                    ParticipantChallenge.organization_id == organization_id,
                    ParticipantChallenge.event_id == event_id,
                    ParticipantChallenge.registration_id == registration.id,
                    ParticipantChallenge.purpose == "login",
                    ParticipantChallenge.created_at > now - timedelta(hours=1),
                )
            )
            if (sent_last_hour or 0) >= REGISTRATION_CODES_PER_HOUR:
                # Silent: a 429 here would reveal that the registration exists.
                return CodeRequestResult(handle_text, None)
            # A new code invalidates every earlier open code for this registration.
            session.execute(
                update(ParticipantChallenge)
                .where(
                    ParticipantChallenge.organization_id == organization_id,
                    ParticipantChallenge.event_id == event_id,
                    ParticipantChallenge.registration_id == registration.id,
                    ParticipantChallenge.purpose == "login",
                    ParticipantChallenge.consumed_at.is_(None),
                    ParticipantChallenge.expires_at > now,
                )
                .values(
                    expires_at=func.greatest(
                        ParticipantChallenge.created_at + timedelta(microseconds=1), now
                    )
                )
                .execution_options(synchronize_session=False)
            )
            code = f"{secrets.randbelow(1_000_000):06d}"
            session.add(
                ParticipantChallenge(
                    id=handle.challenge_id,
                    organization_id=organization_id,
                    event_id=event_id,
                    registration_id=registration.id,
                    purpose="login",
                    token_hash=self._code_hash(handle, code),
                    sent_to_email_normalized=registration.email_normalized,
                    expires_at=now + CODE_TTL,
                    created_at=now,
                    failed_attempt_count=0,
                )
            )
            session.flush()
            record_audit(
                session,
                organization_id=organization_id,
                actor_user_id=None,
                action="participant.login_code_requested",
                resource_type="registration",
                resource_id=registration.id,
                event_id=event_id,
                metadata={"challengeId": handle.challenge_id},
            )
            event = session.get(Event, event_id)
            outgoing = OutgoingCode(
                to=registration.email_normalized,
                code=code,
                event_name=event.name if event is not None else "your event",
            )
            return CodeRequestResult(handle_text, outgoing)

    # Submit a code ----------------------------------------------------------------------
    def consume_code(self, handle: str, code: str, source: str) -> str:
        """Returns a new session locator, or raises a generic 401/429."""
        if not self._hit(
            self._buckets(b"consume-source", source),
            SOURCE_ATTEMPT_WINDOW_SECONDS,
            SOURCE_ATTEMPTS_PER_WINDOW,
        ):
            raise denied(429)
        parsed = self.decode_handle(handle)
        organization_id = self._event_organization(parsed.event_id)
        if organization_id is None:
            raise denied(401)
        session_token: str | None = None
        with self.db.tenant(organization_id) as session:
            session_token = self._consume(session, organization_id, parsed, code)
        # The transaction above commits failed-attempt counts before the denial.
        if session_token is None:
            raise denied(401)
        return session_token

    def _consume(
        self,
        session: Session,
        organization_id: UUID,
        handle: Handle,
        code: str,
    ) -> str | None:
        event_id, challenge_id = handle.event_id, handle.challenge_id
        registration_id = session.scalar(
            select(ParticipantChallenge.registration_id).where(
                ParticipantChallenge.id == challenge_id,
                ParticipantChallenge.organization_id == organization_id,
                ParticipantChallenge.event_id == event_id,
                ParticipantChallenge.purpose == "login",
            )
        )
        if registration_id is None:
            return None
        # Lock the registration first so concurrent attempts across its challenges are
        # counted one after another.
        registration = session.scalar(
            select(Registration)
            .where(
                Registration.id == registration_id,
                Registration.organization_id == organization_id,
                Registration.event_id == event_id,
            )
            .with_for_update()
        )
        challenge = session.scalar(
            select(ParticipantChallenge)
            .where(
                ParticipantChallenge.id == challenge_id,
                ParticipantChallenge.organization_id == organization_id,
                ParticipantChallenge.event_id == event_id,
            )
            .with_for_update()
        )
        now = datetime.now(UTC)
        if registration is None or challenge is None or registration.status != "active":
            return None
        # A code works only for the email it was sent to (P4-004 voids them on a change; this
        # also holds if a future path forgets to).
        if challenge.sent_to_email_normalized != registration.email_normalized:
            return None
        if (
            challenge.consumed_at is not None
            or challenge.expires_at <= now
            or challenge.failed_attempt_count >= CODE_ATTEMPTS
            or self._registration_locked(session, organization_id, event_id, registration.id, now)
        ):
            return None
        valid = code.isascii() and code.isdigit() and len(code) == 6
        expected = self._code_hash(handle, code if valid else "")
        if not (valid and hmac.compare_digest(expected, challenge.token_hash)):
            challenge.failed_attempt_count += 1
            if challenge.failed_attempt_count >= CODE_ATTEMPTS:
                record_audit(
                    session,
                    organization_id=organization_id,
                    actor_user_id=None,
                    action="participant.login_code_locked",
                    resource_type="registration",
                    resource_id=registration.id,
                    event_id=event_id,
                    metadata={"challengeId": challenge.id},
                )
            return None
        challenge.consumed_at = now
        record_id = uuid4()
        session_token, digest = self.credentials.issue(organization_id, event_id, record_id)
        session.add(
            ParticipantSession(
                id=record_id,
                organization_id=organization_id,
                event_id=event_id,
                registration_id=registration.id,
                session_token_hash=digest,
                created_at=now,
                expires_at=now + SESSION_TTL,
            )
        )
        session.flush()
        record_audit(
            session,
            organization_id=organization_id,
            actor_user_id=None,
            action="participant.signed_in",
            resource_type="participant_session",
            resource_id=record_id,
            event_id=event_id,
            metadata={"challengeId": challenge.id},
        )
        return session_token
