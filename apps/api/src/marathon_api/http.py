"""Problem responses, exception handlers and privacy-preserving request logs."""

import json
import logging
import time
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

log = logging.getLogger("marathon.requests")
CODES = {
    400: "invalid_request",
    401: "invalid_identity",
    403: "insufficient_permission",
    404: "resource_not_found",
    405: "method_not_allowed",
    409: "resource_conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "invalid_request",
    429: "rate_limited",
    503: "feature_unavailable",
}


def configure_logging() -> None:
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def problem(request: Request, status: int, headers: dict[str, str] | None = None) -> JSONResponse:
    code = CODES.get(status, "internal_error")
    return JSONResponse(
        status_code=status,
        headers=headers,
        media_type="application/problem+json",
        content={
            "status": status,
            "title": code.replace("_", " ").capitalize(),
            "code": code,
            "requestId": getattr(request.state, "request_id", str(uuid4())),
        },
    )


async def http_error(request: Request, exc: Exception) -> JSONResponse:
    # Starlette's base class also covers routing errors (unknown path 404, wrong method 405),
    # so every error uses the problem format. Only the Allow header is passed through.
    assert isinstance(exc, HTTPException)
    allow = (exc.headers or {}).get("Allow")
    return problem(request, exc.status_code, {"Allow": allow} if allow else None)


async def validation_error(request: Request, exc: Exception) -> JSONResponse:
    return problem(request, 422)


async def database_error(request: Request, exc: Exception) -> JSONResponse:
    return problem(request, 503)


async def request_logging(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request.state.request_id = str(uuid4())
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Exception:
        response = problem(request, 500)
    response.headers["X-Request-ID"] = request.state.request_id
    # Nothing is cached, except a successful answer from a route that marked the request
    # publicly cacheable and set its own public policy (published event branding images).
    cacheable = getattr(request.state, "public_cacheable", False) and response.status_code == 200
    if not (cacheable and response.headers.get("Cache-Control", "").startswith("public, ")):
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


def install(app: FastAPI) -> None:
    configure_logging()
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(SQLAlchemyError, database_error)
    app.middleware("http")(request_logging)
