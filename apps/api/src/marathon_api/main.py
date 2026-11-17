import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint

from marathon_api.auth import (
    CognitoVerifier,
    Staff,
    StaffVerifier,
    authorize_event,
    membership,
    resolve_staff,
)
from marathon_api.database import Database
from marathon_api.errors import denied, unavailable
from marathon_api.models import Assignment, Event, ParticipantSession, Registration
from marathon_api.participant import Credentials, SyntheticChallengeAdapter, live_session
from marathon_api.schemas import (
    ChallengeRequest,
    ConsumeRequest,
    EventList,
    EventView,
    OrganizationList,
    OrganizationView,
    ParticipantView,
)
from marathon_api.settings import Settings

log = logging.getLogger("marathon.requests")
bearer = HTTPBearer(auto_error=False)
CODES = {
    400: "invalid_request",
    401: "invalid_identity",
    403: "insufficient_permission",
    404: "resource_not_found",
    409: "resource_conflict",
    422: "invalid_request",
    429: "rate_limited",
    503: "feature_unavailable",
}


def create_app(
    settings: Settings | None = None, *, verifier: StaffVerifier | None = None
) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    if verifier is not None and config.environment != "test":
        raise RuntimeError("Injected identity verifiers are test-only")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    db = Database(config)
    staff_verifier = verifier or CognitoVerifier(config.cognito_issuer, config.cognito_client_id)
    credentials = Credentials(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            db.verify()
            yield
        finally:
            db.close()

    app = FastAPI(title="Marathon Photo API", version="0.1.0", lifespan=lifespan)
    app.state.db = db

    def problem(request: Request, status: int) -> JSONResponse:
        code = CODES.get(status, "internal_error")
        return JSONResponse(
            status_code=status,
            media_type="application/problem+json",
            content={
                "status": status,
                "title": code.replace("_", " ").capitalize(),
                "code": code,
                "requestId": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return problem(request, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(request, 422)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return problem(request, 503)

    @app.middleware("http")
    async def request_logging(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.request_id = str(uuid4())
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            response = problem(request, 500)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        # Deliberately no URL, query, request body, headers, cookies, or exception text.
        log.info(
            json.dumps(
                {
                    "requestId": request.state.request_id,
                    "method": request.method,
                    "status": response.status_code,
                    "durationMs": round((time.monotonic() - started) * 1000),
                }
            )
        )
        return response

    def staff(auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Staff:
        if auth is None or auth.scheme.lower() != "bearer":
            raise denied(401)
        return resolve_staff(db, staff_verifier.verify(auth.credentials))

    StaffDep = Annotated[Staff, Depends(staff)]

    def selected_org(actor: Staff, selector: UUID) -> UUID:
        # Return the server-resolved UUID, not the selector, before opening a tenant transaction.
        for organization_id in actor.organizations:
            if organization_id == selector:
                return organization_id
        raise denied()

    def event_scope(actor: Staff, event_id: UUID, capability: str) -> tuple[UUID, EventView]:
        # No client tenant hint is needed for UUID event routes. Search only resolved memberships.
        for organization_id in sorted(actor.organizations):
            with db.tenant(organization_id) as session:
                member = membership(session, actor, organization_id)
                if session.get(Event, event_id) is not None:
                    event = authorize_event(session, member, event_id, capability)
                    return organization_id, EventView.model_validate(event)
        raise denied(404)

    @app.get("/health/live")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready() -> dict[str, str]:
        try:
            db.verify()
        except (SQLAlchemyError, RuntimeError):
            raise unavailable() from None
        return {"status": "ready"}

    @app.get("/v1/organizer/organizations", response_model=OrganizationList)
    def organizations(actor: StaffDep) -> OrganizationList:
        items = []
        for organization_id in sorted(actor.organizations):
            with db.tenant(organization_id) as session:
                member = membership(session, actor, organization_id)
                name = session.scalar(
                    text("SELECT name FROM marathon.organizations WHERE id=:id"),
                    {"id": organization_id},
                )
                items.append(
                    OrganizationView(
                        organization_id=organization_id,
                        organization_name=str(name),
                        role=member.role,
                    )
                )
        return OrganizationList(items=items)

    @app.get("/v1/organizer/events", response_model=EventList)
    def events(
        actor: StaffDep,
        organization_id: Annotated[UUID, Query(alias="organizationId")],
        cursor: UUID | None = None,
    ) -> EventList:
        organization_id = selected_org(actor, organization_id)
        with db.tenant(organization_id) as session:
            member = membership(session, actor, organization_id)
            query = select(Event).where(Event.organization_id == organization_id)
            if member.role not in {"owner", "admin"}:
                query = query.join(
                    Assignment,
                    (Assignment.event_id == Event.id)
                    & (Assignment.organization_id == Event.organization_id),
                ).where(Assignment.membership_id == member.id, Assignment.status == "active")
            if cursor:
                query = query.where(Event.id > cursor)
            rows = list(session.scalars(query.order_by(Event.id).limit(101)))
            return EventList(
                items=[EventView.model_validate(row) for row in rows[:100]],
                next_cursor=str(rows[99].id) if len(rows) > 100 else None,
            )

    @app.get("/v1/organizer/events/{event_id}", response_model=EventView)
    def event(event_id: UUID, actor: StaffDep) -> EventView:
        return event_scope(actor, event_id, "metadata")[1]

    # Permission checks remain real even where later-phase capabilities are unavailable.
    @app.post("/v1/organizer/events/{event_id}/registrations/imports")
    def roster(event_id: UUID, actor: StaffDep) -> None:
        event_scope(actor, event_id, "roster")
        raise unavailable()

    @app.get("/v1/organizer/events/{event_id}/orders")
    def orders(event_id: UUID, actor: StaffDep) -> None:
        event_scope(actor, event_id, "billing")
        raise unavailable()

    @app.post("/v1/organizer/events/{event_id}/upload-batches")
    def upload(event_id: UUID, actor: StaffDep) -> None:
        event_scope(actor, event_id, "upload")
        raise unavailable()

    @app.post("/v1/participant/auth/challenges", status_code=202)
    def challenge(body: ChallengeRequest) -> dict[str, str]:
        # Generic acknowledgement only: S6/S11 and email delivery belong to Phase 4.
        return {
            "message": "If the provided registration can be verified, check the registered email."
        }

    @app.post("/v1/participant/auth/consume", status_code=204)
    def consume(body: ConsumeRequest, response: Response) -> None:
        if config.environment != "test":
            raise unavailable()
        token = SyntheticChallengeAdapter(db, config).consume(body.token)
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

    @app.get("/v1/participant/me", response_model=ParticipantView)
    def participant(request: Request) -> ParticipantView:
        locator = credentials.verify(participant_token(request))
        with db.tenant(locator.organization_id) as session:
            scope = live_session(session, locator)
            registration = session.get(Registration, scope.registration_id)
            if registration is None:
                raise denied(401)
            return ParticipantView(
                event_id=scope.event_id,
                registration_id=scope.registration_id,
                bib_number=registration.bib_number,
            )

    @app.post("/v1/participant/auth/logout", status_code=204)
    def logout(request: Request, response: Response) -> None:
        if request.headers.get("origin") != config.allowed_origin:
            raise denied()
        locator = credentials.verify(participant_token(request))
        with db.tenant(locator.organization_id) as session:
            scope = live_session(session, locator)
            session.execute(
                select(ParticipantSession)
                .where(ParticipantSession.id == scope.id)
                .with_for_update()
            )
            scope.revoked_at = datetime.now(UTC)
        response.delete_cookie(
            "participant_session",
            path="/v1/participant",
            secure=True,
            httponly=True,
            samesite="strict",
        )

    return app
