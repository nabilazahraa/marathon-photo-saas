"""P4-003 step 1: event photo face indexing, per event, behind the organizer attestation.

Indexing for an event runs only when every one of these holds in the same tenant
transaction: an active organizer attestation (migration 0019), indexing enabled on the
event's ``aws_rekognition`` config, the config's collection is exactly this event's
deterministic collection, no collection deletion is requested or done, the event's
face-data deadline has not passed (gallery close or 90 days), the photo is not
tombstoned, and the canonical accepted-original evidence agrees with the photo.

The check runs at scheduling, at claim, immediately before and after the provider call,
and again inside the fenced apply. A face found after the gate closes is deleted from
the provider straight away; anything a crash leaves behind is removed with the whole
collection by the retention sweep (``face_retention``). No participant data, match,
enrollment, search or publication is written here.

Nothing constructs this runtime on hosted stacks yet: the Lambda entrypoint still uses
the always-deny claim until the wiring change after the shared contract merges.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.database import WorkerDatabase
from marathon_api.worker.bib_ocr import recognition_image
from marathon_api.worker.contracts import (
    ErrorCode,
    Job,
    ProcessingFailure,
    ProcessingMessage,
)
from marathon_api.worker.face_provider import FaceProvider, IndexedFace, collection_id
from marathon_api.worker.originals import OriginalStore
from marathon_api.worker.runtime import ApplyResult, Processor, Worker

PROVIDER = "aws_rekognition"

_GATE = """SELECT a.face_collection_reference, s.delete_after,
        p.original_object_key, p.original_sha256
    FROM marathon.event_ai_configs a
    JOIN marathon.photos p ON (p.organization_id,p.event_id)=(a.organization_id,a.event_id)
    CROSS JOIN LATERAL marathon.event_face_data_state(a.organization_id,a.event_id) s
    WHERE a.organization_id=:org AND a.event_id=:event AND p.id=:photo
      AND a.provider=:provider AND a.face_collection_reference=:collection
      AND a.face_indexing_enabled AND a.collection_deletion_requested_at IS NULL
      AND a.collection_deleted_at IS NULL
      AND s.attested AND NOT s.due
      AND NOT EXISTS(SELECT 1 FROM marathon.photo_deletions d
          WHERE (d.organization_id,d.event_id,d.photo_id)=(p.organization_id,p.event_id,p.id))
      AND EXISTS(SELECT 1 FROM marathon.photo_usage_events u
          WHERE (u.organization_id,u.event_id,u.photo_id)=
            (p.organization_id,p.event_id,p.id) AND u.usage_kind='accepted_original')
      AND EXISTS(SELECT 1 FROM marathon.photo_validation_jobs v
          JOIN marathon.photo_upload_sessions s2 ON
            (s2.organization_id,s2.event_id,s2.id)=
            (v.organization_id,v.event_id,v.upload_session_id)
          WHERE (v.organization_id,v.event_id,v.photo_id)=
            (p.organization_id,p.event_id,p.id) AND v.status='accepted'
            AND v.validated_sha256=p.original_sha256 AND s2.status='completed'
            AND s2.upload_batch_id=p.upload_batch_id
            AND s2.object_key=p.original_object_key)"""


def indexing_config(
    session: Session, organization: UUID, event: UUID, photo: UUID, *, lock: bool = False
) -> RowMapping | None:
    """The single real-provider indexing gate, under the caller's tenant RLS.

    ``lock`` first takes the event's advisory lock, which the deletion-request
    function also takes, so indexing results and a deletion request serialize.
    """
    if lock:
        session.execute(
            text("SELECT pg_advisory_xact_lock(marathon.face_event_lock_key(:org,:event))"),
            dict(org=organization, event=event),
        )
    return (
        session.execute(
            text(_GATE),
            dict(
                org=organization,
                event=event,
                photo=photo,
                provider=PROVIDER,
                collection=collection_id(organization, event),
            ),
        )
        .mappings()
        .one_or_none()
    )


def enqueue_face_index(
    session: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
    photo_id: UUID,
    processing_version: int = 1,
    max_attempts: int = 5,
) -> ProcessingMessage:
    """Insert once under the caller's tenant transaction; publish only after commit.

    Refuses unless the gate is open. Temporary twin of ``runtime.enqueue_job`` for
    face jobs until the post-contract wiring routes that function through this gate.
    """
    if type(processing_version) is not int or processing_version < 1:
        raise ValueError("invalid_job_configuration")
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
        raise ValueError("invalid_job_configuration")
    if indexing_config(session, organization_id, event_id, photo_id) is None:
        raise ValueError("face_index_unavailable")
    params = dict(
        org=organization_id,
        event=event_id,
        photo=photo_id,
        version=processing_version,
        maximum=max_attempts,
    )
    job_id = session.scalar(
        text("""INSERT INTO marathon.photo_processing_jobs
            (organization_id,event_id,photo_id,job_kind,processing_version,max_attempts)
        VALUES (:org,:event,:photo,'face_index',:version,:maximum)
        ON CONFLICT (organization_id,event_id,photo_id,job_kind,processing_version)
            DO NOTHING RETURNING id"""),
        params,
    )
    if job_id is None:
        job_id = session.scalar(
            text("""SELECT id FROM marathon.photo_processing_jobs WHERE organization_id=:org
            AND event_id=:event AND photo_id=:photo AND job_kind='face_index'
            AND processing_version=:version"""),
            params,
        )
    if job_id is None:
        raise RuntimeError("job_unavailable")
    return ProcessingMessage(organization_id=organization_id, event_id=event_id, job_id=job_id)


def _disabled() -> ProcessingFailure:
    return ProcessingFailure(ErrorCode.BIOMETRICS_DISABLED)


class FaceIndexProcessor:
    def __init__(
        self,
        database: WorkerDatabase,
        originals: Callable[[UUID, UUID], OriginalStore],
        provider: FaceProvider,
    ):
        self.database = database
        self.originals = originals
        self.provider = provider

    def _gate(self, job: Job) -> RowMapping | None:
        org, event = job.message.organization_id, job.message.event_id
        with self.database.tenant(org) as session:
            return indexing_config(session, org, event, job.photo_id)

    def prepare(self, job: Job) -> ApplyResult:
        if job.job_kind != "face_index" or job.processing_version < 1:
            raise ValueError("invalid_face_job")
        org, event, photo = job.message.organization_id, job.message.event_id, job.photo_id
        config = self._gate(job)
        if config is None:
            raise _disabled()
        collection = str(config["face_collection_reference"])
        data, _ = self.originals(org, event).read(str(config["original_object_key"]))
        if hashlib.sha256(data).digest() != bytes(config["original_sha256"]):
            raise ValueError("original_changed")
        image = recognition_image(data)
        # Re-evaluate immediately before the provider call; abort if the gate closed.
        if self._gate(job) is None:
            raise _disabled()
        self.provider.ensure_collection(collection)
        faces = self.provider.index_faces(collection, image, photo.hex)
        if faces and self._gate(job) is None:
            # Closed during the call: remove what was just indexed, record nothing.
            try:
                self.provider.delete_faces(collection, tuple(f.face_id for f in faces))
            except Exception:
                pass  # The collection-level deletion at the deadline is the backstop.
            raise _disabled()
        return self._apply(job, collection, faces)

    @staticmethod
    def _apply(job: Job, collection: str, faces: tuple[IndexedFace, ...]) -> ApplyResult:
        org, event, photo = job.message.organization_id, job.message.event_id, job.photo_id

        def apply(session: Session) -> None:
            params = dict(org=org, event=event, photo=photo)
            session.execute(
                text("""SELECT id FROM marathon.photos WHERE organization_id=:org
                AND event_id=:event AND id=:photo FOR UPDATE"""),
                params,
            ).one()
            config = indexing_config(session, org, event, photo, lock=True)
            if config is None or config["face_collection_reference"] != collection:
                raise _disabled()
            for face in faces:
                session.execute(
                    text("""INSERT INTO marathon.detected_faces
                    (id,organization_id,event_id,photo_id,provider_face_reference,
                     bounding_box,detection_confidence,retention_until)
                    VALUES (:id,:org,:event,:photo,:reference,CAST(:box AS jsonb),
                            :confidence,:retention)
                    ON CONFLICT DO NOTHING"""),
                    {
                        **params,
                        "id": uuid5(photo, f"face:{job.processing_version}:{face.face_id}"),
                        "reference": face.face_id,
                        "box": _box_json(face),
                        "confidence": face.confidence,
                        "retention": config["delete_after"],
                    },
                )
            # No match, enrollment, consent, session, publication or entitlement write.

        return apply


def _box_json(face: IndexedFace) -> str:
    return json.dumps(face.bounding_box(), sort_keys=True, separators=(",", ":"))


class FaceIndexClaim:
    """Mixin for a Worker: claims a face job only through the real indexing gate.

    It applies only when this runtime's own ``face_index`` processor is a
    ``FaceIndexProcessor``; any other registration keeps the always-deny claim.
    """

    processors: dict[str, Processor]

    def _synthetic_face_claim(self, session: Session, row: RowMapping) -> bool:
        return isinstance(self.processors.get("face_index"), FaceIndexProcessor) and (
            indexing_config(session, row["organization_id"], row["event_id"], row["photo_id"])
            is not None
        )


class FaceIndexWorker(FaceIndexClaim, Worker):
    def __init__(
        self,
        database: WorkerDatabase,
        originals: Callable[[UUID, UUID], OriginalStore],
        provider: FaceProvider,
        processors: Mapping[str, Processor] | None = None,
        **options: Any,
    ):
        extra = dict(processors or {})
        if "face_index" in extra:
            raise ValueError("invalid_worker_configuration")
        extra["face_index"] = FaceIndexProcessor(database, originals, provider)
        super().__init__(database, extra, **options)
