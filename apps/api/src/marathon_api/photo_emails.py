"""One email to each runner when an event's photos are ready (P6-069, migration 0041).

An organizer's owner or admin sends it from the event's page, which asks for one batch after
another. A runner is told once per event and address, and only while they can open the gallery
and see at least one photo in it, by the gallery's own rule (routers/participant_gallery.py).

Nobody is told twice:
- an address is claimed (`sending`) before its email is handed to the provider, in a transaction
  that holds the organization's lock, so two admins pressing at once get different runners;
- emails go out after that transaction, and each outcome is written on its own;
- a claim whose outcome was never written, because the process died, is not sent again unless
  the organizer asks for it, knowing that some may get a second email.

Left out: an address two active runners share (it gets no sign-in code either, P4-010) and an
address whose owner used the stop link, which works for every organizer and needs no sign-in.

Limits: the platform's daily limit starts at 0, which is off; fotosho must have approved the
event; a pace that leaves the provider's per-second limit to sign-in codes; and no more after
three failures in a row. No address, name, link or provider detail is logged.
"""

import hmac
import html
import logging
import threading
import time
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event
from marathon_api.context import AppContext
from marathon_api.deps import event_scope
from marathon_api.email_sender import EmailMessage, EmailSender
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event, EventReview, Organization
from marathon_api.onboarding import staff_transaction
from marathon_api.participant import Credentials, decode, encode
from marathon_api.participant_auth import KEY_LABEL
from marathon_api.routers.participant_gallery import ELIGIBLE, MATCH_SHOWN, PHOTO_READY
from marathon_api.schemas_photo_emails import PhotoEmailBatch, PhotoEmailState, PhotoEmailStatus
from marathon_api.worker.previews import WATERMARK_VERSION

log = logging.getLogger("marathon.photo_emails")

REPLY_ADDRESS = "hello@fotosho.co"
BATCH = 40
# Runners looked at together. Each step then has a small bound whatever plan is chosen: asked
# for the first 40 of a whole race at once, PostgreSQL may check everybody's photos first.
PAGE = 200
# The provider allows 14 a second for the whole account (P6-011). Sign-in codes need the rest,
# also when a second API server runs.
EMAILS_PER_SECOND = 6.0
# The gateway and the website give up on a request after about 30 seconds.
SEND_SECONDS = 8.0
FAILURES_IN_A_ROW = 3
ATTEMPTS = 3
RECORD_TRIES = 3
# Batches at one moment in this process, so that they never take every worker thread.
SENDING = threading.BoundedSemaphore(2)
STOP_VERSION = "s1"


class Pace:
    """At most so many emails a second from this process, whoever asked for them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + 1 / EMAILS_PER_SECOND
        time.sleep(at - now)


PACE = Pace()


@dataclass(frozen=True)
class Letter:
    """One runner to tell. Never logged or rendered."""

    key: bytes = field(repr=False)
    email: str = field(repr=False)
    registration_id: UUID = field(repr=False)
    photos: int = field(repr=False)


# Who --------------------------------------------------------------------------------------

_KEY = """pg_catalog.sha256(pg_catalog.convert_to(
      'fotosho photo emails:' || x.email_normalized, 'UTF8'))"""
_SHARED = """EXISTS (SELECT 1 FROM marathon.registrations o
      WHERE (o.organization_id,o.event_id,o.email_normalized)
        =(x.organization_id,x.event_id,x.email_normalized)
        AND o.status='active' AND o.id<>x.id)"""
# A claim with no outcome after this long never gets one: no batch runs for a minute.
_UNSURE = "(m.status='sending' AND m.updated_at < now() - interval '5 minutes')"
# Rows a batch may claim: the first send, or the retry the organizer asked for.
_FIRST = "(m.address_key IS NULL OR m.status='released')"
_RETRY = f"((m.status='failed' OR {_UNSURE}) AND m.attempts < {ATTEMPTS})"

# The cheap question first: whom a run may still be about, whether they have photos or not.
# OFFSET 0 makes the key a computed column. Written into the look-up by key itself, row security
# would keep PostgreSQL from using the index, and each runner would read every email.
_RUNNERS = f"""SELECT x.id, x.email_normalized AS email, {_KEY} AS key
      FROM marathon.registrations x
      WHERE x.organization_id=:org AND x.event_id=:event AND x.status='active'"""
_EMAIL = "m.organization_id=:org AND m.event_id=:event AND m.address_key=g.key"
_UNTOLD = f"""SELECT g.id FROM ({_RUNNERS} AND x.id > :after ORDER BY x.id OFFSET 0) g
    WHERE coalesce((SELECT m.status FROM marathon.photo_emails m WHERE {_EMAIL}),
      'released')='released'
    ORDER BY g.id LIMIT {PAGE}"""
_FAILED = f"""SELECT g.id FROM ({_RUNNERS} OFFSET 0) g JOIN marathon.photo_emails m ON {_EMAIL}
    WHERE {_RETRY} ORDER BY m.updated_at, g.id LIMIT {PAGE} OFFSET :skip"""
# Then which of a page have photos to see, one address of their own, and not stopped. `g` is the
# registration: no alias inside ELIGIBLE has that name. The stop list is asked last.
_TELLABLE = f"""SELECT g.id, g.email, g.key, seen.photos FROM ({_RUNNERS}
        AND x.id = ANY(CAST(:ids AS uuid[])) AND NOT {_SHARED} OFFSET 0) g
    LEFT JOIN marathon.photo_emails m ON {_EMAIL}
    CROSS JOIN LATERAL (SELECT count(*) AS photos {ELIGIBLE.replace(":registration", "g.id")}) seen
    WHERE %(claimable)s AND CASE WHEN seen.photos > 0 THEN NOT EXISTS (
      SELECT 1 FROM marathon.stopped_photo_emails(ARRAY[g.key])) ELSE false END
    ORDER BY %(order)s LIMIT {BATCH}"""


def _tellable(
    session: Session, org: UUID, event: UUID, ids: Sequence[UUID], *, retry: bool
) -> list[Letter]:
    """Which of these runners may be told now, at most BATCH of them."""
    statement = _TELLABLE % {
        "claimable": _RETRY if retry else _FIRST,
        "order": "m.updated_at, g.id" if retry else "g.id",
    }
    params = {"org": org, "event": event, "watermark": WATERMARK_VERSION, "ids": list(ids)}
    return [
        Letter(key=bytes(row.key), email=row.email, registration_id=row.id, photos=row.photos)
        for row in session.execute(text(statement), params)
    ]


def _pages(session: Session, org: UUID, event: UUID, *, retry: bool) -> Iterator[Sequence[UUID]]:
    params: dict[str, Any] = {"org": org, "event": event}
    after, skip = UUID(int=0), 0
    while True:
        if retry:
            ids = session.scalars(text(_FAILED), {**params, "skip": skip}).all()
        else:
            ids = session.scalars(text(_UNTOLD), {**params, "after": after}).all()
        if not ids:
            return
        yield ids
        after, skip = ids[-1], skip + len(ids)


def _find(session: Session, org: UUID, event: UUID, *, retry: bool) -> list[Letter]:
    """The next runners to tell: at most BATCH, and fewer only when there are no more."""
    found: list[Letter] = []
    for ids in _pages(session, org, event, retry=retry):
        found += _tellable(session, org, event, ids, retry=retry)
        if len(found) >= BATCH:
            break
    return found[:BATCH]


# For every runner of the event at once: one match per photo and runner, so a match that shows
# its photo is enough here (the gallery's check for a rejected one cannot apply to it too).
_COUNTS = f"""WITH seen AS MATERIALIZED (
      SELECT DISTINCT c.registration_id AS id
      FROM marathon.current_photo_registration_matches c
      JOIN marathon.photos p
        ON (p.organization_id,p.event_id,p.id)=(c.organization_id,c.event_id,c.photo_id)
      WHERE c.organization_id=:org AND c.event_id=:event AND p.publication_status='published'
        AND {MATCH_SHOWN}
        AND {PHOTO_READY}
    ), people AS MATERIALIZED (
      SELECT x.id, {_KEY} AS key, {_SHARED} AS shared, x.id IN (SELECT id FROM seen) AS has
      FROM marathon.registrations x
      WHERE x.organization_id=:org AND x.event_id=:event AND x.status='active'
    ), stopped AS MATERIALIZED (
      SELECT key FROM marathon.stopped_photo_emails(
        ARRAY(SELECT key FROM people WHERE has)) AS s(key)
    ), told AS (
      SELECT p.has, p.shared OR p.key IN (SELECT key FROM stopped) AS out, m.status, m.attempts,
        {_UNSURE} AS unsure
      FROM people p LEFT JOIN marathon.photo_emails m
        ON m.organization_id=:org AND m.event_id=:event AND m.address_key=p.key
    )
    SELECT count(*) AS runners, count(*) FILTER (WHERE has) AS with_photos,
      count(*) FILTER (WHERE has AND NOT out AND (status IS NULL OR status='released')) AS waiting,
      count(*) FILTER (WHERE has AND status='sending' AND NOT unsure) AS sending,
      count(*) FILTER (WHERE has AND NOT out AND status='failed') AS failed,
      count(*) FILTER (WHERE has AND NOT out AND unsure) AS unsure,
      count(*) FILTER (WHERE has AND NOT out AND (status='failed' OR unsure)
        AND attempts < {ATTEMPTS}) AS can_retry,
      count(*) FILTER (WHERE has AND out AND status IS DISTINCT FROM 'sent'
        AND NOT coalesce(status='sending' AND NOT unsure, false)) AS left_out
    FROM told"""


def _state(context: AppContext, session: Session, event: Event) -> tuple[PhotoEmailState, int]:
    """Whether these emails can go out now, and how many more today."""
    review = session.execute(
        select(EventReview.listing_status, EventReview.hidden_at).where(
            EventReview.organization_id == event.organization_id, EventReview.event_id == event.id
        )
    ).one_or_none()
    if event.status != "published" or (review is not None and review.hidden_at is not None):
        return "not_open", 0
    # A published event without a review row was listed before approvals existed (0040).
    if review is not None and review.listing_status != "approved":
        return "not_approved", 0
    allowed = session.execute(
        text("SELECT daily_limit, left_today FROM marathon.photo_email_allowance()")
    ).one()
    if context.email_sender is None or allowed.daily_limit == 0:
        return "off", 0
    return ("ready" if allowed.left_today > 0 else "daily_limit"), allowed.left_today


def status(context: AppContext, actor: Staff, event_id: UUID) -> PhotoEmailStatus:
    org, _ = event_scope(context, actor, event_id, "manage")
    params = {"org": org, "event": event_id}
    with context.db.tenant(org) as session:
        event = session.get(Event, event_id)
        if event is None:
            raise denied(404)
        state, _ = _state(context, session, event)
        counts = (
            session.execute(text(_COUNTS), {**params, "watermark": WATERMARK_VERSION})
            .mappings()
            .one()
        )
        sent = session.execute(
            text("""SELECT count(*) AS sent, max(updated_at) AS last_sent_at
                FROM marathon.photo_emails
                WHERE organization_id=:org AND event_id=:event AND status='sent'"""),
            params,
        ).one()
        return PhotoEmailStatus(
            state=state, **counts, sent=sent.sent, last_sent_at=sent.last_sent_at
        )


# Sending ----------------------------------------------------------------------------------

_CLAIM = """INSERT INTO marathon.photo_emails AS m
      (organization_id,event_id,address_key,registration_id,status,photo_count,requested_by)
    SELECT :org,:event,t.key,t.registration,'sending',t.photos,:actor
    FROM unnest(CAST(:keys AS bytea[]),CAST(:registrations AS uuid[]),CAST(:counts AS integer[]))
      AS t(key,registration,photos)
    ON CONFLICT (organization_id,event_id,address_key) DO UPDATE SET status='sending',
      registration_id=excluded.registration_id, photo_count=excluded.photo_count,
      requested_by=excluded.requested_by, updated_at=now()
      WHERE {claimable}
    RETURNING address_key"""


def _claim(
    session: Session, actor: Staff, org: UUID, event: UUID, letters: list[Letter], *, retry: bool
) -> list[Letter]:
    params = {"org": org, "event": event, "actor": actor.user_id}
    # One audit row for a run, not one for each of its batches: a run that this person has going
    # (an email in the last ten minutes) has its row. Trying again always gets one, because it can
    # mean a second email. Who asked for each email is in the email's own row.
    running = not retry and session.scalar(
        text("""SELECT EXISTS (SELECT 1 FROM marathon.photo_emails
            WHERE organization_id=:org AND event_id=:event AND requested_by=:actor
              AND updated_at > now() - interval '10 minutes')"""),
        params,
    )
    taken = {
        bytes(key)
        for key in session.scalars(
            text(_CLAIM.format(claimable=_RETRY if retry else _FIRST)),
            {
                **params,
                "keys": [letter.key for letter in letters],
                "registrations": [letter.registration_id for letter in letters],
                "counts": [letter.photos for letter in letters],
            },
        )
    }
    if taken and not running:
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="photo_emails.requested",
            resource_type="event",
            resource_id=event,
            event_id=event,
            metadata={"retry": retry},
        )
    return [letter for letter in letters if letter.key in taken]


def send_batch(
    context: AppContext, actor: Staff, event_id: UUID, *, retry: bool
) -> PhotoEmailBatch:
    org, _ = event_scope(context, actor, event_id, "manage")
    if not SENDING.acquire(blocking=False):
        raise unavailable()
    try:
        return _send_batch(context, actor, org, event_id, retry=retry)
    finally:
        SENDING.release()


def _send_batch(
    context: AppContext, actor: Staff, org: UUID, event_id: UUID, *, retry: bool
) -> PhotoEmailBatch:
    # Looking for runners needs no lock. Each one found is checked again under it, below.
    with context.db.tenant(org) as session:
        found = _find(session, org, event_id, retry=retry)
    with staff_transaction(context.db, actor, org) as (session, member):
        event = authorize_event(session, member, event_id, "manage")
        state, left = _state(context, session, event)
        if state != "ready":
            return PhotoEmailBatch(sent=0, failed=0, finished=False, stopped=state)
        ids = [letter.registration_id for letter in found[:left]]
        letters = _tellable(session, org, event_id, ids, retry=retry) if ids else []
        if letters:
            letters = _claim(session, actor, org, event_id, letters, retry=retry)
        event_name = _one_line(event.name)
        organization = session.scalar(select(Organization.name).where(Organization.id == org))
    sender = context.email_sender
    assert sender is not None and organization is not None  # as _state and staff_transaction saw
    messages = {
        letter.key: _message(context, letter, event_id, event_name, _one_line(organization))
        for letter in letters
    }
    sent, failed, waiting, stopped = _deliver(context, sender, org, event_id, letters, messages)
    if waiting:
        _write(context, org, event_id, waiting, "failed" if retry else "released", tried=False)
    return PhotoEmailBatch(
        sent=sent,
        failed=failed,
        finished=len(found) < BATCH and len(found) <= left and not waiting and stopped is None,
        stopped=stopped,
    )


def _deliver(
    context: AppContext,
    sender: EmailSender,
    org: UUID,
    event_id: UUID,
    letters: list[Letter],
    messages: dict[bytes, EmailMessage],
) -> tuple[int, int, list[bytes], Literal["daily_limit", "trouble"] | None]:
    """Sends until the time is up, and returns the keys it did not get to."""
    sent = failed = in_a_row = 0
    left = deque(letter.key for letter in letters)
    stopped: Literal["daily_limit", "trouble"] | None = None
    deadline = time.monotonic() + SEND_SECONDS
    while left and stopped is None and time.monotonic() < deadline:
        allowed = _take(context)
        if not allowed:
            stopped = "trouble" if allowed is None else "daily_limit"
            break
        PACE.wait()
        key = left.popleft()
        try:
            sender.send(messages[key])
            outcome = "sent"
            sent, in_a_row = sent + 1, 0
        except Exception:  # noqa: BLE001 - never log the recipient or provider detail
            log.warning("photo email delivery failed")
            outcome = "failed"
            failed, in_a_row = failed + 1, in_a_row + 1
        if not _write(context, org, event_id, [key], outcome, tried=True):
            stopped = "trouble"
        elif in_a_row >= FAILURES_IN_A_ROW:
            stopped = "trouble"
    return sent, failed, list(left), stopped


def _take(context: AppContext) -> bool | None:
    """One of today's emails, or None when the database does not answer."""
    try:
        with Session(context.db.app) as session, session.begin():
            return bool(session.scalar(text("SELECT marathon.take_photo_email()")))
    except SQLAlchemyError:
        log.warning("photo email allowance failed")
        return None


def _write(
    context: AppContext, org: UUID, event_id: UUID, keys: list[bytes], outcome: str, *, tried: bool
) -> bool:
    """How a claim ended. Tried again before giving up: an outcome that is never written
    leaves the organizer unsure whether that runner was told."""
    for attempt in range(RECORD_TRIES):
        try:
            with context.db.tenant(org) as session:
                session.execute(
                    text("""UPDATE marathon.photo_emails
                        SET status=:outcome, attempts=attempts+:tried, updated_at=now()
                        WHERE organization_id=:org AND event_id=:event AND status='sending'
                          AND address_key = ANY(CAST(:keys AS bytea[]))"""),
                    {
                        "outcome": outcome,
                        "tried": int(tried),
                        "org": org,
                        "event": event_id,
                        "keys": keys,
                    },
                )
            return True
        except SQLAlchemyError:
            time.sleep(0.2 * (attempt + 1))
    log.warning("photo email outcome was not recorded")
    return False


# The email --------------------------------------------------------------------------------


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _message(
    context: AppContext, letter: Letter, event_id: UUID, event_name: str, organization: str
) -> EmailMessage:
    origin = context.config.allowed_origin
    gallery = f"{origin}/events/{event_id}"
    token = stop_token(context.credentials, letter.key)
    stop = f"{origin}/emails/stop?t={token}"
    photos = "1 photo" if letter.photos == 1 else f"{letter.photos} photos"
    found = f"We found {photos} of you from {event_name}."
    sign_in = "Sign in with this email address and we'll send you a 6-digit code."
    why = (
        f"You are getting this one email because {organization} has you on its list of runners "
        "for this race."
    )
    codes = "Sign-in codes still come when you ask for one."
    subject = f"Your {event_name} photos are ready"
    return EmailMessage(
        to=letter.email,
        subject=subject,
        text_body="\n".join(
            [
                found,
                "",
                "See them here:",
                gallery,
                "",
                sign_in,
                "",
                f"{why} To stop these emails, open this link. {codes}",
                stop,
                "",
                "Questions? Reply to this email.",
                "",
            ]
        ),
        html_body=_html(subject, found, gallery, sign_in, why, codes, stop),
        reply_to=REPLY_ADDRESS,
        # RFC 8058: the mail app's own unsubscribe button posts to this address.
        headers=(
            ("List-Unsubscribe", f"<{origin}/api/email-stop?t={token}>"),
            ("List-Unsubscribe-Post", "List-Unsubscribe=One-Click"),
        ),
    )


def _html(
    subject: str, found: str, gallery: str, sign_in: str, why: str, codes: str, stop: str
) -> str:
    """No images and nothing from elsewhere, so opening the email tells nobody anything."""
    e = html.escape
    small = "margin:0 0 8px;font-size:13px;line-height:1.5;color:#5d5c72"
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(subject)}</title></head>
<body style="margin:0;padding:24px 12px;background:#f4f3fa;color:#151447;\
font-family:Arial,Helvetica,sans-serif">
<div style="max-width:520px;margin:0 auto;padding:28px 24px;background:#ffffff;border-radius:4px">
<p style="margin:0 0 20px;font-size:20px;font-weight:bold;font-style:italic">fotosho.</p>
<h1 style="margin:0 0 12px;font-size:24px;line-height:1.25">{e(subject)}</h1>
<p style="margin:0 0 20px;font-size:16px;line-height:1.5">{e(found)}</p>
<p style="margin:0 0 20px"><a href="{e(gallery)}" style="display:inline-block;padding:14px 22px;\
background:#151447;color:#ffffff;font-size:16px;font-weight:bold;text-decoration:none;\
border-radius:4px">See my photos</a></p>
<p style="margin:0 0 24px;font-size:16px;line-height:1.5">{e(sign_in)}</p>
<hr style="margin:0 0 16px;border:0;border-top:1px solid #d3d1e0">
<p style="{small}">{e(why)}</p>
<p style="{small}"><a href="{e(stop)}" style="color:#151447">Stop these emails</a>. {e(codes)}</p>
<p style="margin:0;font-size:13px;line-height:1.5;color:#5d5c72">Questions? Reply to this email.</p>
</div>
</body>
</html>
"""


# The stop link ----------------------------------------------------------------------------


def _stop_signature(credentials: Credentials, kid: str, fields: str) -> bytes:
    key = hmac.digest(credentials.keys[kid], KEY_LABEL + b"photo-email-stop", "sha256")
    return hmac.digest(key, fields.encode(), "sha256")


def stop_token(credentials: Credentials, address_key: bytes) -> str:
    """Names a hashed address and nothing else, and can only stop these emails to it. It does
    not run out: people open an old email to stop the next one."""
    fields = f"{STOP_VERSION}.{credentials.kid}.{encode(address_key)}"
    return f"{fields}.{encode(_stop_signature(credentials, credentials.kid, fields))}"


def stop(context: AppContext, token: str) -> None:
    credentials = context.credentials
    try:
        fields, signature = token.rsplit(".", 1)
        version, kid, key = fields.split(".")
        if version != STOP_VERSION or kid not in credentials.keys:
            raise ValueError
        if not hmac.compare_digest(_stop_signature(credentials, kid, fields), decode(signature)):
            raise ValueError
        address_key = decode(key)
        if len(address_key) != 32:
            raise ValueError
    except ValueError:
        raise denied(404) from None
    with Session(context.db.app) as session, session.begin():
        session.execute(text("SELECT marathon.stop_photo_emails(:key)"), {"key": address_key})
