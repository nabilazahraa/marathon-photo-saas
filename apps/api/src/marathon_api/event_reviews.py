"""fotosho's check of first events and of event images (P6-067, migration 0040).

The database decides what waits and who may decide; nothing here can approve anything. This
module reads the state for the organizer's staff and sends two kinds of email, both best
effort after the change is saved: to fotosho when something starts to wait, and to the
organization's owners when an admin has decided. No recipient or provider detail is logged.
"""

import logging
from collections.abc import Iterable, Sequence
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from marathon_api.context import AppContext
from marathon_api.email_sender import EmailMessage
from marathon_api.models import Event, EventReview
from marathon_api.participant_auth import ParticipantAuth
from marathon_api.schemas import EventReviewView, EventView, ReviewPart
from marathon_api.schemas_admin_overview import AdminEventRow

log = logging.getLogger("marathon.reviews")

ReviewPartName = Literal["event", "logo", "cover"]
REVIEW_ADDRESS = "hello@fotosho.co"
# At most one email per event and hour, and 20 an hour in all: the queue itself is the record.
NOTICES_PER_EVENT = 1
NOTICES_IN_ALL = 20
WINDOW_SECONDS = 3600

PART_NAMES: dict[ReviewPartName, str] = {"event": "event", "logo": "logo", "cover": "banner"}
REASONS = {
    "test_event": "It looks like a test event.",
    "wrong_details": "The name, date or place looks wrong.",
    "not_their_race": "We could not confirm that this is your race.",
    "unsuitable": "It is not suitable for a public page.",
    "other_brand": "It shows another company's logo or photo.",
    "not_this_race": "It does not match this race.",
    "quality": "It is blurred, too small or cut off.",
}


# State for the organizer ---------------------------------------------------------------


def _review_row(session: Session, event: Event) -> Any | None:
    """The row as the trigger left it, read as columns so no older copy is reused."""
    return session.execute(
        select(*EventReview.__table__.columns).where(
            EventReview.organization_id == event.organization_id,
            EventReview.event_id == event.id,
        )
    ).one_or_none()


def listing_status(session: Session, event: Event) -> str:
    row = _review_row(session, event)
    if row is None:
        return "approved" if event.status == "published" else "none"
    return str(row.listing_status)


def public_image_key(session: Session, event: Event, kind: str) -> str | None:
    """The image runners see: the approved one, or the event's own before its first review
    row (0040). Call it after flushing a change, or before making one."""
    row = _review_row(session, event)
    source = event if row is None else row
    name = f"{kind}_object_key" if row is None else f"approved_{kind}_key"
    key: str | None = getattr(source, name)
    return key


def _image(event: Event, row: Any | None, kind: str) -> ReviewPart:
    key = getattr(event, f"{kind}_object_key")
    if key is None:
        return ReviewPart()
    if row is None:
        # Published before 0040: public as it is. A draft's image waits once it is published.
        return ReviewPart(status="approved" if event.status == "published" else "pending")
    approved = getattr(row, f"approved_{kind}_key")
    if key == approved:
        return ReviewPart(status="approved")
    if key == getattr(row, f"rejected_{kind}_key"):
        return ReviewPart(
            status="rejected",
            reason=getattr(row, f"{kind}_reason"),
            note=getattr(row, f"{kind}_note"),
            earlier_public=approved is not None,
        )
    return ReviewPart(status="pending", earlier_public=approved is not None)


def review_views(
    session: Session, organization_id: UUID, events: Sequence[Event], *, manager: bool
) -> dict[UUID, EventReviewView]:
    """The reasons and the admin's notes are for the organization's managers; other staff
    see only the state."""
    rows = {
        row.event_id: row
        for row in session.execute(
            select(*EventReview.__table__.columns).where(
                EventReview.organization_id == organization_id,
                EventReview.event_id.in_([event.id for event in events]),
            )
        )
    }
    views = {}
    for event in events:
        row = rows.get(event.id)
        if row is None:
            listing = ReviewPart(status="approved" if event.status == "published" else "none")
        else:
            listing = ReviewPart(
                status=row.listing_status, reason=row.listing_reason, note=row.listing_note
            )
        views[event.id] = EventReviewView(
            listing=listing,
            logo=_image(event, row, "logo"),
            cover=_image(event, row, "cover"),
            hidden=row is not None and row.hidden_at is not None,
        )
    if not manager:
        for view in views.values():
            for part in (view.listing, view.logo, view.cover):
                part.reason = part.note = None
    return views


# State for the admin pages -------------------------------------------------------------


def add_review_states(session: Session, actor: UUID, events: Iterable[AdminEventRow]) -> None:
    by_id = {event.id: event for event in events}
    if not by_id:
        return
    for row in session.execute(
        text("SELECT * FROM marathon.admin_event_review_states(:a, :ids)"),
        {"a": actor, "ids": list(by_id)},
    ):
        by_id[row.event_id].hidden = row.hidden
        by_id[row.event_id].listing_status = row.listing_status


# Emails --------------------------------------------------------------------------------


def _one_line(value: str) -> str:
    return " ".join(value.split())


def waiting_parts(view: EventView) -> list[ReviewPartName]:
    """What an admin now finds in the queue for this event."""
    review = view.review
    if view.status != "published" or review is None or review.hidden:
        return []
    if review.listing.status not in ("pending", "approved"):
        return []
    parts: dict[ReviewPartName, ReviewPart] = {
        "event": review.listing,
        "logo": review.logo,
        "cover": review.cover,
    }
    return [name for name, part in parts.items() if part.status == "pending"]


def notify_waiting(
    context: AppContext, view: EventView, only: ReviewPartName | None = None
) -> None:
    """Tell fotosho that something waits: all of it, or only when `only` is part of it."""
    parts = waiting_parts(view)
    if context.email_sender is None or not parts or (only is not None and only not in parts):
        return
    try:
        limits = ParticipantAuth(context.db, context.credentials)
        if not limits.within_limit(
            b"review-event", str(view.id), WINDOW_SECONDS, NOTICES_PER_EVENT
        ) or not limits.within_limit(b"review-total", "all", WINDOW_SECONDS, NOTICES_IN_ALL):
            return
        name = _one_line(view.name)
        approvals = f"{context.config.allowed_origin}/dashboard/admin/approvals"
        context.email_sender.send(
            EmailMessage(
                to=REVIEW_ADDRESS,
                subject=f"Waiting for approval: {name}",
                text_body="\n".join(
                    [
                        f"{name} has something to check before runners see it:",
                        *(f"- {PART_NAMES[part]}" for part in parts),
                        "",
                        f"Open Approvals: {approvals}",
                        "",
                    ]
                ),
            )
        )
    except Exception:  # noqa: BLE001 - best effort; never log the message or provider detail
        log.warning("approval notice delivery failed")


def _decision_text(
    context: AppContext,
    organization_id: UUID,
    event_id: UUID,
    name: str,
    parts: Sequence[ReviewPartName],
    reason: str | None,
    note: str | None,
) -> tuple[str, str]:
    origin = context.config.allowed_origin
    dashboard = f"{origin}/dashboard/o/{organization_id}/events/{event_id}"
    what = " and ".join(PART_NAMES[part] for part in parts)
    is_event = "event" in parts
    if reason is None:
        shown = (
            "It is now on the fotosho home page and in search."
            if is_event
            else "Runners can see it now."
        )
        return f"Approved: your {what} for {name}", "\n".join(
            [f"We checked your {what} for {name}. {shown}", "", dashboard, ""]
        )
    lines = [f"We checked your {what} for {name} and can't show it yet.", "", REASONS[reason]]
    if note:
        lines += ["", "A note from fotosho:", note]
    if is_event:
        lines += [
            "",
            "Correct the event's details and it comes back to us by itself. Its page still opens "
            "for anyone who has the link.",
            "",
            f"{dashboard}/details",
        ]
    else:
        lines += ["", f"Please upload another {what}:", f"{dashboard}/details/branding"]
    lines += ["", f"Questions? Write to {REVIEW_ADDRESS}.", ""]
    return f"Your {what} wasn't approved: {name}", "\n".join(lines)


def email_owners(
    context: AppContext,
    owners: Sequence[Any],
    organization_id: UUID,
    event_id: UUID,
    parts: Sequence[ReviewPartName],
    reason: str | None,
    note: str | None,
) -> bool:
    """One email per owner. True when at least one was handed to the provider."""
    if context.email_sender is None or not owners:
        return False
    subject, body = _decision_text(
        context, organization_id, event_id, _one_line(owners[0].event_name), parts, reason, note
    )
    sent = False
    for owner in owners:
        try:
            context.email_sender.send(
                EmailMessage(
                    to=owner.email, subject=subject, text_body=body, reply_to=REVIEW_ADDRESS
                )
            )
            sent = True
        except Exception:  # noqa: BLE001 - never log the recipient or provider detail
            log.warning("approval decision delivery failed")
    return sent
