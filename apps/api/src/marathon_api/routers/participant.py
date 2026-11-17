from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
from marathon_api.models import ParticipantSession, Registration
from marathon_api.participant import SyntheticChallengeAdapter, live_session
from marathon_api.schemas import ChallengeRequest, ConsumeRequest, ParticipantView

router = APIRouter(prefix="/v1/participant")


@router.post("/auth/challenges", status_code=202)
def challenge(body: ChallengeRequest) -> dict[str, str]:
    # Generic acknowledgement only: S6/S11 and email delivery belong to Phase 4.
    return {"message": "If the provided registration can be verified, check the registered email."}


@router.post("/auth/consume", status_code=204)
def consume(body: ConsumeRequest, response: Response, context: ContextDep) -> None:
    if context.config.environment != "test":
        raise unavailable()
    token = SyntheticChallengeAdapter(context.db, context.config).consume(body.token)
    response.set_cookie(
        "participant_session",
        token,
        max_age=3600,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/v1/participant",
    )


def participant_token(request: Request) -> str:
    token = request.cookies.get("participant_session")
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
    if request.headers.get("origin") != context.config.allowed_origin:
        raise denied()
    locator = context.credentials.verify(participant_token(request))
    with context.db.tenant(locator.organization_id) as session:
        scope = live_session(session, locator)
        session.execute(
            select(ParticipantSession).where(ParticipantSession.id == scope.id).with_for_update()
        )
        scope.revoked_at = datetime.now(UTC)
    response.delete_cookie(
        "participant_session",
        path="/v1/participant",
        secure=True,
        httponly=True,
        samesite="strict",
    )
