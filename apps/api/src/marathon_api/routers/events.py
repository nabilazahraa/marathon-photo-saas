"""Event workspace (P2-009): events, publication, branding, races and checkpoints (S9).

Writes need the owner/admin `manage` capability and are audited. Assigned staff may read
event structure (`metadata`). Branding object keys never leave the server.
"""

import logging
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import insert, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope, selected_org
from marathon_api.errors import denied, unavailable
from marathon_api.event_reviews import (
    listing_status,
    notify_waiting,
    public_image_key,
)
from marathon_api.gallery_modes import event_view
from marathon_api.models import Event, EventCheckpoint, EventRace
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import (
    CheckpointCreate,
    CheckpointUpdate,
    CheckpointView,
    EventCreate,
    EventStatusChange,
    EventUpdate,
    EventView,
    RaceCreate,
    RaceList,
    RaceUpdate,
    RaceView,
)
from marathon_api.storage import (
    CONTENT_TYPES,
    EXTENSIONS,
    MAX_BRANDING_BYTES,
    InvalidStorageInput,
    ObjectStorage,
    StorageError,
    StorageNotFound,
    create_storage,
    image_matches,
)

router = APIRouter(prefix="/v1/organizer")
log = logging.getLogger(__name__)
TRANSITIONS = {("draft", "published"), ("published", "draft"), ("published", "archived")}
NOT_NULL_EVENT_FIELDS = {"name", "slug", "timezone_name"}
BrandingKind = Literal["logo", "cover"]
RequestBody = EventUpdate | RaceUpdate | CheckpointUpdate


def _locked_event(session: Session, org: UUID, event_id: UUID) -> Event:
    event = session.scalar(
        select(Event).where(Event.id == event_id, Event.organization_id == org).with_for_update()
    )
    if event is None:
        raise denied(404)
    return event


def _changed_fields(body: RequestBody, not_null: set[str]) -> dict[str, object]:
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(changes[key] is None for key in not_null & changes.keys()):
        raise denied(422)
    return changes


def _audit(
    session: Session,
    org: UUID,
    actor: Staff,
    action: str,
    resource_type: str,
    resource_id: UUID,
    event_id: UUID,
    metadata: dict[str, bool | int | UUID | str] | None = None,
) -> None:
    record_audit(
        session,
        organization_id=org,
        actor_user_id=actor.user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        event_id=event_id,
        metadata=metadata,
    )


@router.post("/events", status_code=201, response_model=EventView)
def create_event(body: EventCreate, actor: StaffDep, context: ContextDep) -> EventView:
    org = selected_org(actor, body.organization_id)
    with staff_transaction(context.db, actor, org) as (session, _):
        session.execute(
            insert(Event).values(
                id=body.id,
                organization_id=org,
                slug=body.slug,
                name=body.name,
                starts_at=body.starts_at,
                timezone_name=body.timezone_name,
                location_label=body.location_label,
                gallery_mode=body.gallery_mode,
                status="draft",
            )
        )
        _audit(session, org, actor, "event.created", "event", body.id, body.id)
        return event_view(session, session.get_one(Event, body.id), manager=True)


@router.patch("/events/{event_id}", response_model=EventView)
def update_event(
    event_id: UUID,
    body: EventUpdate,
    actor: StaffDep,
    context: ContextDep,
    background: BackgroundTasks,
) -> EventView:
    changes = _changed_fields(body, NOT_NULL_EVENT_FIELDS)
    if isinstance(changes.get("brand_primary_color"), str):
        changes["brand_primary_color"] = str(changes["brand_primary_color"]).upper()
    org, _ = event_scope(context, actor, event_id, "manage")
    with staff_transaction(context.db, actor, org) as (session, _):
        event = _locked_event(session, org, event_id)
        before = listing_status(session, event)
        for key, value in changes.items():
            setattr(event, key, value)
        session.flush()
        _audit(
            session,
            org,
            actor,
            "event.updated",
            "event",
            event_id,
            event_id,
            {key: True for key in changes},
        )
        view = event_view(session, event, manager=True)
    # A refused event waits again once its details change (0040).
    if before == "rejected":
        background.add_task(notify_waiting, context, view, "event")
    return view


@router.post("/events/{event_id}/status", response_model=EventView)
def set_event_status(
    event_id: UUID,
    body: EventStatusChange,
    actor: StaffDep,
    context: ContextDep,
    background: BackgroundTasks,
) -> EventView:
    org, _ = event_scope(context, actor, event_id, "manage")
    with staff_transaction(context.db, actor, org) as (session, _):
        event = _locked_event(session, org, event_id)
        previous = event.status
        if (previous, body.status) not in TRANSITIONS:
            raise denied(409)
        if body.status == "published":
            if event.starts_at is None:
                raise denied(409)
            event.published_at = datetime.now(UTC)
        elif body.status == "draft":
            event.published_at = None
        event.status = body.status
        session.flush()
        _audit(
            session,
            org,
            actor,
            "event.status_changed",
            "event",
            event_id,
            event_id,
            {"from": previous, "to": body.status},
        )
        view = event_view(session, event, manager=True)
    if body.status == "published":
        background.add_task(notify_waiting, context, view)
    return view


def branding_storage(context: AppContext, org: UUID, event_id: UUID) -> ObjectStorage:
    """Branding storage for one event: S3 on the hosted stack (P4-007; before this the
    hosted API had no branding storage and answered 503), local disk in development."""
    if context.config.object_storage_backend == "s3":
        try:
            storage = create_storage(context.config, org, event_id, purpose="branding")
        except (StorageError, InvalidStorageInput):
            raise unavailable() from None
    else:
        storage = context.storage
    if storage is None:
        raise unavailable()
    return storage


def _save_branding(
    context: AppContext, actor: Staff, org: UUID, event_id: UUID, kind: str, key: str | None
) -> tuple[EventView, set[str]]:
    """Point the event at a new image, or at none (`key` None). Returns the event and the
    keys no longer used, whose objects the caller deletes once this has committed. The image
    runners still see while the new one waits for approval (0040) is not among them."""
    with staff_transaction(context.db, actor, org) as (session, _):
        event = _locked_event(session, org, event_id)
        previous: str | None = getattr(event, f"{kind}_object_key")
        if previous is None and key is None:
            return event_view(session, event, manager=True), set()
        public = public_image_key(session, event, kind)
        setattr(event, f"{kind}_object_key", key)
        session.flush()
        _audit(
            session,
            org,
            actor,
            "event.branding_updated" if key else "event.branding_removed",
            "event",
            event_id,
            event_id,
            {"kind": kind},
        )
        unused = {previous, public} - {None, key, public_image_key(session, event, kind)}
        return event_view(session, event, manager=True), {k for k in unused if k is not None}


def delete_branding_object(
    storage: ObjectStorage | None, org: UUID, event_id: UUID, key: str | None
) -> None:
    """Best effort, after the database no longer points at the object: a failure leaves an
    unreferenced file and never fails the request. Neither the key nor the storage error
    is logged."""
    if storage is None or key is None or not key.startswith(f"branding/{org}/{event_id}/"):
        return
    try:
        storage.delete_branding(key)
    except (StorageError, InvalidStorageInput):
        log.warning("event branding object cleanup failed")


def optional_branding_storage(
    context: AppContext, org: UUID, event_id: UUID
) -> ObjectStorage | None:
    try:
        return branding_storage(context, org, event_id)
    except HTTPException:
        return None


@router.put("/events/{event_id}/branding/{kind}", response_model=EventView)
async def upload_event_branding(
    event_id: UUID,
    kind: BrandingKind,
    request: Request,
    actor: StaffDep,
    context: ContextDep,
    background: BackgroundTasks,
) -> EventView:
    org, _ = await run_in_threadpool(event_scope, context, actor, event_id, "manage")
    # Building the S3 client is blocking work, so it stays off the event loop.
    storage = await run_in_threadpool(branding_storage, context, org, event_id)
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in EXTENSIONS:
        raise denied(415)
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > MAX_BRANDING_BYTES):
        raise denied(413)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_BRANDING_BYTES:
            raise denied(413)
    if not image_matches(content_type, bytes(data)):
        raise denied(422)
    # Server-generated key: no client-supplied path segment.
    key = f"branding/{org}/{event_id}/{kind}-{uuid4().hex}.{EXTENSIONS[content_type]}"
    try:
        await run_in_threadpool(storage.put, key, bytes(data))
    except StorageError:
        raise unavailable() from None
    try:
        view, unused = await run_in_threadpool(
            _save_branding, context, actor, org, event_id, kind, key
        )
    except Exception:
        # Nothing points at the new object: remove it, then fail as before. Not on
        # cancellation (BaseException): the save may have committed, and the row would then
        # point at a deleted file. A commit that succeeds but reports an error leaves the same
        # broken image (a 404, until re-uploaded); accepted as rare.
        await run_in_threadpool(delete_branding_object, storage, org, event_id, key)
        raise
    for old in unused:
        await run_in_threadpool(delete_branding_object, storage, org, event_id, old)
    background.add_task(notify_waiting, context, view, kind)
    return view


@router.delete("/events/{event_id}/branding/{kind}", response_model=EventView)
def remove_event_branding(
    event_id: UUID, kind: BrandingKind, actor: StaffDep, context: ContextDep
) -> EventView:
    """Remove the event's logo or cover and delete its file; removing one that is not set
    changes nothing."""
    org, _ = event_scope(context, actor, event_id, "manage")
    view, unused = _save_branding(context, actor, org, event_id, kind, None)
    if unused:
        storage = optional_branding_storage(context, org, event_id)
        for old in unused:
            delete_branding_object(storage, org, event_id, old)
    return view


@router.get("/events/{event_id}/branding/{kind}")
def get_event_branding(
    event_id: UUID, kind: BrandingKind, actor: StaffDep, context: ContextDep
) -> Response:
    org, _ = event_scope(context, actor, event_id, "metadata")
    storage = branding_storage(context, org, event_id)
    with context.db.tenant(org) as session:
        # Recheck the assignment in the reading transaction (not only event_scope's).
        event = authorize_event(session, membership(session, actor, org), event_id, "metadata")
        key = getattr(event, f"{kind}_object_key", None) if event else None
    if key is None:
        raise denied(404)
    try:
        data = storage.get(key)
    except (FileNotFoundError, StorageNotFound):
        raise denied(404) from None
    except StorageError:
        raise unavailable() from None
    return Response(
        content=data,
        media_type=CONTENT_TYPES[key.rsplit(".", 1)[-1]],
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )


def _race_view(race: EventRace, checkpoints: list[EventCheckpoint]) -> RaceView:
    view = RaceView.model_validate(race)
    view.checkpoints = [CheckpointView.model_validate(c) for c in checkpoints]
    return view


def _race_checkpoints(
    session: Session, org: UUID, event_id: UUID, race_id: UUID
) -> list[EventCheckpoint]:
    return list(
        session.scalars(
            select(EventCheckpoint)
            .where(
                EventCheckpoint.organization_id == org,
                EventCheckpoint.event_id == event_id,
                EventCheckpoint.race_id == race_id,
            )
            .order_by(EventCheckpoint.sort_order, EventCheckpoint.created_at, EventCheckpoint.id)
        )
    )


def _locked_race(session: Session, org: UUID, event_id: UUID, race_id: UUID) -> EventRace:
    race = session.scalar(
        select(EventRace)
        .where(
            EventRace.id == race_id,
            EventRace.organization_id == org,
            EventRace.event_id == event_id,
        )
        .with_for_update()
    )
    if race is None:
        raise denied(404)
    return race


@router.get("/events/{event_id}/races", response_model=RaceList)
def list_races(event_id: UUID, actor: StaffDep, context: ContextDep) -> RaceList:
    org, _ = event_scope(context, actor, event_id, "metadata")
    with context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "metadata")
        races = list(
            session.scalars(
                select(EventRace)
                .where(EventRace.organization_id == org, EventRace.event_id == event_id)
                .order_by(EventRace.sort_order, EventRace.code)
            )
        )
        return RaceList(
            items=[_race_view(r, _race_checkpoints(session, org, event_id, r.id)) for r in races]
        )


@router.post("/events/{event_id}/races", status_code=201, response_model=RaceView)
def create_race(event_id: UUID, body: RaceCreate, actor: StaffDep, context: ContextDep) -> RaceView:
    org, _ = event_scope(context, actor, event_id, "manage")
    race_id = uuid4()
    with staff_transaction(context.db, actor, org) as (session, _):
        session.execute(
            insert(EventRace).values(
                id=race_id,
                organization_id=org,
                event_id=event_id,
                code=body.code,
                name=body.name,
                distance_m=body.distance_m,
                sort_order=body.sort_order,
                status="active",
            )
        )
        _audit(session, org, actor, "race.created", "event_race", race_id, event_id)
        race = session.get(EventRace, race_id)
        assert race is not None
        return _race_view(race, [])


@router.patch("/events/{event_id}/races/{race_id}", response_model=RaceView)
def update_race(
    event_id: UUID, race_id: UUID, body: RaceUpdate, actor: StaffDep, context: ContextDep
) -> RaceView:
    changes = _changed_fields(body, {"name", "sort_order", "status"})
    org, _ = event_scope(context, actor, event_id, "manage")
    with staff_transaction(context.db, actor, org) as (session, _):
        race = _locked_race(session, org, event_id, race_id)
        for key, value in changes.items():
            setattr(race, key, value)
        session.flush()
        _audit(
            session,
            org,
            actor,
            "race.updated",
            "event_race",
            race_id,
            event_id,
            {key: True for key in changes},
        )
        return _race_view(race, _race_checkpoints(session, org, event_id, race_id))


@router.post(
    "/events/{event_id}/races/{race_id}/checkpoints",
    status_code=201,
    response_model=CheckpointView,
)
def create_checkpoint(
    event_id: UUID, race_id: UUID, body: CheckpointCreate, actor: StaffDep, context: ContextDep
) -> CheckpointView:
    org, _ = event_scope(context, actor, event_id, "manage")
    checkpoint_id = uuid4()
    with staff_transaction(context.db, actor, org) as (session, _):
        race = _locked_race(session, org, event_id, race_id)
        if race.status != "active":
            raise denied(409)
        session.execute(
            insert(EventCheckpoint).values(
                id=checkpoint_id,
                organization_id=org,
                event_id=event_id,
                race_id=race_id,
                name=body.name,
                distance_m=body.distance_m,
                sort_order=body.sort_order,
                status="active",
            )
        )
        _audit(
            session, org, actor, "checkpoint.created", "event_checkpoint", checkpoint_id, event_id
        )
        return CheckpointView.model_validate(session.get(EventCheckpoint, checkpoint_id))


@router.patch("/events/{event_id}/checkpoints/{checkpoint_id}", response_model=CheckpointView)
def update_checkpoint(
    event_id: UUID,
    checkpoint_id: UUID,
    body: CheckpointUpdate,
    actor: StaffDep,
    context: ContextDep,
) -> CheckpointView:
    changes = _changed_fields(body, {"name", "sort_order", "status"})
    org, _ = event_scope(context, actor, event_id, "manage")
    with staff_transaction(context.db, actor, org) as (session, _):
        checkpoint = session.scalar(
            select(EventCheckpoint)
            .where(
                EventCheckpoint.id == checkpoint_id,
                EventCheckpoint.organization_id == org,
                EventCheckpoint.event_id == event_id,
            )
            .with_for_update()
        )
        if checkpoint is None:
            raise denied(404)
        for key, value in changes.items():
            setattr(checkpoint, key, value)
        session.flush()
        _audit(
            session,
            org,
            actor,
            "checkpoint.updated",
            "event_checkpoint",
            checkpoint_id,
            event_id,
            {key: True for key in changes},
        )
        return CheckpointView.model_validate(checkpoint)
