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

The Lambda entrypoint builds ``FacePipelineWorker``. On hosted stacks the gate stays
closed until P4-004 lets an organizer record an attestation: no service role can write
one (migration 0019).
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
from marathon_api.worker.contracts import ErrorCode, Job, ProcessingFailure
from marathon_api.worker.face_indexing import indexing_config
from marathon_api.worker.face_provider import FaceProvider, IndexedFace
from marathon_api.worker.originals import OriginalStore
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.queue import Queue
from marathon_api.worker.runtime import ApplyResult, Processor, Worker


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


class FacePipelineWorker(FaceIndexClaim, PipelineWorker):
    """Hosted pipeline runtime with the real face claim and processor installed."""

    def __init__(
        self,
        database: WorkerDatabase,
        processors: Mapping[str, Processor],
        queue: Queue,
        stores: Callable[[UUID, UUID], OriginalStore],
        provider: FaceProvider,
        **options: Any,
    ):
        extra = dict(processors)
        if "face_index" in extra:
            raise ValueError("invalid_worker_configuration")
        extra["face_index"] = FaceIndexProcessor(database, stores, provider)
        super().__init__(database, extra, queue, stores, **options)

    @property
    def face_provider(self) -> FaceProvider:
        processor = self.processors["face_index"]
        assert isinstance(processor, FaceIndexProcessor)
        return processor.provider
