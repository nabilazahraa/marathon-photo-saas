"""Atomic photo, usage and downstream-job writes for validated upload receipts.

CompletedOriginal is trusted persisted state, never wire input. PipelineWorker
rechecks the live authority and lease before invoking this internal primitive.
The caller commits its terminal validation result in the same transaction.
"""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import mutation_timeouts
from marathon_api.storage import Namespace, _validate_key
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.runtime import enqueue_job
from marathon_api.worker.validation import ImageMetadata


@dataclass(frozen=True, repr=False)
class CompletedOriginal:
    organization_id: UUID
    event_id: UUID
    upload_batch_id: UUID
    uploader_membership_id: UUID
    object_key: str
    source_filename: str | None


@dataclass(frozen=True)
class Acceptance:
    state: Literal["accepted", "duplicate"]
    photo_id: UUID
    jobs: tuple[ProcessingMessage, ...] = field(default=(), repr=False)


def _scope(session: Session, original: CompletedOriginal) -> dict[str, object]:
    if session.scalar(text("SELECT current_setting('marathon.organization_id',true)")) != str(
        original.organization_id
    ):
        raise ValueError("original_scope_unavailable")
    if _validate_key(original.object_key, original.organization_id, original.event_id) != (
        Namespace.ORIGINALS
    ):
        raise ValueError("original_scope_unavailable")
    params: dict[str, object] = {
        "org": original.organization_id,
        "event": original.event_id,
        "batch": original.upload_batch_id,
        "uploader": original.uploader_membership_id,
    }
    return params


def original_timezone(session: Session, original: CompletedOriginal) -> ZoneInfo:
    mutation_timeouts(session)
    params = _scope(session, original)
    zone = session.scalar(
        text("""SELECT e.timezone_name FROM marathon.photo_upload_batches b
        JOIN marathon.events e ON (e.organization_id,e.id)=(b.organization_id,b.event_id)
        JOIN marathon.organization_memberships m ON (m.organization_id,m.id)=
            (b.organization_id,b.uploader_membership_id)
        WHERE b.organization_id=:org AND b.event_id=:event AND b.id=:batch
            AND b.uploader_membership_id=:uploader
            AND m.status='active' AND m.role IN ('owner','admin','photographer')"""),
        params,
    )
    if zone is None:
        raise ValueError("original_scope_unavailable")
    return ZoneInfo(zone)


def accept_original(
    session: Session, original: CompletedOriginal, metadata: ImageMetadata
) -> Acceptance:
    """Apply only inside a caller-owned, root-guarded tenant transaction.

    Photo, accepted_original ledger entry and BOTH canonical downstream jobs commit
    together. No object deletion or queue send is permitted in this transaction.
    Receipt terminal state must be added in the SAME transaction by integration.
    """
    params = _scope(session, original)
    original_timezone(session, original)  # Recheck live batch/member/event on application.
    if original.source_filename is not None and (
        not 1 <= len(original.source_filename) <= 255
        or any(ord(c) < 32 or c in "/\\" for c in original.source_filename)
    ):
        raise ValueError("invalid_source_filename")
    params.update(
        key=original.object_key,
        filename=original.source_filename,
        sha=metadata.sha256,
        size=metadata.byte_size,
        width=metadata.width,
        height=metadata.height,
        captured=metadata.captured_at,
    )
    photo_id = session.scalar(
        text("""INSERT INTO marathon.photos (organization_id,event_id,upload_batch_id,
            source_filename,original_object_key,original_sha256,byte_size,mime_type,
            width_px,height_px,captured_at,publication_status,processing_status)
        VALUES (:org,:event,:batch,:filename,:key,:sha,:size,'image/jpeg',:width,:height,
            :captured,'hidden','pending')
        ON CONFLICT DO NOTHING RETURNING id"""),
        params,
    )
    if photo_id is None:
        rows = (
            session.execute(
                text("""SELECT id,original_object_key,original_sha256,upload_batch_id,
                source_filename,byte_size,width_px,height_px,captured_at
            FROM marathon.photos WHERE organization_id=:org AND event_id=:event
                AND (original_sha256=:sha OR original_object_key=:key)"""),
                params,
            )
            .mappings()
            .all()
        )
        if len(rows) != 1:
            raise ValueError("original_identity_conflict")
        row = rows[0]
        if row["original_object_key"] != original.object_key:
            return Acceptance("duplicate", row["id"])
        if (
            bytes(row["original_sha256"]) != metadata.sha256
            or row["upload_batch_id"] != original.upload_batch_id
            or row["source_filename"] != original.source_filename
            or row["byte_size"] != metadata.byte_size
            or row["width_px"] != metadata.width
            or row["height_px"] != metadata.height
            or row["captured_at"] != metadata.captured_at
        ):
            raise ValueError("original_identity_conflict")
        photo_id = row["id"]
    session.execute(
        text("""INSERT INTO marathon.photo_usage_events
        (organization_id,event_id,photo_id,usage_kind,photo_delta)
        VALUES (:org,:event,:photo,'accepted_original',1)
        ON CONFLICT (organization_id,event_id,photo_id,usage_kind) DO NOTHING"""),
        {**params, "photo": photo_id},
    )
    kinds: tuple[Literal["preview", "bib_ocr"], ...] = ("preview", "bib_ocr")
    jobs = tuple(
        enqueue_job(
            session,
            organization_id=original.organization_id,
            event_id=original.event_id,
            photo_id=photo_id,
            job_kind=kind,
        )
        for kind in kinds
    )
    return Acceptance("accepted", photo_id, jobs)
