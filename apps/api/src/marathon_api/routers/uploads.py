"""P3-006 authenticated multipart receipts; acceptance/billing belongs to P3-007.

Authorization locks survive through the bounded provider calls of one step (initiate;
or head, complete and head on completion) and the database commit, within the 180 s
idle limit. Expiry/abort cleanup calls run after commit, at most one settle per
organization at a time, and uploads use their own admission pool, so they cannot hold
owner/admin write slots.
Object keys and provider handles are persisted only in server state.
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from functools import lru_cache
from time import monotonic
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from marathon_api.auth import Staff, authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.database import mutation_timeouts, root_mutation_transaction
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors, unavailable
from marathon_api.models import (
    Assignment,
    Event,
    EventUploadWindow,
    Membership,
    Organization,
    PhotoUploadBatch,
    PhotoUploadSession,
)
from marathon_api.onboarding import _lock_identity
from marathon_api.schemas import (
    UploadBatchCreate,
    UploadBatchView,
    UploadComplete,
    UploadPartRequest,
    UploadPartView,
    UploadSessionCreate,
    UploadSessionView,
    UploadWindowChange,
    UploadWindowView,
)
from marathon_api.storage import (
    CompletedPart,
    MultipartUpload,
    Namespace,
    ObjectStorage,
    StorageError,
    StorageNotFound,
    _redact_storage_logs,
    create_storage,
    generate_key,
)
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.publication import Publisher, validation_job
from marathon_api.worker.queue import Queue, SQSQueue

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/events/{event_id}", tags=["Uploads"])
MAX_BATCH_FILES = 2000
MAX_ABORTS_PER_READ = 25
MAX_SETTLE_PER_REQUEST = 5
MAX_CONCURRENT_SETTLES = 2
_settle_lock = threading.Lock()
_settling: set[UUID] = set()
LIVE = {"initiated", "uploading"}
MAX_ORIGINAL_BYTES = 50 * 1024 * 1024


@contextmanager
def _storage_errors() -> Iterator[None]:
    try:
        yield
    except (StorageError, StorageNotFound):
        raise unavailable() from None


def _scope(event_id: UUID, actor: StaffDep, context: ContextDep) -> UUID:
    org, _ = event_scope(context, actor, event_id, "metadata")
    with context.db.tenant(org) as session:
        member = membership(session, actor, org)
        _uploader(session, member, event_id, lock=False)
    return org


UploadOrg = Annotated[UUID, Depends(_scope)]


def _uploader(session: Session, member: Membership, event: UUID, *, lock: bool = True) -> None:
    # P4-009 (owner decision, 12 Dec 2026): owners and admins upload to any event of their
    # organization (event_scope already bound the event to it); photographers need an
    # active photographer assignment. 0031 applies the same rule before validation.
    if member.role in {"owner", "admin"}:
        return
    if member.role != "photographer":
        raise denied()
    query = select(Assignment).where(
        Assignment.organization_id == member.organization_id,
        Assignment.event_id == event,
        Assignment.membership_id == member.id,
        Assignment.status == "active",
        Assignment.event_role == "photographer",
    )
    if lock:
        query = query.with_for_update(read=True)
    assignment = session.scalar(query.execution_options(populate_existing=True))
    if assignment is None:
        raise denied()


@contextmanager
def _transaction(
    context: AppContext, actor: Staff, org: UUID, event: UUID, *, open_window: bool = False
) -> Iterator[tuple[Session, Membership]]:
    # Same identity -> organization -> membership -> resource ordering as staff writes.
    # SHARE conflicts with organization/membership/assignment revocation and window edits.
    # Uploads use their own admission pool, never the owner/admin write slots. Only the
    # bounded provider calls of one step (initiate, or head/complete/head) run under
    # these locks; expiry/abort cleanup runs after commit (_settle_aborts).
    with (
        _storage_errors(),
        context.db.upload_admission(org),
        mapped_db_errors(),
        context.db.tenant(org) as session,
        root_mutation_transaction(session),
    ):
        mutation_timeouts(session)
        _lock_identity(context.db, session, actor, org)
        # SDK connect/read/retry bounds can exceed the staff-only 10s idle limit.
        session.execute(
            text("SELECT set_config('idle_in_transaction_session_timeout','180000ms',true)")
        )
        organization = session.scalar(
            select(Organization).where(Organization.id == org).with_for_update(read=True)
        )
        if organization is None or organization.status != "active":
            raise denied()
        member = membership(session, actor, org)
        session.refresh(member, with_for_update={"read": True})
        if member.status != "active":
            raise denied()
        _uploader(session, member, event)
        resource = session.scalar(select(Event).where(Event.id == event).with_for_update(read=True))
        if resource is None:
            raise denied(404)
        window = session.scalar(
            # 0010 intentionally grants SELECT only on this table. The event SHARE
            # lock above conflicts with its setter's event NO KEY UPDATE lock.
            select(EventUploadWindow).where(EventUploadWindow.event_id == event)
        )
        if open_window and (window is None or not window.is_open):
            raise denied(409)
        yield session, member


def _storage(context: AppContext, org: UUID, event: UUID) -> ObjectStorage:
    storage = create_storage(context.config, org, event)
    if storage is None:
        raise unavailable()
    return storage


def _batch(session: Session, event: UUID, batch: UUID, member: Membership) -> PhotoUploadBatch:
    row = session.scalar(
        select(PhotoUploadBatch)
        .where(PhotoUploadBatch.id == batch, PhotoUploadBatch.event_id == event)
        .with_for_update()
    )
    if row is None or row.uploader_membership_id != member.id:
        raise denied(404)
    return row


def _receipt(session: Session, event: UUID, upload: UUID, member: Membership) -> PhotoUploadSession:
    row = session.scalar(
        select(PhotoUploadSession).where(
            PhotoUploadSession.id == upload, PhotoUploadSession.event_id == event
        )
    )
    if row is None:
        raise denied(404)
    _batch(session, event, row.upload_batch_id, member)
    session.refresh(row, with_for_update=True)
    return row


def _handle(row: PhotoUploadSession) -> MultipartUpload:
    if row.provider_multipart_upload_id is None:
        raise unavailable()
    return MultipartUpload(row.object_key, row.provider_multipart_upload_id)


def _now(session: Session) -> datetime:
    value = session.scalar(select(func.clock_timestamp()))
    assert isinstance(value, datetime)
    return value


Pending = list[tuple[UUID, MultipartUpload]]


def _expire(
    session: Session, row: PhotoUploadSession, pending: Pending, now: datetime | None = None
) -> None:
    """Logical expiry only; never contacts storage while authorization locks are held.

    Expired/aborted receipts still holding a provider handle are queued in pending,
    and the caller aborts them after commit with _settle_aborts. Logical expiry
    therefore persists even during a provider outage.
    """
    if row.status in LIVE and row.expires_at <= (now or _now(session)):
        row.status = "expired"
    if row.status in {"expired", "aborted"} and row.provider_multipart_upload_id is not None:
        pending.append((row.id, _handle(row)))


def _settle_aborts(
    context: AppContext, actor: Staff, org: UUID, event: UUID, pending: Pending
) -> None:
    """Abort queued provider uploads with no transaction open, then acknowledge.

    A null handle is the durable abort acknowledgement, so polling does not spend
    provider requests on parts already cleaned. Failures keep the handle for a later
    read or the P3-010 cleanup worker; the bucket lifecycle is the final backstop.
    The acknowledgement only matches the unchanged handle of a terminal receipt.
    Settling is non-blocking and bounded: one per organization and
    MAX_CONCURRENT_SETTLES per process, MAX_SETTLE_PER_REQUEST handles each, so
    parallel reads cannot multiply provider calls; a skipped settle is retried later.
    """
    if not pending:
        return
    with _settle_lock:
        if org in _settling or len(_settling) >= MAX_CONCURRENT_SETTLES:
            return
        _settling.add(org)
    try:
        _settle_held(context, actor, org, event, pending)
    finally:
        with _settle_lock:
            _settling.discard(org)


def _settle_held(
    context: AppContext, actor: Staff, org: UUID, event: UUID, pending: Pending
) -> None:
    try:
        storage = _storage(context, org, event)
    except Exception:
        # Unconfigured or failing provider construction leaves every handle for a later
        # read or the cleanup worker; it must never fail the read that queued them.
        return
    done: list[tuple[UUID, str]] = []
    deadline = monotonic() + 5
    for upload_id, handle in pending[: min(MAX_ABORTS_PER_READ, MAX_SETTLE_PER_REQUEST)]:
        if monotonic() >= deadline:
            break
        try:
            storage.abort_multipart(handle)
        except Exception as exc:
            # Logical expiry already committed; any provider or input failure keeps the
            # handle for a later read or the cleanup worker. Log a fixed event name and
            # the exception type only, never messages, IDs, keys or handles.
            logger.warning("upload_abort_deferred error_type=%s", type(exc).__name__)
            continue
        done.append((upload_id, handle.upload_id))
    if not done:
        return
    try:
        with _transaction(context, actor, org, event) as (session, _):
            for upload_id, provider_id in done:
                row = session.scalar(
                    select(PhotoUploadSession)
                    .where(
                        PhotoUploadSession.organization_id == org,
                        PhotoUploadSession.event_id == event,
                        PhotoUploadSession.id == upload_id,
                        PhotoUploadSession.status.in_({"expired", "aborted"}),
                        PhotoUploadSession.provider_multipart_upload_id == provider_id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if row is not None:
                    row.provider_multipart_upload_id = None
            session.flush()
    except Exception:
        # Revoked authority or a busy database defers the acknowledgement; a later read
        # or the cleanup worker retries. A fixed event name only, never IDs or keys.
        logger.warning("upload_abort_acknowledgement_deferred")


def _upload_view(row: PhotoUploadSession, outcome: Any = None) -> UploadSessionView:
    view = UploadSessionView.model_validate(row)
    if outcome is None:
        return view
    status = {"queued": "pending", "running": "pending", "dead_letter": "failed"}.get(
        outcome["status"], outcome["status"]
    )
    return view.model_copy(
        update=dict(
            validation_status=status,
            validation_error_code=outcome["rejection_code"],
            photo_id=outcome["photo_id"] if status == "accepted" else None,
        )
    )


def _session_view(session: Session, row: PhotoUploadSession) -> UploadSessionView:
    outcome = (
        session.execute(
            text("""SELECT status,rejection_code,photo_id FROM marathon.photo_validation_jobs
        WHERE organization_id=:org AND event_id=:event AND upload_session_id=:upload"""),
            dict(org=row.organization_id, event=row.event_id, upload=row.id),
        )
        .mappings()
        .one_or_none()
    )
    return _upload_view(row, outcome)


def _expire_batch(session: Session, row: PhotoUploadBatch) -> Pending:
    """Caller holds the batch lock, shared by completion, signing and session creation.

    Logical expiry commits even on provider failure. Returns at most
    MAX_ABORTS_PER_READ retained handles for _settle_aborts after commit.
    """
    session.execute(
        text("""UPDATE marathon.photo_upload_sessions SET status='expired'
        WHERE organization_id=:org AND event_id=:event AND upload_batch_id=:batch
          AND status IN ('initiated','uploading') AND expires_at<=clock_timestamp()"""),
        dict(org=row.organization_id, event=row.event_id, batch=row.id),
    )
    # Oldest-expiry ordering is deterministic; failed handles are retained for retry.
    candidates = session.scalars(
        select(PhotoUploadSession)
        .where(
            PhotoUploadSession.organization_id == row.organization_id,
            PhotoUploadSession.event_id == row.event_id,
            PhotoUploadSession.upload_batch_id == row.id,
            PhotoUploadSession.status.in_({"expired", "aborted"}),
            PhotoUploadSession.provider_multipart_upload_id.is_not(None),
        )
        .order_by(PhotoUploadSession.expires_at, PhotoUploadSession.id)
        .limit(MAX_ABORTS_PER_READ)
        .execution_options(populate_existing=True)
    )
    pending: Pending = []
    for item in candidates:
        _expire(session, item, pending)
    session.flush()
    return pending


def _refresh_batch(session: Session, row: PhotoUploadBatch) -> None:
    """Reconcile a sealed batch; original_count belongs solely to acceptance's trigger.

    Batch lock prevents new sessions and serializes validation result application.
    Processing jobs have monotone terminal states. A concurrent terminal result can
    only delay this snapshot until the next poll, never cause premature completion.
    """
    if row.status != "processing":
        return
    params = dict(org=row.organization_id, event=row.event_id, batch=row.id)
    counts = session.execute(
        text("""SELECT count(*) AS total,
          count(*) FILTER (WHERE s.status IN ('initiated','uploading') OR
            s.status='completed' AND (j.id IS NULL OR j.status IN ('queued','running'))) AS pending,
          count(*) FILTER (WHERE s.status IN ('expired','aborted') OR
            j.status IN ('rejected','dead_letter')) AS failed
        FROM marathon.photo_upload_sessions s LEFT JOIN marathon.photo_validation_jobs j
          ON (j.organization_id,j.event_id,j.upload_session_id)=
             (s.organization_id,s.event_id,s.id)
        WHERE s.organization_id=:org AND s.event_id=:event AND s.upload_batch_id=:batch"""),
        params,
    ).one()
    processing = session.execute(
        text("""SELECT count(*) FILTER (WHERE k.status IN ('queued','running')) AS pending,
          count(*) FILTER (WHERE k.status='dead_letter') AS failed
        FROM marathon.photo_processing_jobs k JOIN marathon.photos p
          ON (p.organization_id,p.event_id,p.id)=(k.organization_id,k.event_id,k.photo_id)
        WHERE p.organization_id=:org AND p.event_id=:event AND p.upload_batch_id=:batch"""),
        params,
    ).one()
    if counts.pending or processing.pending:
        return
    row.status = "failed" if not counts.total or counts.failed or processing.failed else "completed"
    session.flush()


def _batch_view(session: Session, row: PhotoUploadBatch) -> UploadBatchView:
    _refresh_batch(session, row)
    view = UploadBatchView.model_validate(row)
    outcomes = {
        item["upload_session_id"]: item
        for item in session.execute(
            text("""
        SELECT j.upload_session_id,j.status,j.rejection_code,j.photo_id
        FROM marathon.photo_validation_jobs j JOIN marathon.photo_upload_sessions s
          ON (s.organization_id,s.event_id,s.id)=(j.organization_id,j.event_id,j.upload_session_id)
        WHERE j.organization_id=:org AND j.event_id=:event AND s.upload_batch_id=:batch"""),
            dict(org=row.organization_id, event=row.event_id, batch=row.id),
        ).mappings()
    }
    view.validation_pending_count = sum(
        item["status"] in {"queued", "running"} for item in outcomes.values()
    )
    view.rejected_count = sum(item["status"] == "rejected" for item in outcomes.values())
    view.duplicate_count = sum(item["status"] == "duplicate" for item in outcomes.values())
    view.validation_failed_count = sum(
        item["status"] == "dead_letter" for item in outcomes.values()
    )
    view.sessions = [
        _upload_view(item, outcomes.get(item.id))
        for item in session.scalars(
            select(PhotoUploadSession)
            .where(PhotoUploadSession.upload_batch_id == row.id)
            .order_by(PhotoUploadSession.created_at, PhotoUploadSession.id)
        )
    ]
    return view


@lru_cache(maxsize=4)
def _configured_queue(url: str, region: str) -> SQSQueue:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    _redact_storage_logs()
    return SQSQueue(
        boto3.client(
            "sqs",
            region_name=region,
            config=Config(
                connect_timeout=3,
                read_timeout=5,
                retries={"max_attempts": 2},
                ignore_configured_endpoint_urls=True,
            ),
        ),
        url,
    )


def _publish(context: AppContext, message: ProcessingMessage) -> None:
    # Invoked only after the upload/authorization transaction commits. A failed
    # send leaves durable intent; no provider diagnostics cross the API boundary.
    try:
        queue: Queue | None = context.queue
        if queue is None and context.config.worker_queue_url:
            queue = _configured_queue(context.config.worker_queue_url, context.config.aws_region)
        if queue is not None:
            publisher = Publisher(context.db, queue)
            publisher.publish(message)
            publisher.related(message)
    except Exception:
        pass


@router.get("/upload-window", response_model=UploadWindowView)
def get_window(event_id: UUID, actor: StaffDep, context: ContextDep) -> UploadWindowView:
    org, _ = event_scope(context, actor, event_id, "metadata")
    with context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "metadata")
        return UploadWindowView.model_validate(session.get(EventUploadWindow, (org, event_id)))


@router.put("/upload-window", response_model=UploadWindowView)
def set_window(
    event_id: UUID, body: UploadWindowChange, actor: StaffDep, context: ContextDep
) -> UploadWindowView:
    org, _ = event_scope(context, actor, event_id, "manage")
    # 0010 consumes its own fresh identity ticket and atomically checks/locks/audits.
    with (
        context.db.mutation_admission(org),
        mapped_db_errors(),
        context.db.tenant(org) as session,
        root_mutation_transaction(session),
    ):
        mutation_timeouts(session)
        target = session.execute(
            text("SELECT pg_backend_pid(), pg_current_xact_id()::text, session_user")
        ).one()
        with Session(context.db.identity) as identity, identity.begin():
            mutation_timeouts(identity)
            ticket = identity.scalar(
                text(
                    "SELECT marathon.issue_mutation_identity_ticket("
                    ":subject,:org,:pid,CAST(:xid AS xid8),CAST(:login AS name))"
                ),
                dict(subject=actor.subject, org=org, pid=target[0], xid=target[1], login=target[2]),
            )
        session.execute(
            text("SELECT marathon.set_event_upload_window(:ticket,:event,:open)"),
            {"ticket": ticket, "event": event_id, "open": body.is_open},
        )
        return UploadWindowView.model_validate(session.get(EventUploadWindow, (org, event_id)))


@router.post("/upload-batches", response_model=UploadBatchView, status_code=201)
def create_batch(
    event_id: UUID,
    body: UploadBatchCreate,
    response: Response,
    org: UploadOrg,
    actor: StaffDep,
    context: ContextDep,
) -> UploadBatchView:
    with _transaction(context, actor, org, event_id, open_window=True) as (session, member):
        # Event-scoped advisory serialization covers two simultaneous creates of a
        # previously absent client UUID. Cross-tenant invisible PK conflicts map to 409.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:id, 0))"),
            {"id": str(body.batch_id)},
        )
        row = session.get(PhotoUploadBatch, body.batch_id)
        if row is not None:
            row = _batch(session, event_id, body.batch_id, member)
            response.status_code = 200
        else:
            row = PhotoUploadBatch(
                id=body.batch_id,
                organization_id=org,
                event_id=event_id,
                uploader_membership_id=member.id,
            )
            session.add(row)
            session.flush()
        return _batch_view(session, row)


@router.get("/upload-batches/{batch_id}", response_model=UploadBatchView)
def get_batch(
    event_id: UUID, batch_id: UUID, org: UploadOrg, actor: StaffDep, context: ContextDep
) -> UploadBatchView:
    with _transaction(context, actor, org, event_id) as (session, member):
        row = _batch(session, event_id, batch_id, member)
        pending = _expire_batch(session, row)
        view = _batch_view(session, row)
    _settle_aborts(context, actor, org, event_id, pending)
    return view


@router.post("/upload-batches/{batch_id}/complete", response_model=UploadBatchView, status_code=202)
def complete_batch(
    event_id: UUID, batch_id: UUID, org: UploadOrg, actor: StaffDep, context: ContextDep
) -> UploadBatchView:
    blocked = False
    with _transaction(context, actor, org, event_id) as (session, member):
        row = _batch(session, event_id, batch_id, member)
        pending = _expire_batch(session, row)
        if row.status == "uploading":
            blocked = bool(
                session.scalar(
                    select(func.count())
                    .select_from(PhotoUploadSession)
                    .where(
                        PhotoUploadSession.organization_id == org,
                        PhotoUploadSession.event_id == event_id,
                        PhotoUploadSession.upload_batch_id == batch_id,
                        PhotoUploadSession.status.in_(LIVE),
                    )
                )
            )
            if not blocked:
                row.status = "processing"
                session.flush()
        view = _batch_view(session, row)
    # Persist expiry and abort acknowledgements even when live sessions block sealing.
    _settle_aborts(context, actor, org, event_id, pending)
    if blocked:
        raise denied(409)
    return view


@router.post(
    "/upload-batches/{batch_id}/sessions", response_model=UploadSessionView, status_code=201
)
def create_session(
    event_id: UUID,
    batch_id: UUID,
    body: UploadSessionCreate,
    response: Response,
    org: UploadOrg,
    actor: StaffDep,
    context: ContextDep,
) -> UploadSessionView:
    pending: Pending = []
    with _transaction(context, actor, org, event_id, open_window=True) as (session, member):
        batch = _batch(session, event_id, batch_id, member)
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:id, 0))"),
            {"id": str(body.upload_id)},
        )
        existing = session.get(PhotoUploadSession, body.upload_id)
        if existing is not None:
            if (
                existing.event_id != event_id
                or existing.upload_batch_id != batch.id
                or existing.source_filename != body.source_filename
            ):
                raise denied(409)
            _expire(session, existing, pending)
            session.flush()
            response.status_code = 200
            view = _session_view(session, existing)
        else:
            count = session.scalar(
                select(func.count())
                .select_from(PhotoUploadSession)
                .where(PhotoUploadSession.upload_batch_id == batch.id)
            )
            if batch.status != "uploading" or count is None or count >= MAX_BATCH_FILES:
                raise denied(409)
            now = _now(session)
            row = PhotoUploadSession(
                id=body.upload_id,
                source_filename=body.source_filename,
                organization_id=org,
                event_id=event_id,
                upload_batch_id=batch.id,
                object_key=generate_key(org, event_id, Namespace.ORIGINALS),
                provider_multipart_upload_id=None,
                status="initiated",
                created_at=now,
                expires_at=now + timedelta(hours=24),
            )
            session.add(row)
            # Reserve the global client UUID before contacting storage. A conflicting
            # UUID invisible under tenant RLS returns generic 409 without provider work.
            session.flush()
            # One bounded provider call under the locks: a failure rolls the reservation
            # back, and concurrent duplicates serialize on the advisory lock.
            handle = _storage(context, org, event_id).initiate_multipart()
            row.object_key = handle.key
            row.provider_multipart_upload_id = handle.upload_id
            session.flush()
            view = _session_view(session, row)
    _settle_aborts(context, actor, org, event_id, pending)
    return view


@router.get("/uploads/{upload_id}", response_model=UploadSessionView)
def get_session(
    event_id: UUID, upload_id: UUID, org: UploadOrg, actor: StaffDep, context: ContextDep
) -> UploadSessionView:
    pending: Pending = []
    with _transaction(context, actor, org, event_id) as (session, member):
        row = _receipt(session, event_id, upload_id, member)
        _expire(session, row, pending)
        session.flush()
        view = _session_view(session, row)
        identifier = session.scalar(
            text("""SELECT id FROM marathon.photo_validation_jobs
            WHERE organization_id=:org AND event_id=:event AND upload_session_id=:upload"""),
            dict(org=org, event=event_id, upload=upload_id),
        )
    _settle_aborts(context, actor, org, event_id, pending)
    if identifier is not None:
        _publish(
            context, ProcessingMessage(organization_id=org, event_id=event_id, job_id=identifier)
        )
    return view


@router.post("/uploads/{upload_id}/parts", response_model=UploadPartView)
def sign_part(
    event_id: UUID,
    upload_id: UUID,
    body: UploadPartRequest,
    org: UploadOrg,
    actor: StaffDep,
    context: ContextDep,
) -> UploadPartView:
    result = None
    pending: Pending = []
    with _transaction(context, actor, org, event_id, open_window=True) as (session, member):
        row = _receipt(session, event_id, upload_id, member)
        storage = _storage(context, org, event_id)
        _expire(session, row, pending)
        if row.status in LIVE:
            ttl = min(900, int((row.expires_at - _now(session)).total_seconds()))
            if ttl > 0:
                url = storage.presign_part(
                    _handle(row),
                    body.part_number,
                    content_length=body.content_length,
                    checksum_sha256=body.checksum_sha256,
                    expires_in=ttl,
                )
                row.status = "uploading"
                result = UploadPartView(part_number=body.part_number, url=url, expires_in=ttl)
        # Commit expiry before reporting a conflict.
    _settle_aborts(context, actor, org, event_id, pending)
    if result is None:
        raise denied(409)
    return result


@router.post("/uploads/{upload_id}/complete", response_model=UploadSessionView)
def complete_session(
    event_id: UUID,
    upload_id: UUID,
    body: UploadComplete,
    org: UploadOrg,
    actor: StaffDep,
    context: ContextDep,
) -> UploadSessionView:
    pending: Pending = []
    with _transaction(context, actor, org, event_id, open_window=True) as (session, member):
        row = _receipt(session, event_id, upload_id, member)
        storage = _storage(context, org, event_id)
        _expire(session, row, pending)
        etag = None
        if row.status in LIVE:
            try:
                # Recovery after S3 success followed by DB rollback/lost response.
                head = storage.head(row.object_key)
            except StorageNotFound:
                storage.complete_multipart(
                    _handle(row),
                    [CompletedPart(p.part_number, p.etag, p.checksum_sha256) for p in body.parts],
                )
                head = storage.head(row.object_key)
            if not 0 < head.size <= MAX_ORIGINAL_BYTES:
                raise denied(409)
            etag = head.etag or None
            row.completed_at = _now(session)
            row.status = "completed"
        session.flush()
        message = None
        if row.status == "completed":
            message = validation_job(
                session,
                organization=org,
                event=event_id,
                upload=row.id,
                filename=row.source_filename,
                etag=etag,
            )
        view = _session_view(session, row)
    _settle_aborts(context, actor, org, event_id, pending)
    if view.status != "completed":
        raise denied(409)
    assert message is not None
    _publish(context, message)
    return view


@router.post("/uploads/{upload_id}/abort", response_model=UploadSessionView)
def abort_session(
    event_id: UUID, upload_id: UUID, org: UploadOrg, actor: StaffDep, context: ContextDep
) -> UploadSessionView:
    pending: Pending = []
    _storage(context, org, event_id)  # Fail closed when no provider is configured.
    with _transaction(context, actor, org, event_id) as (session, member):
        row = _receipt(session, event_id, upload_id, member)
        _expire(session, row, pending)
        if row.status == "completed":
            raise denied(409)
        if row.status in LIVE:
            row.status = "aborted"
            # Logical abort survives provider/confirmation failures, just like expiry.
            _expire(session, row, pending)
        session.flush()
        view = _session_view(session, row)
    _settle_aborts(context, actor, org, event_id, pending)
    return view
