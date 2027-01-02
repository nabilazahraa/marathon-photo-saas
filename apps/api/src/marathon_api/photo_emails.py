"""One email to each runner when an event's photos are ready (P6-069, migration 0041).

An organizer's owner or admin sends it from the event's page, which asks for one batch after
another. A runner is told once per event and address, and only while they can open the gallery
and see at least one photo in it, by the gallery's own rule (routers/participant_gallery.py).

Nobody is told twice:
- an address is claimed (`sending`) before its email is handed to the provider, in a transaction
  that holds the organization's lock, so two admins pressing at once get different runners;
- emails go out after that transaction, each is handed over once, and each outcome is written on
  its own;
- an email whose outcome nobody knows, because the provider's answer got lost or the process
  died, is not sent again unless the organizer asks for it, knowing that some may get a second.
  One yes is for one more try of each: what ends badly after it waits for another yes.

Left out: an address two active runners share (it gets no sign-in code either, P4-010) and an
address whose owner used the stop link, which works for every organizer and needs no sign-in.

Limits: no more runners than the organizer was asked about, also when others get photos during
the run; the platform's daily limit, which starts at 0 (off); fotosho must have approved the
event; a pace that leaves the provider's per-second limit to sign-in codes; and no more after
three failures in a row. No address, name, link or provider detail is logged.
"""

import hmac
import html
import logging
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event
from marathon_api.context import AppContext
from marathon_api.database import Database
from marathon_api.deps import event_scope
from marathon_api.email_sender import EmailMessage, EmailOutcomeUnknown, EmailSender
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event, EventReview, Organization
from marathon_api.onboarding import staff_transaction
from marathon_api.participant import decode, encode
from marathon_api.schemas_photo_emails import (
    PhotoEmailBatch,
    PhotoEmailCounts,
    PhotoEmailState,
    PhotoEmailStatus,
)
from marathon_api.worker.previews import WATERMARK_VERSION

log = logging.getLogger("marathon.photo_emails")

REPLY_ADDRESS = "hello@fotosho.co"
BATCH = 40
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
# Whole events read at one moment in this process, and for how long. Each reader holds a database
# connection, and sign-in needs those too.
READING = threading.BoundedSemaphore(2)
READ_WAIT_SECONDS = 3.0
READ_SECONDS = 6
STOP_VERSION = "s1"
# Why a batch ended early, once it had begun.
Stop = Literal["off", "daily_limit", "trouble"]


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
    # What its row goes back to when the batch ends before this one is sent, and how long it has
    # been that; a yes to trying again still covers it then.
    otherwise: str = field(repr=False)
    since: datetime | None = field(repr=False)


# Who --------------------------------------------------------------------------------------

_KEY = """pg_catalog.sha256(pg_catalog.convert_to(
        'fotosho photo emails:' || x.email_normalized, 'UTF8'))"""


def _unsure(at: str) -> str:
    """Nobody knew then whether it went out: the answer got lost, or the process died before it
    wrote how the send ended. No batch runs for a minute, so after five nothing more is written."""
    return f"""(m.status='unsure'
        OR (m.status='sending' AND m.updated_at < {at} - interval '5 minutes'))"""


_UNSURE = _unsure("now()")
# Rows a batch may claim: the first send, or the retry the organizer asked for. That yes was for
# what the page showed then (`before`, never later than now): nobody is tried twice in one run,
# and an email that became unsure since waits for a yes that warns of it.
_FIRST = "(m.address_key IS NULL OR m.status='released')"
_ASKED = "least(CAST(:before AS timestamptz), now())"
_RETRY = f"""((m.status='failed' OR {_unsure(_ASKED)}) AND m.attempts < {ATTEMPTS}
        AND m.updated_at < {_ASKED})"""

# Every runner of an event with photos they can see. What a runner sees is the gallery's rule
# (_ELIGIBLE in routers/participant_gallery.py, which asks it for one runner), here for all of
# them at once; the tests hold the two against each other. A photo has one match for a runner, so
# the gallery's check for a rejected one has nothing to add. Every table is read once for the
# event, and never once for every runner: see _whole_event.
_PEOPLE = f"""WITH runner AS MATERIALIZED (
      SELECT x.id, x.email_normalized AS email, {_KEY} AS key,
        count(*) OVER (PARTITION BY x.email_normalized) > 1 AS shared
      FROM marathon.registrations x
      WHERE x.organization_id=:org AND x.event_id=:event AND x.status='active'
    ), shown AS (
      SELECT c.registration_id, c.photo_id
      FROM marathon.current_photo_registration_matches c
      WHERE c.organization_id=:org AND c.event_id=:event AND c.decision='approved'
      UNION ALL
      SELECT c.registration_id, c.photo_id
      FROM marathon.current_photo_registration_matches c
      WHERE c.organization_id=:org AND c.event_id=:event AND c.decision='candidate'
        AND EXISTS (SELECT 1 FROM marathon.photo_match_evidence e
          LEFT JOIN marathon.detected_bib_placements b
            ON (b.organization_id,b.event_id,b.photo_id,b.detected_bib_id)
              =(e.organization_id,e.event_id,e.photo_id,e.detected_bib_id)
          WHERE (e.organization_id,e.event_id,e.match_id)=(c.organization_id,c.event_id,c.id)
            AND e.is_active AND e.evaluated_revision=c.evaluated_revision
            AND (e.source_kind='face' OR (e.source_kind='bib' AND b.on_person)))
    ), ready AS (
      SELECT p.id FROM marathon.photos p
      WHERE p.organization_id=:org AND p.event_id=:event AND p.publication_status='published'
        AND EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
          WHERE (j.organization_id,j.event_id,j.photo_id)=(p.organization_id,p.event_id,p.id)
            AND j.job_kind='preview' AND j.status='completed')
        AND p.id IN (SELECT v.photo_id FROM marathon.photo_variants v
          WHERE v.organization_id=:org AND v.event_id=:event AND v.watermark_version=:watermark
          GROUP BY v.photo_id HAVING count(*)=2)
    ), seen AS MATERIALIZED (
      SELECT shown.registration_id AS id, count(*) AS photos
      FROM shown JOIN ready ON ready.id=shown.photo_id GROUP BY shown.registration_id
    ), stopped AS MATERIALIZED (
      SELECT key FROM marathon.stopped_photo_emails(
        ARRAY(SELECT r.key FROM runner r WHERE r.id IN (SELECT id FROM seen))) AS s(key)
    ), people AS (
      SELECT r.id, r.email, r.key, seen.photos, m.status, m.updated_at,
        r.shared OR r.key IN (SELECT key FROM stopped) AS left_out,
        {_FIRST} AS untold, {_RETRY} AS again, coalesce({_UNSURE}, false) AS unsure
      FROM runner r JOIN seen ON seen.id=r.id LEFT JOIN marathon.photo_emails m
        ON m.organization_id=:org AND m.event_id=:event AND m.address_key=r.key
    )"""

# How the event's emails went, whatever became of the runners and their photos since.
_EMAILS = f"""SELECT count(*) FILTER (WHERE m.status='sent') AS sent,
      max(m.updated_at) FILTER (WHERE m.status='sent') AS last_sent_at,
      count(*) FILTER (WHERE m.status='sending' AND NOT {_UNSURE}) AS sending
    FROM marathon.photo_emails m WHERE m.organization_id=:org AND m.event_id=:event"""
# In one statement with `sent` and `sending`, so that all are of the same moment: a yes is for the
# ones who wait, on top of those two.
_COUNTS = f"""{_PEOPLE}, emails AS MATERIALIZED ({_EMAILS})
    SELECT now() AS as_of, count(*) AS with_photos,
      (SELECT sent FROM emails) AS sent, (SELECT last_sent_at FROM emails) AS last_sent_at,
      (SELECT sending FROM emails) AS sending,
      count(*) FILTER (WHERE NOT left_out AND untold) AS waiting,
      count(*) FILTER (WHERE NOT left_out AND status='failed') AS failed,
      count(*) FILTER (WHERE NOT left_out AND unsure) AS unsure,
      count(*) FILTER (WHERE NOT left_out AND again) AS can_retry,
      count(*) FILTER (WHERE left_out AND status IS DISTINCT FROM 'sent'
        AND (unsure OR status IS DISTINCT FROM 'sending')) AS left_out
    FROM people"""
_NEXT = f"""{_PEOPLE}
    SELECT id, email, key, photos, 'released' AS otherwise, NULL AS since FROM people
    WHERE NOT left_out AND untold ORDER BY id LIMIT {BATCH + 1}"""
_NEXT_AGAIN = f"""{_PEOPLE}
    SELECT id, email, key, photos, CASE WHEN unsure THEN 'unsure' ELSE 'failed' END AS otherwise,
      updated_at AS since
    FROM people WHERE NOT left_out AND again ORDER BY updated_at, id LIMIT {BATCH + 1}"""


@contextmanager
def _whole_event(context: AppContext, org: UUID) -> Iterator[Session]:
    """A session for the statements above, which read everything an event has.

    PostgreSQL knows nothing about a new event until it has analysed it. It then expects one row
    where there are thousands, and plans loops that read the event again for every runner, which
    takes minutes. Joins that are not loops read it once, whatever PostgreSQL knows.
    """
    if not READING.acquire(timeout=READ_WAIT_SECONDS):
        raise unavailable()
    try:
        with context.db.tenant(org) as session:
            session.execute(
                text("""SELECT pg_catalog.set_config('enable_nestloop','off',true),
                    pg_catalog.set_config('jit','off',true),
                    pg_catalog.set_config('statement_timeout',:limit,true)"""),
                {"limit": f"{READ_SECONDS}s"},
            )
            yield session
    finally:
        READING.release()


def _find(context: AppContext, org: UUID, event: UUID, before: datetime | None) -> list[Letter]:
    """The next runners to tell: a batch, and one more if there are more."""
    params = {"org": org, "event": event, "watermark": WATERMARK_VERSION, "before": before}
    with _whole_event(context, org) as session:
        return [
            Letter(
                key=bytes(row.key),
                email=row.email,
                registration_id=row.id,
                photos=row.photos,
                otherwise=row.otherwise,
                since=row.since,
            )
            for row in session.execute(text(_NEXT_AGAIN if before else _NEXT), params)
        ]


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


def _reads(state: PhotoEmailState) -> bool:
    """Who has photos is looked up only where emails can go out, today or tomorrow. The event's
    page asks for the status each time it is opened, also while these emails are off."""
    return state in ("ready", "daily_limit")


def status(context: AppContext, actor: Staff, event_id: UUID) -> PhotoEmailStatus:
    org, _ = event_scope(context, actor, event_id, "manage")
    params = {"org": org, "event": event_id}
    with context.db.tenant(org) as session:
        event = session.get(Event, event_id)
        if event is None:
            raise denied(404)
        state, left = _state(context, session, event)
        emails = session.execute(text(_EMAILS), params).one()
    counts = None
    if _reads(state):
        with _whole_event(context, org) as session:
            given = {**params, "watermark": WATERMARK_VERSION, "before": None}
            emails = session.execute(text(_COUNTS), given).one()
            counts = PhotoEmailCounts.model_validate(emails)
    return PhotoEmailStatus(
        state=state,
        sent=emails.sent,
        last_sent_at=emails.last_sent_at,
        # Never more than this event can use: the rest is other organizers' business.
        left_today=min(left, counts.waiting + counts.can_retry) if counts else 0,
        counts=counts,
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


def _still(session: Session, org: UUID, event: UUID, letters: list[Letter]) -> list[Letter]:
    """Finding them took a moment: whoever is still a runner, has the same address and has not
    stopped these emails since."""
    addresses = {
        row.id: row.email
        for row in session.execute(
            text("""SELECT x.id, x.email_normalized AS email FROM marathon.registrations x
                WHERE x.organization_id=:org AND x.event_id=:event AND x.status='active'
                  AND x.id = ANY(CAST(:ids AS uuid[]))"""),
            {"org": org, "event": event, "ids": [letter.registration_id for letter in letters]},
        )
    }
    stopped = {
        bytes(key)
        for key in session.scalars(
            text("SELECT key FROM marathon.stopped_photo_emails(CAST(:keys AS bytea[])) s(key)"),
            {"keys": [letter.key for letter in letters]},
        )
    }
    return [
        letter
        for letter in letters
        if addresses.get(letter.registration_id) == letter.email and letter.key not in stopped
    ]


def _claim(
    session: Session,
    actor: Staff,
    org: UUID,
    event: UUID,
    letters: list[Letter],
    before: datetime | None,
) -> list[Letter]:
    params = {"org": org, "event": event, "actor": actor.user_id}
    # One audit row for a run, not one for each of its batches: a run that this person has going
    # (an email in the last ten minutes) has its row. Trying again always gets one, because it can
    # mean a second email. Who asked for each email is in the email's own row.
    running = before is None and session.scalar(
        text("""SELECT EXISTS (SELECT 1 FROM marathon.photo_emails
            WHERE organization_id=:org AND event_id=:event AND requested_by=:actor
              AND updated_at > now() - interval '10 minutes')"""),
        params,
    )
    taken = {
        bytes(key)
        for key in session.scalars(
            text(_CLAIM.format(claimable=_RETRY if before else _FIRST)),
            {
                **params,
                "before": before,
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
            metadata={"retry": before is not None},
        )
    return [letter for letter in letters if letter.key in taken]


def _told(session: Session, org: UUID, event: UUID) -> tuple[int, int]:
    """Runners of the event told so far, and those whose email is going out now."""
    emails = session.execute(text(_EMAILS), {"org": org, "event": event}).one()
    return emails.sent, emails.sending


def send_batch(
    context: AppContext, actor: Staff, event_id: UUID, *, up_to: int, retry_before: datetime | None
) -> PhotoEmailBatch:
    """The next runners, until `up_to` of the event were told in all. With `retry_before`, those
    whose email had failed or may not have gone out by then."""
    org, _ = event_scope(context, actor, event_id, "manage")
    if not SENDING.acquire(blocking=False):
        raise denied(429)
    try:
        return _send_batch(context, actor, org, event_id, up_to, retry_before)
    finally:
        SENDING.release()


def _send_batch(
    context: AppContext,
    actor: Staff,
    org: UUID,
    event_id: UUID,
    up_to: int,
    before: datetime | None,
) -> PhotoEmailBatch:
    # Looking for runners needs no lock, and nothing is looked up for an email that can't go out.
    with context.db.tenant(org) as session:
        event = session.get(Event, event_id)
        look = event is not None and _reads(_state(context, session, event)[0])
    found = _find(context, org, event_id, before) if look else []
    link_key = _link_key(context.db)
    with staff_transaction(context.db, actor, org) as (session, member):
        event = authorize_event(session, member, event_id, "manage")
        state, left = _state(context, session, event)
        told, going = _told(session, org, event_id)
        # With nobody left to tell, it does not matter that today's emails are used up.
        if state != "ready" and (found or state != "daily_limit"):
            return PhotoEmailBatch(
                sent=0, failed=0, unsure=0, told=told, finished=False, stopped=state
            )
        # Under the organization's lock, so two runs together keep to it too.
        room = max(0, min(BATCH, left, up_to - told - going))
        letters = _still(session, org, event_id, found[:room]) if found[:room] else []
        if letters:
            letters = _claim(session, actor, org, event_id, letters, before)
        event_name = _one_line(event.name)
        organization = session.scalar(select(Organization.name).where(Organization.id == org))
    sender = context.email_sender
    assert sender is not None and organization is not None  # as _state and staff_transaction saw
    messages = {
        letter.key: _message(
            context, letter, event_id, event_name, _one_line(organization), link_key
        )
        for letter in letters
    }
    ended, waiting, stopped = _deliver(context, sender, org, event_id, letters, messages)
    if waiting:
        _put_back(context, org, event_id, waiting)
    reached = told + going + ended["sent"] >= up_to
    return PhotoEmailBatch(
        sent=ended["sent"],
        failed=ended["failed"],
        unsure=ended["unsure"],
        told=told + ended["sent"],
        # Where nobody was looked up (emails were switched on just now), somebody may be left.
        finished=look and stopped is None and not waiting and (reached or len(found) <= room),
        stopped=stopped,
    )


def _deliver(
    context: AppContext,
    sender: EmailSender,
    org: UUID,
    event_id: UUID,
    letters: list[Letter],
    messages: dict[bytes, EmailMessage],
) -> tuple[dict[str, int], list[Letter], Stop | None]:
    """Sends until the time is up: how many ended how, and those it did not get to."""
    ended = {"sent": 0, "failed": 0, "unsure": 0}
    in_a_row = 0
    left = deque(letters)
    stopped: Stop | None = None
    deadline = time.monotonic() + SEND_SECONDS
    while left and stopped is None and time.monotonic() < deadline:
        stopped = _take(context)
        if stopped is not None:
            break
        PACE.wait()
        letter = left.popleft()
        outcome = _hand_over(sender, messages[letter.key])
        if outcome == "failed" and letter.otherwise == "unsure":
            # Refused this time, and the first one may still have arrived: the next question has to
            # warn of a second email again.
            outcome = "unsure"
        ended[outcome] += 1
        in_a_row = 0 if outcome == "sent" else in_a_row + 1
        written = _write(context, org, event_id, letter.key, outcome)
        if not written or in_a_row >= FAILURES_IN_A_ROW:
            stopped = "trouble"
    if left and stopped is None and ended["sent"] == 0:
        # The time was up before a single one went out.
        stopped = "trouble"
    return ended, list(left), stopped


def _take(context: AppContext) -> Stop | None:
    """Takes one of today's emails, or says why there is none."""
    try:
        with Session(context.db.app) as session, session.begin():
            if session.scalar(text("SELECT marathon.take_photo_email()")):
                return None
            limit = session.scalar(text("SELECT daily_limit FROM marathon.photo_email_allowance()"))
            return "off" if limit == 0 else "daily_limit"
    except SQLAlchemyError:
        log.warning("photo email allowance failed")
        return "trouble"


def _hand_over(sender: EmailSender, message: EmailMessage) -> Literal["sent", "failed", "unsure"]:
    try:
        sender.send(message)
        return "sent"
    except EmailOutcomeUnknown:
        log.warning("photo email delivery unknown")
        return "unsure"
    except Exception:  # noqa: BLE001 - never log the recipient or provider detail
        log.warning("photo email delivery failed")
        return "failed"


def _write(context: AppContext, org: UUID, event_id: UUID, key: bytes, outcome: str) -> bool:
    """How one send ended."""
    return _record(
        context,
        org,
        """UPDATE marathon.photo_emails
            SET status=:outcome, attempts=attempts+1, updated_at=now()
            WHERE organization_id=:org AND event_id=:event AND address_key=:key
              AND status='sending'""",
        {"org": org, "event": event_id, "key": key, "outcome": outcome},
    )


def _put_back(context: AppContext, org: UUID, event_id: UUID, letters: list[Letter]) -> None:
    """The batch ended before these were sent, so they are what they were before it."""
    _record(
        context,
        org,
        """UPDATE marathon.photo_emails m
            SET status=t.status, updated_at=coalesce(t.since,now())
            FROM unnest(CAST(:keys AS bytea[]),CAST(:statuses AS text[]),
              CAST(:sinces AS timestamptz[])) AS t(key,status,since)
            WHERE m.organization_id=:org AND m.event_id=:event AND m.address_key=t.key
              AND m.status='sending'""",
        {
            "org": org,
            "event": event_id,
            "keys": [letter.key for letter in letters],
            "statuses": [letter.otherwise for letter in letters],
            "sinces": [letter.since for letter in letters],
        },
    )


def _record(context: AppContext, org: UUID, statement: str, params: dict[str, Any]) -> bool:
    """Tried again before giving up: an outcome that is never written leaves the organizer
    unsure whether that runner was told."""
    for attempt in range(RECORD_TRIES):
        try:
            with context.db.tenant(org) as session:
                session.execute(text(statement), params)
            return True
        except SQLAlchemyError:
            time.sleep(0.2 * (attempt + 1))
    log.warning("photo email outcome was not recorded")
    return False


# The email --------------------------------------------------------------------------------


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _message(
    context: AppContext,
    letter: Letter,
    event_id: UUID,
    event_name: str,
    organization: str,
    link_key: bytes,
) -> EmailMessage:
    origin = context.config.allowed_origin
    gallery = f"{origin}/events/{event_id}"
    token = stop_token(link_key, letter.key)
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
                why,
                "",
                f"To stop these emails, open this link and press the button. {codes}",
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
        once=True,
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


@lru_cache(maxsize=4)
def _link_key(db: Database) -> bytes:
    """Signs the stop links. It is the database's own and never changes, so it is read once."""
    with Session(db.app) as session, session.begin():
        return bytes(session.execute(text("SELECT marathon.photo_email_link_key()")).scalar_one())


def _signature(link_key: bytes, fields: str) -> bytes:
    return hmac.digest(link_key, fields.encode(), "sha256")


def stop_token(link_key: bytes, address_key: bytes) -> str:
    """Names a hashed address and nothing else, and can only stop these emails to it. It does
    not run out: people open an old email to stop the next one."""
    fields = f"{STOP_VERSION}.{encode(address_key)}"
    return f"{fields}.{encode(_signature(link_key, fields))}"


def stop(context: AppContext, token: str) -> None:
    try:
        fields, signature = token.rsplit(".", 1)
        version, key = fields.split(".")
        address_key, signed = decode(key), decode(signature)
    except ValueError:
        raise denied(404) from None
    if not hmac.compare_digest(_signature(_link_key(context.db), fields), signed) or (
        version != STOP_VERSION or len(address_key) != 32
    ):
        raise denied(404)
    with Session(context.db.app) as session, session.begin():
        session.execute(text("SELECT marathon.stop_photo_emails(:key)"), {"key": address_key})
