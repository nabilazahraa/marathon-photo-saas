"""Public event directory (P2-012; FR-PUB-01, FR-PUB-02; decisions S4/S5).

No authentication. Uses only the public LOGIN principal and migration 0005's functions,
which return published events of active organizations with the organizer's name and
slug. No tenant context is set and no private column is reachable.

Gallery mode (P4-002 follow-up): v0.2 stores prepaid as a paid event plus a prepaid flag
(P5-001). Migration 0029's marathon.public_event_prepaid returns which of the listed
published events are prepaid, and P5-006's gallery_modes.derive gives the same free,
prepaid or paid value the staff views show.
"""

import base64
import binascii
import json
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import Connection, Engine, text

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
from marathon_api.gallery_modes import derive
from marathon_api.schemas import PublicEventPage, PublicEventView

router = APIRouter(prefix="/v1")
PAGE_SIZE = 50


def _engine(context: ContextDep) -> Engine:
    if context.db.public is None:
        raise unavailable()
    return context.db.public


def _prepaid(conn: Connection, rows: list[Any]) -> set[UUID]:
    """Which of these published events are prepaid (one query; none for free events)."""
    paid = [row.id for row in rows if row.gallery_mode != "free"]
    if not paid:
        return set()
    return set(
        conn.scalars(
            text("SELECT event_id FROM marathon.public_event_prepaid(:ids)"), {"ids": paid}
        )
    )


def _view(row: Any, prepaid: set[UUID]) -> PublicEventView:
    return PublicEventView(
        id=row.id,
        slug=row.slug,
        name=row.name,
        starts_at=row.starts_at,
        timezone_name=row.timezone_name,
        location_label=row.location_label,
        gallery_mode=derive(row.gallery_mode, row.id in prepaid),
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
        prepaid = _prepaid(conn, page)
    next_cursor = (
        encode_cursor(page[-1].starts_at, page[-1].id) if len(rows) > limit and page else None
    )
    return PublicEventPage(items=[_view(row, prepaid) for row in page], next_cursor=next_cursor)


@router.get("/events/{event_id}", response_model=PublicEventView)
def get_public_event(event_id: UUID, context: ContextDep) -> PublicEventView:
    with _engine(context).connect() as conn:
        row = conn.execute(
            text("SELECT * FROM marathon.public_get_event(:id)"), {"id": event_id}
        ).first()
        if row is None:
            raise denied(404)
        prepaid = _prepaid(conn, [row])
    return _view(row, prepaid)
