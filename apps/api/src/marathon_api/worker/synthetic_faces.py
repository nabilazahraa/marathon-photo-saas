"""Offline P3-015 test capability; never imported by the Lambda entrypoint.

Inputs are artificial numbered slots, explicitly bound to disposable test photos.
There is no image reader, biometric model, participant identity or provider port.
"""

import json
from dataclasses import dataclass
from types import MappingProxyType
from uuid import UUID, uuid5

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.database import WorkerDatabase
from marathon_api.worker.contracts import Job
from marathon_api.worker.face_indexing import collection_reference, eligible_photo
from marathon_api.worker.runtime import ApplyResult, Worker


class SyntheticFaceError(ValueError):
    def __init__(self) -> None:
        super().__init__("synthetic_face_unavailable")


@dataclass(frozen=True, repr=False)
class SyntheticEvidence:
    organization: UUID
    event: UUID
    photo: UUID
    version: int
    slots: tuple[int, ...]

    def __post_init__(self) -> None:
        if (
            any(type(v) is not UUID for v in (self.organization, self.event, self.photo))
            or type(self.version) is not int
            or not 1 <= self.version <= 2147483647
            or type(self.slots) is not tuple
            or len(self.slots) > 32
            or any(type(v) is not int or not 0 <= v < 32 for v in self.slots)
            or tuple(sorted(set(self.slots))) != self.slots
        ):
            raise SyntheticFaceError()


@dataclass(frozen=True, repr=False)
class SyntheticDetection:
    id: UUID
    reference: str
    payload: str


class SyntheticRecognizer:
    """Pure bounded function; no shared index, network client or mutable cache."""

    def detect(
        self, evidence: SyntheticEvidence, collection: str
    ) -> tuple[SyntheticDetection, ...]:
        if type(evidence) is not SyntheticEvidence or collection != collection_reference(
            evidence.organization, evidence.event
        ):
            raise SyntheticFaceError()
        return tuple(
            SyntheticDetection(
                uuid5(evidence.photo, f"{collection}:{evidence.version}:{slot}"),
                f"{collection}:{evidence.photo.hex}:v{evidence.version}:s{slot}",
                json.dumps(
                    {"synthetic_p3_015": True, "version": evidence.version, "slot": slot},
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            for slot in evidence.slots
        )


def lookup_detections(
    session: Session, evidence: SyntheticEvidence, collection: str
) -> tuple[UUID, ...]:
    """Retrieve known synthetic observations, never search participant identities.

    Caller supplies its authorized transaction; missing tenant context denies the
    canonical eligibility query. Every reference includes event, photo and version.
    """
    expected = SyntheticRecognizer().detect(evidence, collection)
    if eligible_photo(session, evidence.organization, evidence.event, evidence.photo) is None:
        raise SyntheticFaceError()
    return tuple(
        session.scalars(
            text("""SELECT id FROM marathon.detected_faces
            WHERE organization_id=:org AND event_id=:event AND photo_id=:photo
              AND provider_face_reference=ANY(:references)
              AND provider_deletion_requested_at IS NULL AND provider_deleted_at IS NULL
              AND (retention_until IS NULL OR retention_until>clock_timestamp())
            ORDER BY id LIMIT 32"""),
            dict(
                org=evidence.organization,
                event=evidence.event,
                photo=evidence.photo,
                references=[v.reference for v in expected],
            ),
        )
    )


def _matches(job: Job, row: RowMapping) -> bool:
    return bool(
        row["organization_id"] == job.message.organization_id
        and row["event_id"] == job.message.event_id
        and row["id"] == job.message.job_id
        and row["photo_id"] == job.photo_id
        and row["job_kind"] == job.job_kind == "face_index"
        and row["processing_version"] == job.processing_version
        and row["status"] == "running"
        and row["lease_owner"] == job.lease_owner
        and row["attempt_count"] == job.attempt_count
        and row["lease_expires_at"] > row["db_now"]
    )


class _SyntheticProcessor:
    def __init__(self, database: WorkerDatabase, evidence: tuple[SyntheticEvidence, ...]):
        self.database = database
        self.evidence = MappingProxyType(
            {(e.organization, e.event, e.photo, e.version): e for e in evidence}
        )

    def prepare(self, job: Job) -> ApplyResult:
        evidence = self.evidence.get(
            (
                job.message.organization_id,
                job.message.event_id,
                job.photo_id,
                job.processing_version,
            )
        )
        if evidence is None:
            raise SyntheticFaceError()
        collection = collection_reference(evidence.organization, evidence.event)
        generated = SyntheticRecognizer().detect(evidence, collection)

        def apply(session: Session) -> None:
            params = dict(
                org=evidence.organization,
                event=evidence.event,
                photo=evidence.photo,
                job=job.message.job_id,
            )
            row = (
                session.execute(
                    text("""SELECT *,clock_timestamp() AS db_now
                FROM marathon.photo_processing_jobs WHERE organization_id=:org
                AND event_id=:event AND id=:job FOR UPDATE"""),
                    params,
                )
                .mappings()
                .one_or_none()
            )
            if row is None or not _matches(job, row):
                raise SyntheticFaceError()
            # Serialize versions for this photo; immutable per-version IDs make
            # concurrent replay converge without overwriting earlier evidence.
            session.execute(
                text("""SELECT id FROM marathon.photos WHERE organization_id=:org
                AND event_id=:event AND id=:photo FOR UPDATE"""),
                params,
            ).one()
            config = eligible_photo(session, evidence.organization, evidence.event, evidence.photo)
            if config is None or config["face_collection_reference"] != collection:
                raise SyntheticFaceError()
            for detection in generated:
                session.execute(
                    text("""INSERT INTO marathon.detected_faces
                    (id,organization_id,event_id,photo_id,provider_face_reference,
                     bounding_box,retention_until)
                    VALUES (:id,:org,:event,:photo,:reference,CAST(:payload AS jsonb),:retention)
                    ON CONFLICT (id) DO NOTHING"""),
                    {
                        **params,
                        "id": detection.id,
                        "reference": detection.reference,
                        "payload": detection.payload,
                        "retention": config["face_retention_until"],
                    },
                )
            # No match, enrollment, consent, session, publication or entitlement write.

        return apply


class SyntheticFaceTestWorker(Worker):
    """Explicit test construction, restricted LOGIN, local disposable PostgreSQL 17.

    No processor map or enablement option is accepted. Merely registering a
    processor on Worker/PipelineWorker cannot reach this construction path.
    """

    def __init__(self, database: WorkerDatabase, evidence: tuple[SyntheticEvidence, ...]):
        if (
            type(evidence) is not tuple
            or len(evidence) > 100
            or any(type(e) is not SyntheticEvidence for e in evidence)
            or len({(e.organization, e.event, e.photo, e.version) for e in evidence})
            != len(evidence)
            or database.worker.url.host not in {"127.0.0.1", "localhost", "::1"}
        ):
            raise SyntheticFaceError()
        database.verify_validation()
        with database.worker.connect() as connection:
            safe = connection.scalar(
                text("""SELECT
                current_database() ~ '^marathon_photo_test_[a-zA-Z0-9_]+$'
                AND current_setting('server_version_num')::int BETWEEN 170000 AND 179999""")
            )
            if not safe:
                raise SyntheticFaceError()
        self._synthetic = _SyntheticProcessor(database, evidence)
        super().__init__(database, {"face_index": self._synthetic})

    def _synthetic_face_claim(self, session: Session, row: RowMapping) -> bool:
        identity = (
            row["organization_id"],
            row["event_id"],
            row["photo_id"],
            row["processing_version"],
        )
        return (
            self.processors.get("face_index") is self._synthetic
            and identity in self._synthetic.evidence
            and eligible_photo(session, *identity[:3]) is not None
        )
