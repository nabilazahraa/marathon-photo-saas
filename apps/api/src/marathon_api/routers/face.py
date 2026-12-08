"""P4-003 face search: consents, face enrollments and selfie search.

Every route reads the participant from the signed session cookie and its live session
row (organization, event, registration); no route takes an identity field from the
client. Mutations also require the configured Origin. Refusals answer with the standard
problem body plus a fixed ``reason``; no face id, similarity value, selfie or provider
detail is ever returned or logged. Registered in main.py by the P4-P6 shared contract.
"""

import asyncio
import json
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from marathon_api.context import AppContext
from marathon_api.deps import ContextDep
from marathon_api.errors import denied, mapped_db_errors, unavailable
from marathon_api.face import service
from marathon_api.face.image import MAX_SELFIE_BYTES, InvalidSelfie, normalize_selfie
from marathon_api.face.service import FaceRefused
from marathon_api.face.settings import FaceSettings, face_settings
from marathon_api.http import problem
from marathon_api.models import ParticipantSession
from marathon_api.participant import Locator, live_session
from marathon_api.routers.participant import SESSION_COOKIE
from marathon_api.schemas_face import (
    FaceConsentRequest,
    FaceConsentState,
    FaceConsentsView,
    FaceEnrollmentView,
    FaceSearchView,
)
from marathon_api.worker.face_provider import RekognitionFaceProvider, SelfieProvider

router = APIRouter(prefix="/v1/participant")

REFUSED: dict[int | str, dict[str, Any]] = {
    409: {"description": "Refused; the body carries a reason code"},
    429: {"description": "Rate limited per registration"},
    503: {"description": "Face search is not available for this event"},
}


# Concurrent selfie decodes per API process; each holds at most a 12 MP image.
# Waiting requests poll asynchronously, so they hold no threadpool thread.
_DECODE_SLOTS = threading.BoundedSemaphore(2)


async def _decode(content_type: str, data: bytes) -> bytes:
    while not _DECODE_SLOTS.acquire(blocking=False):
        await asyncio.sleep(0.05)
    try:
        return await run_in_threadpool(normalize_selfie, content_type, data)
    finally:
        _DECODE_SLOTS.release()


def settings_dep() -> FaceSettings:
    return face_settings()


SettingsDep = Annotated[FaceSettings, Depends(settings_dep)]


@lru_cache(maxsize=4)
def _rekognition(region: str) -> RekognitionFaceProvider:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    client = boto3.client(
        "rekognition",
        region_name=region,
        config=Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"max_attempts": 2},
            ignore_configured_endpoint_urls=True,
        ),
    )
    return RekognitionFaceProvider(client)


def provider_dep(request: Request, context: ContextDep, settings: SettingsDep) -> SelfieProvider:
    """Injected only in test (app.state.face_provider); Rekognition when configured."""
    injected = getattr(request.app.state, "face_provider", None)
    if injected is not None:
        if context.config.environment != "test":
            raise unavailable()
        return injected  # type: ignore[no-any-return]
    if settings.provider != "rekognition":
        raise unavailable()
    return _rekognition(context.config.aws_region)


ProviderDep = Annotated[SelfieProvider, Depends(provider_dep)]


def refusal(request: Request, exc: FaceRefused) -> JSONResponse:
    base = problem(request, exc.status)
    content = json.loads(bytes(base.body))
    content["reason"] = exc.reason
    return JSONResponse(
        status_code=exc.status, media_type="application/problem+json", content=content
    )


def _locator(request: Request, context: AppContext, *, mutation: bool) -> Locator:
    if mutation and request.headers.get("origin") != context.config.allowed_origin:
        raise denied()
    token = request.cookies.get(SESSION_COOKIE)
    if token is None:
        raise denied(401)
    return context.credentials.verify(token)


@contextmanager
def _scope(context: AppContext, locator: Locator) -> Iterator[tuple[Session, ParticipantSession]]:
    with mapped_db_errors(), context.db.tenant(locator.organization_id) as session:
        yield session, live_session(session, locator)


class _Tenant:
    """Opens a fresh tenant transaction and re-reads the live session in each one."""

    def __init__(self, context: AppContext, locator: Locator):
        self.context, self.locator = context, locator

    def __call__(self) -> AbstractContextManager[Session]:
        return self.context.db.tenant(self.locator.organization_id)

    def scope(self, session: Session) -> ParticipantSession:
        return live_session(session, self.locator)


def _refusals(request: Request, work: Any) -> Any:
    try:
        return work()
    except FaceRefused as exc:
        return refusal(request, exc)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "P0001":
            return refusal(request, FaceRefused("search_rejected"))
        raise


def _consents(
    session: Session, scope: ParticipantSession, settings: FaceSettings
) -> FaceConsentsView:
    states = []
    kinds: tuple[service.ConsentKind, ...] = ("face_enrollment", "face_search")
    for kind in kinds:
        row = service.latest_consent(session, scope, kind)
        states.append(
            FaceConsentState(
                consent_kind=kind,
                action=None if row is None else row["action"],
                policy_version=None if row is None else row["policy_version"],
                recorded_at=None if row is None else row["recorded_at"],
            )
        )
    available = (
        settings.match_threshold is not None
        and service.search_collection(session, scope) is not None
    )
    return FaceConsentsView(
        current_policy_version=settings.consent_policy_version,
        face_search_available=available,
        consents=states,
    )


@router.get("/consents", response_model=FaceConsentsView)
def get_consents(request: Request, context: ContextDep, settings: SettingsDep) -> FaceConsentsView:
    locator = _locator(request, context, mutation=False)
    with _scope(context, locator) as (session, scope):
        return _consents(session, scope, settings)


@router.post("/consents", response_model=FaceConsentsView, status_code=201, responses=REFUSED)
def post_consent(
    body: FaceConsentRequest, request: Request, context: ContextDep, settings: SettingsDep
) -> Any:
    locator = _locator(request, context, mutation=True)

    def work() -> FaceConsentsView:
        with _scope(context, locator) as (session, scope):
            service.record_consent(
                session, scope, settings, body.consent_kind, body.action, body.policy_version
            )
            return _consents(session, scope, settings)

    return _refusals(request, work)


@router.get("/face-enrollments", response_model=FaceEnrollmentView)
def get_enrollment(request: Request, context: ContextDep) -> FaceEnrollmentView:
    locator = _locator(request, context, mutation=False)
    with _scope(context, locator) as (session, scope):
        return FaceEnrollmentView(status=service.enrollment_status(session, scope))  # type: ignore[arg-type]


async def _read_selfie(request: Request) -> tuple[str, bytes]:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > MAX_SELFIE_BYTES):
        raise denied(413)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_SELFIE_BYTES:
            raise denied(413)
        chunks.append(chunk)
    return content_type, b"".join(chunks)


@router.post(
    "/face-enrollments",
    response_model=FaceEnrollmentView,
    status_code=201,
    responses={**REFUSED, 413: {"description": "Selfie larger than 4 MiB"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                "image/png": {"schema": {"type": "string", "format": "binary"}},
            },
        }
    },
)
async def post_enrollment(
    request: Request, context: ContextDep, settings: SettingsDep, provider: ProviderDep
) -> Any:
    locator = _locator(request, context, mutation=True)
    tenant = _Tenant(context, locator)

    def precheck() -> None:
        with mapped_db_errors(), tenant() as session:
            service.precheck_enrollment(session, tenant.scope(session), settings)

    # Live session, consent, one-face and rate-limit refusals come before any decoding,
    # and decoding runs off the event loop with a small concurrency cap.
    refused = await run_in_threadpool(_refusals, request, precheck)
    if refused is not None:
        return refused
    content_type, data = await _read_selfie(request)
    try:
        image = await _decode(content_type, data)
    except InvalidSelfie:
        raise denied(422) from None
    finally:
        del data

    def work() -> FaceEnrollmentView:
        with mapped_db_errors():
            service.enroll(tenant, tenant.scope, settings, image, provider)
        return FaceEnrollmentView(status="active")

    return await run_in_threadpool(_refusals, request, work)


@router.post(
    "/face-search/queries", response_model=FaceSearchView, status_code=201, responses=REFUSED
)
def post_search(
    request: Request, context: ContextDep, settings: SettingsDep, provider: ProviderDep
) -> Any:
    locator = _locator(request, context, mutation=True)
    tenant = _Tenant(context, locator)

    def work() -> FaceSearchView:
        with mapped_db_errors():
            result = service.search(tenant, tenant.scope, settings, provider)
        return FaceSearchView(
            search_id=result.search_id,
            status=result.status,  # type: ignore[arg-type]
            match_count=result.match_count,
            photo_ids=list(result.photo_ids),
        )

    return _refusals(request, work)


@router.get("/face-search/requests/{search_id}", response_model=FaceSearchView)
def get_search(search_id: UUID, request: Request, context: ContextDep) -> Any:
    locator = _locator(request, context, mutation=False)

    def work() -> FaceSearchView:
        with _scope(context, locator) as (session, scope):
            row = service.search_status(session, scope, search_id)
            return FaceSearchView(
                search_id=row["id"],
                status=row["status"],
                match_count=row["result_count"],
                requested_at=row["requested_at"],
                processed_at=row["processed_at"],
            )

    return _refusals(request, work)
