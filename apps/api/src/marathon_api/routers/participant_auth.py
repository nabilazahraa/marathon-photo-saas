"""P4-001 participant sign-in routes: request an emailed code, submit it.

Not registered yet: the shared-contract PR has not merged. After it merges these two
handlers replace the stub `challenge` and `consume` handlers in routers/participant.py
(the contract gives P4-001 no new router), `code_delivery` reads the contract's email
sender and `proxy_secret` reads a setting. `/me` and `/auth/logout` stay in
routers/participant.py.
"""

import hmac
import logging
import time
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
from marathon_api.participant_auth import SESSION_TTL, OutgoingCode, ParticipantAuth
from marathon_api.schemas_participant_auth import (
    ChallengeHandleView,
    CodeConsumeRequest,
    CodeRequest,
)

router = APIRouter(prefix="/v1/participant")
log = logging.getLogger("marathon.participant_auth")

# Every challenge response takes at least this long, so the extra work of a matched
# request (one insert, one update, one audit row) is not visible from outside. Email
# delivery happens after the response.
RESPONSE_FLOOR_SECONDS = 0.35
GENERIC_MESSAGE = "If the details match a registration, a sign-in code has been emailed."

CodeDelivery = Callable[[OutgoingCode], None]


def code_delivery(context: ContextDep) -> CodeDelivery:
    """Placeholder until the contract's AppContext.email_sender exists: no sender, 503."""
    raise unavailable()


SOURCE_HEADER = "x-marathon-client-source"
PROXY_SECRET_HEADER = "x-marathon-proxy-secret"
MAX_SOURCE_LENGTH = 64


def proxy_secret() -> str | None:
    """Placeholder until a setting exists: no secret, so forwarded sources are ignored."""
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


SourceDep = Annotated[str, Depends(request_source)]


def require_origin(request: Request, context: ContextDep) -> None:
    if request.headers.get("origin") != context.config.allowed_origin:
        raise denied()


def _deliver(delivery: CodeDelivery, outgoing: OutgoingCode) -> None:
    try:
        delivery(outgoing)
    except Exception:  # noqa: BLE001 - never log the recipient, code or provider detail
        log.warning("participant sign-in code delivery failed")


@router.post("/auth/challenges", status_code=202, response_model=ChallengeHandleView)
def request_code(
    body: CodeRequest,
    request: Request,
    context: ContextDep,
    background: BackgroundTasks,
    delivery: Annotated[CodeDelivery, Depends(code_delivery)],
    source: SourceDep,
) -> ChallengeHandleView:
    started = time.monotonic()
    try:
        require_origin(request, context)
        result = ParticipantAuth(context.db, context.credentials).request_code(
            body.event_id, body.bib_number, body.registered_email, source
        )
        if result.outgoing is not None:
            background.add_task(_deliver, delivery, result.outgoing)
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
        "participant_session",
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        secure=True,
        httponly=True,
        samesite="strict",
        path="/v1/participant",
    )
