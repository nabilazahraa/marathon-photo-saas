"""Participant sign-in and session routes (P4-001, owner decision 7 December 2026).

Sign-in is an emailed 6-digit code: `/auth/challenges` takes event, bib and email and
always answers with a challenge handle; `/auth/consume` takes that handle and the code
and sets the session cookie. No route creates a session from client identity fields; the
synthetic challenge adapter in marathon_api.participant stays test-only and has no route.
"""

import hmac
import logging
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy import select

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

router = APIRouter(prefix="/v1/participant")
log = logging.getLogger("marathon.participant_auth")

SESSION_COOKIE = "participant_session"
# Every challenge response takes at least this long, so the extra work of a matched
# request (one insert, one update, one audit row) is not visible from outside. Email
# delivery happens after the response.
RESPONSE_FLOOR_SECONDS = 0.35
GENERIC_MESSAGE = "If the details match a registration, a sign-in code has been emailed."

SOURCE_HEADER = "x-marathon-client-source"
PROXY_SECRET_HEADER = "x-marathon-proxy-secret"
MAX_SOURCE_LENGTH = 64


def code_sender(context: ContextDep) -> EmailSender:
    """The configured email sender; without one no code can be sent, so 503."""
    if context.email_sender is None:
        raise unavailable()
    return context.email_sender


def proxy_secret() -> str | None:
    """No proxy secret setting exists yet (requested from the shared contract), so
    forwarded sources are ignored and the connected peer is used."""
    return None


def request_source(request: Request, secret: Annotated[str | None, Depends(proxy_secret)]) -> str:
    """The rate-limit source.

    Behind the load balancer the connected peer is the same for everyone, and browsers
    reach the API through the Next.js server. That server forwards the browser address in
    SOURCE_HEADER, trusted only together with the shared proxy secret. Otherwise the
    connected peer is used.
    """
    if secret:
        supplied = request.headers.get(PROXY_SECRET_HEADER, "")
        forwarded = request.headers.get(SOURCE_HEADER, "").strip()
        if (
            hmac.compare_digest(supplied.encode(), secret.encode())
            and forwarded
            and len(forwarded) <= MAX_SOURCE_LENGTH
        ):
            return f"client:{forwarded}"
    return f"peer:{request.client.host if request.client is not None else 'unknown'}"


SenderDep = Annotated[EmailSender, Depends(code_sender)]
SourceDep = Annotated[str, Depends(request_source)]


def require_origin(request: Request, context: AppContext) -> None:
    if request.headers.get("origin") != context.config.allowed_origin:
        raise denied()


def _deliver(sender: EmailSender, outgoing: OutgoingCode) -> None:
    try:
        sender.send(
            EmailMessage(to=outgoing.to, subject=outgoing.subject(), text_body=outgoing.text_body())
        )
    except Exception:  # noqa: BLE001 - never log the recipient, code or provider detail
        log.warning("participant sign-in code delivery failed")


@router.post("/auth/challenges", status_code=202, response_model=ChallengeHandleView)
def request_code(
    body: CodeRequest,
    request: Request,
    context: ContextDep,
    background: BackgroundTasks,
    sender: SenderDep,
    source: SourceDep,
) -> ChallengeHandleView:
    started = time.monotonic()
    try:
        require_origin(request, context)
        result = ParticipantAuth(context.db, context.credentials).request_code(
            body.event_id, body.bib_number, body.registered_email, source
        )
        if result.outgoing is not None:
            background.add_task(_deliver, sender, result.outgoing)
        return ChallengeHandleView(challenge=result.handle, message=GENERIC_MESSAGE)
    finally:
        remaining = RESPONSE_FLOOR_SECONDS - (time.monotonic() - started)
        if remaining > 0:
            time.sleep(remaining)


@router.post("/auth/consume", status_code=204)
def consume_code(
    body: CodeConsumeRequest,
    request: Request,
    response: Response,
    context: ContextDep,
    source: SourceDep,
) -> None:
    require_origin(request, context)
    token = ParticipantAuth(context.db, context.credentials).consume_code(
        body.challenge, body.code, source
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        secure=True,
        httponly=True,
        samesite="strict",
        path="/v1/participant",
    )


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
        scope = live_session(session, locator)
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
