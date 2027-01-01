"""Public event directory (P2-012; FR-PUB-01, FR-PUB-02; decisions S4/S5).

No authentication. Uses only the public LOGIN principal and migration 0005's functions,
which return published events of active organizations with the organizer's name and
slug. No tenant context is set and no private column is reachable.

Gallery mode (P4-002 follow-up): v0.2 stores prepaid as a paid event plus a prepaid flag
(P5-001). Migration 0029's marathon.public_event_prepaid returns which of the listed
published events are prepaid, and P5-006's gallery_modes.derive gives the same free,
prepaid or paid value the staff views show.

Approval (migration 0040): the directory lists approved events only, and the images are the
approved ones. An event that waits still opens by its id. A hidden event is absent everywhere.

Event branding (migration 0035): marathon.public_approved_branding says whether each listed
event has a logo or cover and gives a short version per image (a digest, never the key).
GET /v1/events/{id}/branding/{kind} streams a published event's image without
authentication; a draft, archived or unknown event, an unknown kind and a missing image
all answer the same 404. The object key stays inside this module.
"""

import base64
import binascii
import hashlib
import json
import threading
from collections import OrderedDict
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import Connection, Engine, text

from marathon_api.deps import ContextDep
from marathon_api.errors import denied, unavailable
from marathon_api.gallery_modes import derive
from marathon_api.routers.events import branding_storage
from marathon_api.schemas import PublicEventPage, PublicEventView
from marathon_api.storage import (
    CONTENT_TYPES,
    InvalidStorageInput,
    StorageError,
    StorageNotFound,
)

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


Versions = dict[UUID, tuple[str | None, str | None]]
# A versioned URL never changes content (a new upload gives a new version), so a browser may
# keep it for a year. Shared caches keep it a day at most, so a removed image, or an event taken
# back to draft, stops being served from a CDN within a day (nothing purges it sooner).
# Without the current version the answer may change at any upload.
IMMUTABLE = "public, max-age=31536000, s-maxage=86400, immutable"
SHORT = "public, max-age=300"
BRANDING_KINDS = frozenset({"logo", "cover"})


class ImageCache:
    """Recently served public images, by object key, bounded by total bytes (LRU).

    A key names one upload forever (a new upload gets a new key), so a cached copy is never
    stale. The database lookup still runs on every request, so a removed image or an event
    taken back to draft is refused before this cache is consulted. It keeps unversioned or
    cache-busting requests (a random `v`) from turning into one storage read each."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self._items: OrderedDict[str, bytes] = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, key: str) -> bytes | None:
        with self._lock:
            data = self._items.get(key)
            if data is not None:
                self._items.move_to_end(key)
            return data

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._size = 0

    def put(self, key: str, data: bytes) -> None:
        if len(data) > self.max_bytes:
            return
        with self._lock:
            if key in self._items:
                return
            self._items[key] = data
            self._size += len(data)
            while self._size > self.max_bytes:
                _, dropped = self._items.popitem(last=False)
                self._size -= len(dropped)


def servable_extension(key: str, org: UUID, event_id: UUID, kind: str) -> str | None:
    """The file extension when `key` is this event's image of this kind, else None.

    Whatever the row holds, only a file directly under branding/{org}/{event}/ named for the
    requested kind, with a known image extension, is streamed to the public: never a key
    outside branding/ (a preview, say), of another kind, or deeper in the tree."""
    folder = f"branding/{org}/{event_id}/"
    name = key.removeprefix(folder)
    extension = name.rsplit(".", 1)[-1]
    if (
        not key.startswith(folder)
        or not name.startswith(f"{kind}-")
        or "/" in name
        or "." not in name
        or extension not in CONTENT_TYPES
    ):
        return None
    return extension


# 32 MiB: at least 16 of the largest images (2 MiB), typically far more.
PUBLIC_IMAGES = ImageCache(32 * 1024 * 1024)


def _branding(conn: Connection, rows: list[Any]) -> Versions:
    """Logo and cover versions of these published events (one query)."""
    if not rows:
        return {}
    found = conn.execute(
        text("SELECT * FROM marathon.public_approved_branding(:ids)"),
        {"ids": [row.id for row in rows]},
    )
    return {row.event_id: (row.logo_version, row.cover_version) for row in found}


def _view(row: Any, prepaid: set[UUID], versions: Versions) -> PublicEventView:
    logo, cover = versions.get(row.id, (None, None))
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
        has_logo=logo is not None,
        has_cover=cover is not None,
        logo_version=logo,
        cover_version=cover,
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
                    "SELECT * FROM marathon.public_directory_page("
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
        versions = _branding(conn, page)
    next_cursor = (
        encode_cursor(page[-1].starts_at, page[-1].id) if len(rows) > limit and page else None
    )
    return PublicEventPage(
        items=[_view(row, prepaid, versions) for row in page], next_cursor=next_cursor
    )


@router.get("/events/{event_id}", response_model=PublicEventView)
def get_public_event(event_id: UUID, context: ContextDep) -> PublicEventView:
    with _engine(context).connect() as conn:
        row = conn.execute(
            text("SELECT * FROM marathon.public_visible_event(:id)"), {"id": event_id}
        ).first()
        if row is None:
            raise denied(404)
        prepaid = _prepaid(conn, [row])
        versions = _branding(conn, [row])
    return _view(row, prepaid, versions)


@router.get("/events/{event_id}/branding/{kind}")
def get_public_event_branding(
    event_id: UUID,
    kind: str,
    request: Request,
    context: ContextDep,
    v: Annotated[str | None, Query(max_length=32)] = None,
) -> Response:
    """A published event's logo or cover. `v` is the version from the event view.

    An unknown kind is a 404 like a missing image, not a validation error."""
    if kind not in BRANDING_KINDS:
        raise denied(404)
    with _engine(context).connect() as conn:
        found = conn.execute(
            text("SELECT * FROM marathon.public_approved_branding_object(:id, :kind)"),
            {"id": event_id, "kind": kind},
        ).first()
    if found is None:
        raise denied(404)
    key: str = found.object_key
    extension = servable_extension(key, found.organization_id, event_id, kind)
    if extension is None:
        raise denied(404)
    data = PUBLIC_IMAGES.get(key)
    if data is None:
        storage = branding_storage(context, found.organization_id, event_id)
        try:
            data = storage.get(key)
        except (FileNotFoundError, StorageNotFound, InvalidStorageInput):
            raise denied(404) from None
        except StorageError:
            raise unavailable() from None
        PUBLIC_IMAGES.put(key, data)
    request.state.public_cacheable = True
    current = hashlib.md5(key.encode(), usedforsecurity=False).hexdigest()[:16]
    return Response(
        content=data,
        media_type=CONTENT_TYPES[extension],
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
            "Cache-Control": IMMUTABLE if v == current else SHORT,
        },
    )
