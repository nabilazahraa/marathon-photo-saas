"""Bib OCR v1: immutable evidence, live roster validation, candidate-only matching.

Only Worker.complete may apply results: it fences the job and commits outputs and
completion together. Photo locks serialize OCR versions. No external effects occur
inside that transaction. Migration 0012 preserves review decisions while auditing
association validity and retaining contributions from multiple recognition sources.
"""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.database import WorkerDatabase
from marathon_api.worker.bib_rematch import verify_matching
from marathon_api.worker.contracts import ErrorCode, Job, ProcessingFailure, ProcessingMessage
from marathon_api.worker.originals import OriginalStore
from marathon_api.worker.photo_purge import photo_deleted
from marathon_api.worker.publication import add_publication
from marathon_api.worker.recognition import (
    MAX_IMAGE_BYTES,
    Box,
    Detection,
    Recognition,
    RecognitionError,
    on_person,
)
from marathon_api.worker.runtime import ApplyResult, enqueue_job
from marathon_api.worker.validation import validate_original


class RematchBlocked(ProcessingFailure):
    def __init__(self) -> None:
        super().__init__(ErrorCode.BIB_REMATCH_BLOCKED)


_log = logging.getLogger("marathon.worker.bib_ocr")


def _rank(item: RowMapping) -> tuple[bool, Decimal]:
    return (bool(item["on_person"]), item["detection_confidence"] or Decimal(0))


@dataclass(frozen=True, repr=False)
class BibRules:
    allowed_characters: str = "0123456789"
    min_length: int = 1
    max_length: int = 6
    prefix: str | None = None

    def accepts(self, bib: str) -> bool:
        # Literal alphabet; no regex, case folding, stripping or integer conversion.
        return (
            self.min_length <= len(bib) <= self.max_length
            and all(c in self.allowed_characters for c in bib)
            and (self.prefix is None or bib.startswith(self.prefix))
        )


def recognition_image(data: bytes) -> bytes:
    """Create an in-memory, metadata-free JPEG within DetectText's Bytes limit."""
    validate_original(data, event_timezone=ZoneInfo("UTC"))
    with Image.open(BytesIO(data)) as source:
        source.draft("RGB", (4096, 4096))
        oriented = ImageOps.exif_transpose(source)
        clean = Image.new("RGB", oriented.size)
        clean.paste(oriented.convert("RGB"))
    clean.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
    for _ in range(8):
        output = BytesIO()
        clean.save(output, "JPEG", quality=90, optimize=True)
        image = output.getvalue()
        if len(image) <= MAX_IMAGE_BYTES:
            return image
        clean = clean.resize((max(1, clean.width * 3 // 4), max(1, clean.height * 3 // 4)))
    raise ValueError("recognition_image_unavailable")


_PHOTO = """SELECT original_object_key,original_sha256 FROM marathon.photos
    WHERE organization_id=:org AND event_id=:event AND id=:photo"""
_COMPLETED = """SELECT EXISTS (SELECT 1 FROM marathon.photo_processing_jobs
    WHERE organization_id=:org AND event_id=:event AND photo_id=:photo
      AND job_kind='bib_ocr' AND status='completed')"""


def rematch_photo(
    session: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
    photo_id: UUID,
    processing_version: int,
) -> ProcessingMessage:
    """Trusted producer only: enqueue a new version and durable publication atomically.

    No route or client selector grants authority. Caller supplies its authorized
    tenant transaction. Publish/recover after commit with the existing Publisher.
    Roster/rule triggers also create durable bounded event sweeps (migration 0012).
    """
    if processing_version <= 1:
        raise ValueError("invalid_rematch_version")
    params = dict(org=organization_id, event=event_id, photo=photo_id)
    if not session.scalar(text(_COMPLETED), params):
        raise ValueError("bib_evidence_unavailable")
    message = enqueue_job(
        session,
        organization_id=organization_id,
        event_id=event_id,
        photo_id=photo_id,
        job_kind="bib_ocr",
        processing_version=processing_version,
    )
    add_publication(session, message, "processing")
    return message


class BibOCRProcessor:
    def __init__(
        self,
        database: WorkerDatabase,
        originals: Callable[[UUID, UUID], OriginalStore],
        recognition: Recognition,
    ):
        verify_matching(database)
        self.database = database
        self.originals = originals
        self.recognition = recognition

    def prepare(self, job: Job) -> ApplyResult:
        if job.job_kind != "bib_ocr" or job.processing_version < 1:
            raise ValueError("invalid_bib_job")
        org, event = job.message.organization_id, job.message.event_id
        params = dict(org=org, event=event, photo=job.photo_id, job=job.message.job_id)
        with self.database.tenant(org) as session:
            row = session.execute(text(_PHOTO), params).mappings().one_or_none()
            if row is None:
                raise ValueError("photo_unavailable")
            if photo_deleted(session, org, event, job.photo_id):
                # P3-021: no DetectText call or evidence for a tombstoned photo.
                return lambda session: None
            key, checksum = row["original_object_key"], bytes(row["original_sha256"])
            snapshot = bool(
                session.scalar(
                    text("""SELECT EXISTS(SELECT 1 FROM marathon.photo_bib_snapshots
                WHERE organization_id=:org AND event_id=:event AND photo_id=:photo)"""),
                    params,
                )
            )
            rematching = bool(
                session.scalar(
                    text("""SELECT EXISTS(SELECT 1 FROM marathon.bib_rematch_jobs
                WHERE organization_id=:org AND event_id=:event AND job_id=:job)"""),
                    params,
                )
            )
            reuse = snapshot or rematching
        generated: tuple[Detection, ...] = ()
        people: tuple[Box, ...] | None = None
        if not reuse:
            data, _ = self.originals(org, event).read(key)
            if hashlib.sha256(data).digest() != checksum:
                raise ValueError("original_changed")
            image = recognition_image(data)
            generated = self.recognition.detect(image)
            if generated:
                # P4-012: a bib read on a person is shown without staff review. Without
                # person detection no placement is recorded, so the photo's bib matches
                # wait for staff as before; OCR itself still succeeds.
                try:
                    people = self.recognition.people(image)
                except RecognitionError:
                    _log.warning("bib_person_detection_unavailable")

        def apply(session: Session) -> None:
            session.execute(text("SELECT marathon.lock_bib_event(:event)"), params)
            current = session.execute(text(_PHOTO + " FOR UPDATE"), params).mappings().one_or_none()
            if (
                current is None
                or current["original_object_key"] != key
                or bytes(current["original_sha256"]) != checksum
            ):
                raise ValueError("bib_source_changed")
            # Deletion locks the same photo row, so this check is race-free: a photo
            # tombstoned during DetectText gets no evidence or candidates.
            if photo_deleted(session, org, event, job.photo_id):
                return
            # A concurrent version may have won during DetectText. The first fenced
            # commit owns the raw snapshot, including a successful empty response.
            if not reuse and not session.scalar(
                text("""SELECT EXISTS(SELECT 1
                FROM marathon.photo_bib_snapshots WHERE organization_id=:org
                AND event_id=:event AND photo_id=:photo)"""),
                params,
            ):
                session.execute(
                    text("""INSERT INTO marathon.photo_bib_snapshots
                    (organization_id,event_id,photo_id,original_sha256)
                    VALUES (:org,:event,:photo,:checksum)"""),
                    {**params, "checksum": checksum},
                )
                for detection in generated:
                    detected = uuid5(job.photo_id, f"{org}:{event}:" + detection.payload)
                    session.execute(
                        text("""INSERT INTO marathon.detected_bibs
                        (id,organization_id,event_id,photo_id,raw_ocr_text,bib_candidate,
                         bounding_box,detection_confidence)
                        VALUES (:id,:org,:event,:photo,:raw,:candidate,
                         CAST(:box AS jsonb),:confidence)
                        ON CONFLICT (id) DO NOTHING"""),
                        {
                            **params,
                            "id": detected,
                            "raw": detection.text,
                            "candidate": detection.text.strip(),
                            "box": detection.payload,
                            "confidence": detection.confidence,
                        },
                    )
                    if people is not None:
                        session.execute(
                            text("""INSERT INTO marathon.detected_bib_placements
                            (organization_id,event_id,photo_id,detected_bib_id,on_person)
                            VALUES (:org,:event,:photo,:detected,:on_person)
                            ON CONFLICT DO NOTHING"""),
                            {
                                **params,
                                "detected": detected,
                                "on_person": on_person(detection, people),
                            },
                        )
            rule = (
                session.execute(
                    text("""SELECT allowed_characters,min_length,max_length,prefix
                FROM marathon.event_bib_rules WHERE organization_id=:org AND event_id=:event"""),
                    params,
                )
                .mappings()
                .one_or_none()
            )
            # Migration 0010 guarantees a row per event. Missing security state fails closed.
            if rule is None:
                raise ValueError("bib_rules_unavailable")
            rules = BibRules(**rule)
            evidence = (
                session.execute(
                    text("""SELECT b.id,b.raw_ocr_text,b.bib_candidate,
                b.corrected_bib_number,b.detection_confidence,
                COALESCE(l.on_person,false) AS on_person FROM marathon.detected_bibs b
                LEFT JOIN marathon.detected_bib_placements l
                  ON (l.organization_id,l.event_id,l.photo_id,l.detected_bib_id)
                    =(b.organization_id,b.event_id,b.photo_id,b.id)
                WHERE b.organization_id=:org AND b.event_id=:event AND b.photo_id=:photo
                ORDER BY b.id"""),
                    params,
                )
                .mappings()
                .all()
            )
            best: dict[str, RowMapping] = {}
            for item in evidence:
                bib = (
                    item["corrected_bib_number"]
                    if item["corrected_bib_number"] is not None
                    else item["raw_ocr_text"]
                )
                if rules.accepts(bib):
                    # P4-012: a read of the number on a person outranks one off a person (a
                    # banner), so a banner read cannot hide the runner's own; then confidence.
                    previous = best.get(bib)
                    if previous is None or _rank(item) > _rank(previous):
                        best[bib] = item
            # organization_id is intentionally unreadable on registrations. The
            # worker SELECT projection is id,event_id,bib_number,status; FORCE RLS
            # supplies organization isolation. Never SELECT * or join on its org.
            roster = (
                session.execute(
                    text("""SELECT id,bib_number FROM marathon.registrations
                WHERE event_id=:event AND status='active' AND bib_number=ANY(:bibs)"""),
                    {"event": event, "bibs": list(best)},
                )
                .mappings()
                .all()
            )
            valid = {r["id"]: best[r["bib_number"]] for r in roster}
            for registration, item in valid.items():
                session.execute(
                    text("""SELECT marathon.contribute_photo_match(:event,:photo,:registration,
                        'bib',:bib,NULL,NULL,:confidence)"""),
                    {
                        **params,
                        "registration": registration,
                        "bib": item["id"],
                        "confidence": item["detection_confidence"],
                    },
                )
            session.execute(
                text("SELECT marathon.refresh_photo_match_validity(:event,:photo)"), params
            )
            # Never update a photo's publication/processing state or a review decision.

        return apply
