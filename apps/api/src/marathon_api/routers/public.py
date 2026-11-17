"""Public event directory (P2-012; FR-PUB-01, FR-PUB-02; decisions S4/S5).

No authentication. Uses only the public LOGIN principal and migration 0005's functions,
which return published events of active organizations with the organizer's name and
slug. No tenant context is set and no private column is reachable.
"""

import base64
import binascii
import json
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import Engine, text

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
from marathon_api.schemas import PublicEventPage, PublicEventView

router = APIRouter(prefix="/v1")
PAGE_SIZE = 50


def _engine(context: ContextDep) -> Engine:
    if context.db.public is None:
        raise unavailable()
    return context.db.public


def _view(row: Any) -> PublicEventView:
    return PublicEventView(
        id=row.id,
        slug=row.slug,
        name=row.name,
        starts_at=row.starts_at,
        timezone_name=row.timezone_name,
        location_label=row.location_label,
        gallery_mode=row.gallery_mode,
        published_at=row.published_at,
        brand_primary_color=row.brand_primary_color,
        organizer_name=row.organization_name,
        organizer_slug=row.organization_slug,
    )


def encode_cursor(starts_at: datetime | None, event_id: UUID) -> str:
    raw = json.dumps({"s": starts_at.isoformat() if starts_at else None, "i": str(event_id)})
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime | None, UUID]:
    """An opaque keyset position. It is an ordering boundary, never an access capability."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        starts = datetime.fromisoformat(data["s"]) if data["s"] is not None else None
        return starts, UUID(data["i"])
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError):
        raise denied(422) from None


@router.get("/events", response_model=PublicEventPage)
def list_public_events(
    context: ContextDep,
    name: Annotated[str | None, Query(max_length=100)] = None,
    starts_from: Annotated[datetime | None, Query(alias="startsFrom")] = None,
    starts_before: Annotated[datetime | None, Query(alias="startsBefore")] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE)] = PAGE_SIZE,
) -> PublicEventPage:
    engine = _engine(context)
    after_starts, after_id = decode_cursor(cursor) if cursor else (None, None)
    query = (name or "").strip() or None
    with engine.connect() as conn:
        rows = list(
            conn.execute(
                text(
                    "SELECT * FROM marathon.public_list_events("
                    ":q, :starts_from, :starts_before, :after_starts, :after_id, :limit)"
                ),
                {
                    "q": query,
                    "starts_from": starts_from,
                    "starts_before": starts_before,
                    "after_starts": after_starts,
                    "after_id": after_id,
                    "limit": limit + 1,
                },
            )
        )
    page = rows[:limit]
    next_cursor = (
        encode_cursor(page[-1].starts_at, page[-1].id) if len(rows) > limit and page else None
    )
    return PublicEventPage(items=[_view(row) for row in page], next_cursor=next_cursor)


@router.get("/events/{event_id}", response_model=PublicEventView)
def get_public_event(event_id: UUID, context: ContextDep) -> PublicEventView:
    with _engine(context).connect() as conn:
        row = conn.execute(
            text("SELECT * FROM marathon.public_get_event(:id)"), {"id": event_id}
        ).first()
    if row is None:
        raise denied(404)
    return _view(row)
