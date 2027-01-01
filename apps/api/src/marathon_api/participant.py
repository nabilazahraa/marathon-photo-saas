"""S1 credentials and synthetic challenge adapter; no email or public session minting."""

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from marathon_api.database import Database
from marathon_api.errors import denied
from marathon_api.models import (
    Event,
    EventReview,
    Organization,
    ParticipantChallenge,
    ParticipantSession,
    Registration,
)
from marathon_api.settings import Settings


def encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def decode(value: str) -> bytes:
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


@dataclass(frozen=True)
class Locator:
    organization_id: UUID
    event_id: UUID
    record_id: UUID
    secret: bytes


class Credentials:
    def __init__(self, settings: Settings):
        self.keys = {
            kid: key.get_secret_value().encode() for kid, key in settings.locator_keys.items()
        }
        self.kid = settings.locator_active_kid

    def issue(self, organization_id: UUID, event_id: UUID, record_id: UUID) -> tuple[str, bytes]:
        secret = secrets.token_bytes(32)
        locator = encode(
            json.dumps(
                [str(organization_id), str(event_id), str(record_id)], separators=(",", ":")
            ).encode()
        )
        fields = ["v1", self.kid, locator, encode(secret)]
        signature = hmac.digest(self.keys[self.kid], "|".join(fields).encode(), "sha256")
        return ".".join([*fields, encode(signature)]), hashlib.sha256(secret).digest()

    def verify(self, token: str) -> Locator:
        try:
            if len(token) > 2048:
                raise ValueError
            version, kid, locator, secret, signature = token.split(".")
            if version != "v1" or kid not in self.keys:
                raise ValueError
            expected = hmac.digest(
                self.keys[kid], "|".join([version, kid, locator, secret]).encode(), "sha256"
            )
            if not hmac.compare_digest(expected, decode(signature)):
                raise ValueError
            org, event, record = json.loads(decode(locator))
            raw_secret = decode(secret)
            if len(raw_secret) != 32:
                raise ValueError
            return Locator(UUID(org), UUID(event), UUID(record), raw_secret)
        except (ValueError, TypeError, KeyError):
            raise denied(401) from None


def live_session(
    session: Session, locator: Locator, *, require_open: bool = True
) -> ParticipantSession:
    """The live session for a verified locator, or 401.

    A session works only while its registration is active, its event is published (the
    gallery is open while the event is published; owner decision 7 Dec 2026, P4-002) and
    its organization is active. Unpublishing or archiving an event suspends its sessions:
    they are refused until the event is published again, and never outlive their expiry.

    require_open=False is for sign-out only: it finds an unexpired, unrevoked session
    whatever the registration, event or organization status, so sign-out can always
    revoke it on the server (P4-002 review).
    """
    conditions = [
        ParticipantSession.id == locator.record_id,
        ParticipantSession.organization_id == locator.organization_id,
        ParticipantSession.event_id == locator.event_id,
        ParticipantSession.session_token_hash == hashlib.sha256(locator.secret).digest(),
        ParticipantSession.expires_at > datetime.now(UTC),
        ParticipantSession.revoked_at.is_(None),
    ]
    if not require_open:
        found = session.scalar(select(ParticipantSession).where(*conditions))
        if found is None:
            raise denied(401)
        return found
    found = session.scalar(
        select(ParticipantSession)
        .join(
            Registration,
            (Registration.id == ParticipantSession.registration_id)
            & (Registration.event_id == ParticipantSession.event_id)
            & (Registration.organization_id == ParticipantSession.organization_id),
        )
        .join(
            Event,
            (Event.id == ParticipantSession.event_id)
            & (Event.organization_id == ParticipantSession.organization_id),
        )
        .join(Organization, Organization.id == ParticipantSession.organization_id)
        .where(
            *conditions,
            Registration.status == "active",
            Event.status == "published",
            Organization.status == "active",
            # Hidden by fotosho (0040): refused like an unpublished event.
            ~exists().where(
                EventReview.event_id == ParticipantSession.event_id,
                EventReview.hidden_at.is_not(None),
            ),
        )
    )
    if found is None:
        raise denied(401)
    return found


class SyntheticChallengeAdapter:
    """Only fixtures/internal tests may call issue. No HTTP endpoint exposes it."""

    def __init__(self, db: Database, settings: Settings):
        if settings.environment != "test":
            raise RuntimeError("Synthetic challenge issuance is test-only")
        self.db = db
        self.credentials = Credentials(settings)

    def issue(self, organization_id: UUID, event_id: UUID, registration_id: UUID) -> str:
        with self.db.tenant(organization_id) as session:
            registration = session.scalar(
                select(Registration).where(
                    Registration.id == registration_id,
                    Registration.event_id == event_id,
                    Registration.organization_id == organization_id,
                    Registration.status == "active",
                )
            )
            if registration is None:
                raise denied(401)
            record_id = uuid4()
            token, digest = self.credentials.issue(organization_id, event_id, record_id)
            now = datetime.now(UTC)
            session.add(
                ParticipantChallenge(
                    id=record_id,
                    organization_id=organization_id,
                    event_id=event_id,
                    registration_id=registration_id,
                    purpose="login",
                    token_hash=digest,
                    sent_to_email_normalized=registration.email_normalized,
                    expires_at=now + timedelta(minutes=10),
                    created_at=now,
                    failed_attempt_count=0,
                )
            )
            return token

    def consume(self, token: str) -> str:
        locator = self.credentials.verify(token)
        with self.db.tenant(locator.organization_id) as session:
            challenge = session.scalar(
                select(ParticipantChallenge)
                .where(
                    ParticipantChallenge.id == locator.record_id,
                    ParticipantChallenge.event_id == locator.event_id,
                    ParticipantChallenge.organization_id == locator.organization_id,
                    ParticipantChallenge.token_hash == hashlib.sha256(locator.secret).digest(),
                )
                .with_for_update()
            )
            now = datetime.now(UTC)
            if (
                challenge is None
                or challenge.consumed_at is not None
                or challenge.expires_at <= now
                or challenge.purpose != "login"
                or challenge.failed_attempt_count >= 5
            ):
                raise denied(401)
            registration = session.get(Registration, challenge.registration_id)
            if registration is None or registration.status != "active":
                raise denied(401)
            challenge.consumed_at = now
            record_id = uuid4()
            session_token, digest = self.credentials.issue(
                locator.organization_id, locator.event_id, record_id
            )
            session.add(
                ParticipantSession(
                    id=record_id,
                    organization_id=locator.organization_id,
                    event_id=locator.event_id,
                    registration_id=challenge.registration_id,
                    session_token_hash=digest,
                    created_at=now,
                    expires_at=now + timedelta(hours=1),
                )
            )
            return session_token
