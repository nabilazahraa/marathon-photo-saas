from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy.exc import DBAPIError


def denied(status: int = 403) -> HTTPException:
    return HTTPException(status_code=status, detail="Request denied")


def unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="Feature unavailable")


# SQLSTATE -> HTTP status for expected constraint outcomes. Anything else propagates and
# becomes a generic 503 problem; database messages never reach the client.
SQLSTATE_STATUS = {
    "28000": 401,  # expired/invalid identity ticket or identity withdrawn before locking
    "55P03": 503,  # bounded lock wait; entire transaction rolls back
    "57014": 503,  # bounded statement execution; no database detail in response
    "42501": 403,  # insufficient_privilege: not a platform admin, or RLS WITH CHECK refusal
    "P0002": 404,  # no_data_found: unknown or closed organization
    "23503": 404,  # foreign_key_violation: referenced row absent or in another tenant/event
    "22023": 409,  # invalid_parameter_value: forbidden transition, contract not a draft
    "23505": 409,  # unique_violation: duplicate id, slug, code, bib or membership
    "23P01": 409,  # exclusion_violation: (P4-010) an email another runner of the event has
    "23514": 422,  # check_violation
    "22001": 422,  # string_data_right_truncation
}


@contextmanager
def mapped_db_errors() -> Iterator[None]:
    """Wrap a whole transaction (including its commit) to map constraint errors."""
    try:
        yield
    except DBAPIError as exc:
        status = SQLSTATE_STATUS.get(getattr(exc.orig, "sqlstate", None) or "")
        if status is None:
            raise
        raise denied(status) from None
