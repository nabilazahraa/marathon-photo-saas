"""P6-069 routes: tell an event's runners that their photos are ready, stop these emails, and
the platform's daily limit. See marathon_api/photo_emails.py."""

from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy import text

from marathon_api import admin, photo_emails
from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.routers.participant import require_origin
from marathon_api.schemas_photo_emails import (
    AdminPhotoEmailLimit,
    AdminPhotoEmailSettings,
    PhotoEmailBatch,
    PhotoEmailBatchRequest,
    PhotoEmailStatus,
    PhotoEmailStopRequest,
)

router = APIRouter(prefix="/v1", tags=["PhotoEmails"])
EVENT = "/organizer/events/{event_id}/photo-emails"


@router.get(EVENT, response_model=PhotoEmailStatus)
def photo_email_status(event_id: UUID, actor: StaffDep, context: ContextDep) -> PhotoEmailStatus:
    return photo_emails.status(context, actor, event_id)


@router.post(f"{EVENT}/batches", response_model=PhotoEmailBatch)
def send_photo_emails(
    event_id: UUID, body: PhotoEmailBatchRequest, actor: StaffDep, context: ContextDep
) -> PhotoEmailBatch:
    """Emails the next runners who have not been told; takes up to about ten seconds."""
    return photo_emails.send_batch(
        context, actor, event_id, up_to=body.up_to, retry_before=body.retry_before
    )


@router.post("/photo-emails/stop", status_code=204)
def stop_photo_emails(body: PhotoEmailStopRequest, request: Request, context: ContextDep) -> None:
    """For whoever holds the link from an email: no sign-in, and nothing about them is said."""
    require_origin(request, context)
    photo_emails.stop(context, body.token)


@router.get("/admin/photo-emails", response_model=AdminPhotoEmailSettings)
def photo_email_settings(actor: StaffDep, context: ContextDep) -> AdminPhotoEmailSettings:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        row = session.execute(
            text("SELECT * FROM marathon.admin_photo_email_settings(:a)"), {"a": actor.user_id}
        ).one()
        return AdminPhotoEmailSettings.model_validate(row)


@router.put("/admin/photo-emails", response_model=AdminPhotoEmailSettings)
def set_photo_email_limit(
    body: AdminPhotoEmailLimit, actor: StaffDep, context: ContextDep
) -> AdminPhotoEmailSettings:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        session.execute(
            text("SELECT marathon.admin_set_photo_email_limit(:a,:n)"),
            {"a": actor.user_id, "n": body.daily_limit},
        )
        row = session.execute(
            text("SELECT * FROM marathon.admin_photo_email_settings(:a)"), {"a": actor.user_id}
        ).one()
        return AdminPhotoEmailSettings.model_validate(row)
