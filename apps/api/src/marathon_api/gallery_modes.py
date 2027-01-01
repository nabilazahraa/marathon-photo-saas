"""P5-006: the derived event gallery mode (free, prepaid or paid) for staff and public views.

Schema v0.2 allows only events.gallery_mode = 'paid' or 'free'. P5-001 stores prepaid as a
paid event plus event_gallery_settings.prepaid, and its gallery-mode endpoint is the only
writer. These helpers read both in the caller's tenant transaction so a prepaid event is
never shown as paid. Track A's public event view (routers/public.py) calls derived_modes.
"""

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.event_reviews import review_views
from marathon_api.models import Event
from marathon_api.schemas import EventReviewView, EventView
from marathon_api.schemas_orders import GalleryMode


def derive(gallery: str, prepaid: bool) -> GalleryMode:
    if gallery == "free":
        return "free"
    return "prepaid" if prepaid else "paid"


def derived_modes(
    session: Session, organization_id: UUID, events: Iterable[tuple[UUID, str]]
) -> dict[UUID, GalleryMode]:
    """Derived mode per event id, from (event id, events.gallery_mode) pairs of one
    organization. One query for the prepaid flags; a missing settings row means not
    prepaid."""
    pairs = dict(events)
    paid = [event_id for event_id, gallery in pairs.items() if gallery != "free"]
    prepaid: set[UUID] = set()
    if paid:
        prepaid = set(
            session.scalars(
                text(
                    "SELECT event_id FROM marathon.event_gallery_settings "
                    "WHERE organization_id=:o AND event_id = ANY(:ids) AND prepaid"
                ),
                {"o": organization_id, "ids": paid},
            )
        )
    return {event_id: derive(gallery, event_id in prepaid) for event_id, gallery in pairs.items()}


def event_views(session: Session, events: Sequence[Event], *, manager: bool) -> list[EventView]:
    """EventView for each event with its derived gallery mode and review (two queries per
    organization; callers today pass one organization's events)."""
    by_org: dict[UUID, list[Event]] = {}
    for event in events:
        by_org.setdefault(event.organization_id, []).append(event)
    modes: dict[UUID, GalleryMode] = {}
    reviews: dict[UUID, EventReviewView] = {}
    for org, group in by_org.items():
        modes.update(derived_modes(session, org, ((e.id, e.gallery_mode) for e in group)))
        reviews.update(review_views(session, org, group, manager=manager))
    return [
        EventView.model_validate(event).model_copy(
            update={"gallery_mode": modes[event.id], "review": reviews[event.id]}
        )
        for event in events
    ]


def event_view(session: Session, event: Event, *, manager: bool) -> EventView:
    return event_views(session, [event], manager=manager)[0]
