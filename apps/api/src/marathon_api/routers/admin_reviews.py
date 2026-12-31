"""P6-067: approve or refuse first events, banners and logos, and hide an event.

Every database function checks the live platform-admin grant itself (42501, a 403). Object
keys stay in the API; the admin's browser gets image bytes only.
"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from sqlalchemy import text

from marathon_api import admin
from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep
from marathon_api.errors import denied, unavailable
from marathon_api.event_reviews import email_owners
from marathon_api.routers.events import (
    branding_storage,
    delete_branding_object,
    optional_branding_storage,
)
from marathon_api.routers.public import servable_extension
from marathon_api.schemas_admin_reviews import (
    AdminApproval,
    AdminApprovalDecision,
    AdminApprovalList,
    AdminApprovalResult,
    AdminEventVisibility,
    AdminEventVisibilityView,
)
from marathon_api.storage import CONTENT_TYPES, InvalidStorageInput, StorageError, StorageNotFound

router = APIRouter()


@router.get("/approvals", response_model=AdminApprovalList)
def approvals(actor: StaffDep, context: ContextDep) -> AdminApprovalList:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        rows = (
            session.execute(
                text("SELECT * FROM marathon.admin_event_review_queue(:a)"), {"a": actor.user_id}
            )
            .mappings()
            .all()
        )
        return AdminApprovalList(items=[AdminApproval.model_validate(row) for row in rows])


@router.post("/approvals/{event_id}/decisions", response_model=AdminApprovalResult)
def decide(
    event_id: UUID, body: AdminApprovalDecision, actor: StaffDep, context: ContextDep
) -> AdminApprovalResult:
    parts = body.versions.parts()
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        # One transaction: a part that changed since the admin looked refuses all of it.
        decided = [
            session.execute(
                text("SELECT * FROM marathon.admin_review_event(:a,:e,:p,:v,:ok,:r,:n)"),
                {
                    "a": actor.user_id,
                    "e": event_id,
                    "p": part,
                    "v": version,
                    "ok": body.approve,
                    "r": body.reason,
                    "n": body.note,
                },
            ).one()
            for part, version in parts.items()
        ]
        owners = session.execute(
            text("SELECT * FROM marathon.admin_event_owner_emails(:a,:e)"),
            {"a": actor.user_id, "e": event_id},
        ).all()
    # Saved: the rest is best effort.
    org = decided[0].organization_id
    replaced = [row.replaced_key for row in decided if row.replaced_key is not None]
    if replaced:
        storage = optional_branding_storage(context, org, event_id)
        for key in replaced:
            delete_branding_object(storage, org, event_id, key)
    return AdminApprovalResult(
        owner_emailed=email_owners(
            context, owners, org, event_id, list(parts), body.reason, body.note
        )
    )


@router.get("/approvals/{event_id}/images/{kind}")
def approval_image(
    event_id: UUID,
    kind: Literal["logo", "cover"],
    actor: StaffDep,
    context: ContextDep,
    current: bool = Query(default=False),
) -> Response:
    """The image that waits, or with `current` the one runners see now."""
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        found = session.execute(
            text("SELECT * FROM marathon.admin_event_review_image(:a,:e,:k,:c)"),
            {"a": actor.user_id, "e": event_id, "k": kind, "c": current},
        ).first()
    if found is None:
        raise denied(404)
    extension = servable_extension(found.object_key, found.organization_id, event_id, kind)
    if extension is None:
        raise denied(404)
    storage = branding_storage(context, found.organization_id, event_id)
    try:
        data = storage.get(found.object_key)
    except (FileNotFoundError, StorageNotFound, InvalidStorageInput):
        raise denied(404) from None
    except StorageError:
        raise unavailable() from None
    return Response(
        content=data,
        media_type=CONTENT_TYPES[extension],
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )


@router.put("/events/{event_id}/visibility", response_model=AdminEventVisibilityView)
def set_visibility(
    event_id: UUID, body: AdminEventVisibility, actor: StaffDep, context: ContextDep
) -> AdminEventVisibilityView:
    with admin.admin_session(context.db) as session:
        mutation_timeouts(session)
        hidden = session.scalar(
            text("SELECT marathon.admin_set_event_hidden(:a,:e,:h)"),
            {"a": actor.user_id, "e": event_id, "h": body.hidden},
        )
    return AdminEventVisibilityView(hidden=bool(hidden))
