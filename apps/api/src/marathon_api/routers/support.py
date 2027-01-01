"""The help message form (P6-063, owner decision 1 January 2027).

One public route: it emails what a visitor typed to the fotosho help address and stores
nothing. The recipient is fixed here, so the route cannot send mail to anyone else, and
the sender gets no automatic email. The visitor's address is only the Reply-To.
"""

import logging
from uuid import UUID

import anyio.to_thread
from anyio import CapacityLimiter
from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from marathon_api.context import AppContext
from marathon_api.deps import ContextDep
from marathon_api.email_sender import EmailMessage
from marathon_api.errors import denied, unavailable
from marathon_api.participant_auth import ParticipantAuth, normalize_email
from marathon_api.routers.participant import SenderDep, SourceDep, require_origin
from marathon_api.schemas_support import SupportMessageRequest

router = APIRouter(prefix="/v1/support")
log = logging.getLogger("marathon.support")

SUPPORT_ADDRESS = "hello@fotosho.co"
WINDOW_SECONDS = 3600
SOURCE_MESSAGES_PER_HOUR = 5
EMAIL_MESSAGES_PER_HOUR = 5
# All senders together: at most 1,440 a day of the account's 50,000 (P6-011), so sign-in codes
# always have room.
TOTAL_MESSAGES_PER_HOUR = 60
# Its own small thread budget: help messages never hold up sign-in codes.
DELIVERY_LIMITER = CapacityLimiter(2)

TOPICS = {
    "photos": "Finding my photos",
    "sign_in": "Signing in",
    "payment": "Payment or download",
    "privacy": "Privacy or removing a photo",
    "other": "Something else",
}


def _within_limits(context: AppContext, source: str, email: str) -> bool:
    limits = ParticipantAuth(context.db, context.credentials)
    # The shared total comes last: a sender over their own limit does not use it up.
    return (
        limits.within_limit(b"support-source", source, WINDOW_SECONDS, SOURCE_MESSAGES_PER_HOUR)
        and limits.within_limit(
            b"support-email", normalize_email(email), WINDOW_SECONDS, EMAIL_MESSAGES_PER_HOUR
        )
        and limits.within_limit(b"support-total", "all", WINDOW_SECONDS, TOTAL_MESSAGES_PER_HOUR)
    )


def _published_name(context: AppContext, event_id: UUID) -> str | None:
    """The event's name through the public directory role, which sees published events only."""
    if context.db.public is None:
        return None
    try:
        with context.db.public.connect() as conn:
            name = conn.scalar(
                text("SELECT name FROM marathon.public_visible_event(:id)"), {"id": event_id}
            )
    except SQLAlchemyError:
        # The name only helps whoever answers; the message still goes out without it.
        return None
    return " ".join(str(name).split()) if name is not None else None


def _event_line(context: AppContext, body: SupportMessageRequest) -> str | None:
    """A published event's own name when the page sent its id, else what was typed."""
    if body.event_id is not None:
        name = _published_name(context, body.event_id)
        if name is not None:
            return f"Event: {name} ({body.event_id})"
    if body.event_name:
        return f"Event (typed by the sender): {body.event_name}"
    return None


def _message(context: AppContext, body: SupportMessageRequest) -> EmailMessage:
    lines = [
        "Sent with the help form on fotosho.co.",
        "Nothing below is checked. Do not share order or photo details until you know who "
        "is asking.",
        "",
        f"From (typed by the sender): {body.email}",
        f"About: {TOPICS[body.topic]}",
        _event_line(context, body),
        f"Bib (typed by the sender): {body.bib_number}" if body.bib_number else None,
        f"Order (sent by the page): {body.order_reference}" if body.order_reference else None,
        "",
        "Message:",
        body.message,
        "",
    ]
    return EmailMessage(
        to=SUPPORT_ADDRESS,
        subject=f"Help form: {TOPICS[body.topic]}",
        text_body="\n".join(line for line in lines if line is not None),
        reply_to=body.email,
    )


@router.post("/messages", status_code=204)
async def send_support_message(
    body: SupportMessageRequest,
    request: Request,
    context: ContextDep,
    sender: SenderDep,
    source: SourceDep,
) -> None:
    require_origin(request, context)
    if not await run_in_threadpool(_within_limits, context, source, body.email):
        raise denied(429)
    message = await run_in_threadpool(_message, context, body)
    try:
        # Waits for the provider, so a message that did not go out is never reported as sent.
        await anyio.to_thread.run_sync(sender.send, message, limiter=DELIVERY_LIMITER)
    except Exception:  # noqa: BLE001 - never log the sender, message or provider detail
        log.warning("help message delivery failed")
        raise unavailable() from None
