"""Participant sign-in and session routes (P4-001, owner decision 7 December 2026).

Sign-in is an emailed 6-digit code: `/auth/challenges` takes event and email (P4-010:
no bib) and always answers with a challenge handle; `/auth/consume` takes that handle and the code
and sets the session cookie. No route creates a session from client identity fields; the
synthetic challenge adapter in marathon_api.participant stays test-only and has no route.
"""

import asyncio
import hmac
import ipaddress
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated

import anyio.to_thread
from anyio import CapacityLimiter
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from marathon_api.context import AppContext
from marathon_api.deps import ContextDep
from marathon_api.email_sender import EmailMessage, EmailSender
from marathon_api.errors import denied, unavailable
from marathon_api.models import ParticipantSession, Registration
from marathon_api.participant import live_session
from marathon_api.participant_auth import SESSION_TTL, OutgoingCode, ParticipantAuth
from marathon_api.schemas import ParticipantView
from marathon_api.schemas_participant import (
    ChallengeHandleView,
    CodeConsumeRequest,
    CodeRequest,
)
from marathon_api.statistics import count

router = APIRouter(prefix="/v1/participant")
log = logging.getLogger("marathon.participant_auth")

SESSION_COOKIE = "participant_session"
# Every challenge and consume response takes at least this long, so the extra work for a
# matched registration (locks, counters, writes) is not visible from outside. The wait is
# asynchronous and holds no worker thread. Email delivery happens after the response.
RESPONSE_FLOOR_SECONDS = 0.35
# SES calls run on their own small thread budget so a slow provider cannot occupy the
# worker threads every other route uses.
DELIVERY_LIMITER = CapacityLimiter(4)

GENERIC_MESSAGE = "If the details match a registration, a sign-in code has been emailed."

SOURCE_HEADER = "x-marathon-client-source"
PROXY_SECRET_HEADER = "x-marathon-proxy-secret"
MAX_SOURCE_LENGTH = 64


async def code_sender(context: ContextDep) -> EmailSender:
    """The configured email sender; without one no code can be sent, so 503."""
    if context.email_sender is None:
        raise unavailable()
    return context.email_sender


async def proxy_secret(context: ContextDep) -> str | None:
    """MARATHON_PARTICIPANT_PROXY_SECRET; unset means forwarded sources are ignored."""
    secret = context.config.participant_proxy_secret
    return secret.get_secret_value() if secret is not None else None


def _source_key(value: str) -> str | None:
    """A forwarded address as a rate-limit key; IPv6 is counted per /64 so one client
    cannot rotate through its own network. Anything that is not an IP address is refused."""
    if not value or len(value) > MAX_SOURCE_LENGTH:
        return None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


async def request_source(
    request: Request, secret: Annotated[str | None, Depends(proxy_secret)]
) -> str:
    """The rate-limit source.

    Behind the load balancer the connected peer is the same for everyone, and browsers
    reach the API through the Next.js server. That server forwards the runner's address in
    SOURCE_HEADER together with the shared proxy secret. A request with the right secret
    but no usable address is refused (503) rather than counted against the shared peer,
    so a misconfigured web server fails loudly. Without the secret, the peer is used.
    """
    if secret:
        supplied = request.headers.get(PROXY_SECRET_HEADER, "")
        if supplied and hmac.compare_digest(supplied.encode(), secret.encode()):
            key = _source_key(request.headers.get(SOURCE_HEADER, "").strip())
            if key is None:
                log.warning("participant sign-in request had the proxy secret but no source")
                raise unavailable()
            return f"client:{key}"
        log.warning("participant sign-in request without the proxy secret; using the peer address")
    return f"peer:{request.client.host if request.client is not None else 'unknown'}"


SenderDep = Annotated[EmailSender, Depends(code_sender)]
SourceDep = Annotated[str, Depends(request_source)]


def require_origin(request: Request, context: AppContext) -> None:
    if request.headers.get("origin") != context.config.allowed_origin:
        raise denied()


def _send(sender: EmailSender, outgoing: OutgoingCode) -> None:
    try:
        sender.send(
            EmailMessage(to=outgoing.to, subject=outgoing.subject(), text_body=outgoing.text_body())
        )
    except Exception:  # noqa: BLE001 - never log the recipient, code or provider detail
        log.warning("participant sign-in code delivery failed")


async def _deliver(sender: EmailSender, outgoing: OutgoingCode) -> None:
    await anyio.to_thread.run_sync(_send, sender, outgoing, limiter=DELIVERY_LIMITER)


async def _with_floor[T](work: Callable[[], Awaitable[T]]) -> T:
    """Runs work and answers no sooner than the floor, whatever the outcome."""
    started = time.monotonic()
    try:
        return await work()
    finally:
        remaining = RESPONSE_FLOOR_SECONDS - (time.monotonic() - started)
        if remaining > 0:
            await asyncio.sleep(remaining)


@router.post("/auth/challenges", status_code=202, response_model=ChallengeHandleView)
async def request_code(
    body: CodeRequest,
    request: Request,
    context: ContextDep,
    background: BackgroundTasks,
    sender: SenderDep,
    source: SourceDep,
) -> ChallengeHandleView:
    async def work() -> ChallengeHandleView:
        require_origin(request, context)
        result = await run_in_threadpool(
            ParticipantAuth(context.db, context.credentials).request_code,
            body.event_id,
            body.registered_email,
            source,
        )
        if result.outgoing is not None:
            background.add_task(_deliver, sender, result.outgoing)
        return ChallengeHandleView(challenge=result.handle, message=GENERIC_MESSAGE)

    return await _with_floor(work)


@router.post("/auth/consume", status_code=204)
async def consume_code(
    body: CodeConsumeRequest,
    request: Request,
    response: Response,
    context: ContextDep,
    background: BackgroundTasks,
    source: SourceDep,
) -> None:
    auth = ParticipantAuth(context.db, context.credentials)

    async def work() -> str:
        require_origin(request, context)
        return await run_in_threadpool(
            auth.consume_code,
            body.challenge,
            body.code,
            source,
        )

    token = await _with_floor(work)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        secure=True,
        httponly=True,
        samesite="strict",
        path="/v1/participant",
    )
    # P6-065: one more sign-in today for this event, after the answer; never who signed in.
    event_id = auth.decode_handle(body.challenge).event_id
    background.add_task(count, context.db, "sign_in", event_id, None)


def participant_token(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE)
    if token is None:
        raise denied(401)
    return token


@router.get("/me", response_model=ParticipantView)
def participant(request: Request, context: ContextDep) -> ParticipantView:
    locator = context.credentials.verify(participant_token(request))
    with context.db.tenant(locator.organization_id) as session:
        scope = live_session(session, locator)
        registration = session.get(Registration, scope.registration_id)
        if registration is None:
            raise denied(401)
        return ParticipantView(
            event_id=scope.event_id,
            registration_id=scope.registration_id,
            bib_number=registration.bib_number,
        )


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, context: ContextDep) -> None:
    require_origin(request, context)
    locator = context.credentials.verify(participant_token(request))
    with context.db.tenant(locator.organization_id) as session:
        # Sign-out revokes even while the event is unpublished, so a captured token cannot
        # come back when the event is published again.
        scope = live_session(session, locator, require_open=False)
        session.execute(
            select(ParticipantSession).where(ParticipantSession.id == scope.id).with_for_update()
        )
        scope.revoked_at = datetime.now(UTC)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/v1/participant",
        secure=True,
        httponly=True,
        samesite="strict",
    )
