"""Pre-photo validation and duplicate cleanup in the existing SQS worker.

Every message resolves persisted org/event/job relationships under RLS. Authority
is rechecked/locked at claim AND result application. No network/decoding is done
inside the validation write transaction. Cleanup uses the original-reference lock
shared with all photo inserts and conditionally removes only rejected duplicates.
"""

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.database import WorkerDatabase, mutation_timeouts, root_mutation_transaction
from marathon_api.worker.acceptance import CompletedOriginal, accept_original
from marathon_api.worker.bib_rematch import schedule_page
from marathon_api.worker.contracts import Outcome, ProcessingMessage
from marathon_api.worker.face_indexing import face_index_eligible
from marathon_api.worker.failures import note_failure
from marathon_api.worker.originals import OriginalChanged, OriginalMissing, OriginalStore
from marathon_api.worker.publication import Publisher, add_publication
from marathon_api.worker.queue import Queue
from marathon_api.worker.runtime import Processor, Worker, enqueue_job
from marathon_api.worker.validation import InvalidOriginal, validate_original

_SELECT = """SELECT j.*,s.object_key,s.upload_batch_id,b.uploader_membership_id,e.timezone_name,
    clock_timestamp() AS db_now FROM marathon.photo_validation_jobs j
    JOIN marathon.photo_upload_sessions s ON (s.organization_id,s.event_id,s.id)=
      (j.organization_id,j.event_id,j.upload_session_id)
    JOIN marathon.photo_upload_batches b ON (b.organization_id,b.event_id,b.id)=
      (s.organization_id,s.event_id,s.upload_batch_id)
    JOIN marathon.events e ON (e.organization_id,e.id)=(j.organization_id,j.event_id)
    WHERE j.organization_id=:org AND j.event_id=:event AND j.id=:id"""


def _params(message: ProcessingMessage) -> dict[str, Any]:
    return dict(org=message.organization_id, event=message.event_id, id=message.job_id)


@dataclass(frozen=True, repr=False)
class ValidationClaim:
    message: ProcessingMessage
    original: CompletedOriginal
    timezone: ZoneInfo
    token: str
    etag: str | None


class PipelineWorker(Worker):
    def __init__(
        self,
        database: WorkerDatabase,
        processors: Mapping[str, Processor],
        queue: Queue,
        stores: Callable[[UUID, UUID], OriginalStore],
        **options: Any,
    ):
        super().__init__(database, processors, **options)
        try:
            database.verify_validation()
            database.verify_cleanup()
        except Exception:
            database.close()
            raise
        self.publisher = Publisher(database, queue)
        self.stores = stores

    def _row(
        self, session: Session, message: ProcessingMessage, *, lock: bool = False
    ) -> RowMapping | None:
        return (
            session.execute(text(_SELECT + (" FOR UPDATE OF j" if lock else "")), _params(message))
            .mappings()
            .one_or_none()
        )

    def _authorize(self, session: Session, message: ProcessingMessage) -> bool:
        return bool(
            session.scalar(
                text("SELECT marathon.lock_validation_scope(:id)"), {"id": message.job_id}
            )
        )

    def _terminal(self, message: ProcessingMessage) -> Outcome:
        return (
            Outcome("completed")
            if self.publisher.related(message)
            else Outcome("retry", self.backoff_seconds)
        )

    def _reject(
        self, session: Session, message: ProcessingMessage, code: str, *, dead: bool = False
    ) -> None:
        session.execute(
            text("""UPDATE marathon.photo_validation_jobs SET status=:status,
            rejection_code=:code,lease_owner=NULL,lease_expires_at=NULL,
            finished_at=clock_timestamp(),updated_at=clock_timestamp()
            WHERE organization_id=:org AND event_id=:event AND id=:id"""),
            {**_params(message), "status": "dead_letter" if dead else "rejected", "code": code},
        )

    def claim_validation(self, message: ProcessingMessage) -> ValidationClaim | Outcome:
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            snapshot = self._row(session, message)
            if snapshot is None:
                return Outcome("retry", self.backoff_cap_seconds)
            if snapshot["status"] in {"accepted", "rejected", "duplicate"}:
                return Outcome("completed")
            if snapshot["status"] == "dead_letter":
                return Outcome("dead_letter", self.backoff_cap_seconds)
            # Never take the job lock before the authority/batch locks.
            allowed = self._authorize(session, message)
            row = self._row(session, message, lock=True)
            assert row is not None
            if row["status"] in {"accepted", "rejected", "duplicate"}:
                return Outcome("completed")
            if row["status"] == "dead_letter":
                return Outcome("dead_letter", self.backoff_cap_seconds)
            if row["status"] == "running" and row["lease_expires_at"] > row["db_now"]:
                return Outcome(
                    "retry",
                    max(1, math.ceil((row["lease_expires_at"] - row["db_now"]).total_seconds())),
                )
            if row["next_attempt_at"] > row["db_now"]:
                return Outcome(
                    "retry",
                    max(1, math.ceil((row["next_attempt_at"] - row["db_now"]).total_seconds())),
                )
            if not allowed:
                self._reject(session, message, "authority_revoked")
                return Outcome("completed")
            if row["attempt_count"] >= min(row["max_attempts"], self.max_attempts):
                self._reject(session, message, "retries_exhausted", dead=True)
                return Outcome("dead_letter", self.backoff_cap_seconds)
            token = str(uuid4())
            session.execute(
                text("""UPDATE marathon.photo_validation_jobs SET status='running',
                attempt_count=attempt_count+1,lease_owner=:token,
                lease_expires_at=clock_timestamp()+make_interval(secs=>:lease),
                updated_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                {**_params(message), "token": token, "lease": self.lease_seconds},
            )
            original = CompletedOriginal(
                message.organization_id,
                message.event_id,
                row["upload_batch_id"],
                row["uploader_membership_id"],
                row["object_key"],
                row["source_filename"],
            )
            return ValidationClaim(
                message, original, ZoneInfo(row["timezone_name"]), token, row["expected_etag"]
            )

    def _fence_validation(self, session: Session, claim: ValidationClaim) -> RowMapping | None:
        row = self._row(session, claim.message, lock=True)
        if row is None or row["status"] != "running" or row["lease_owner"] != claim.token:
            return None
        return row if row["lease_expires_at"] > row["db_now"] else None

    def validate(self, message: ProcessingMessage) -> Outcome:
        claimed = self.claim_validation(message)
        if isinstance(claimed, Outcome):
            return self._terminal(message) if claimed.state == "completed" else claimed
        metadata = None
        etag = None
        rejection = None
        try:
            data, etag = self.stores(message.organization_id, message.event_id).read(
                claimed.original.object_key, etag=claimed.etag
            )
            metadata = validate_original(data, event_timezone=claimed.timezone)
        except InvalidOriginal as exc:
            rejection = exc.code
        except OriginalMissing:
            rejection = "missing_original"
        except OriginalChanged:
            rejection = "object_changed"
        except Exception as exc:
            note_failure("validation_read", exc)
            return self.fail_validation(claimed)
        try:
            with (
                self.database.tenant(message.organization_id) as session,
                root_mutation_transaction(session),
            ):
                mutation_timeouts(session)
                allowed = self._authorize(session, message)
                row = self._fence_validation(session, claimed)
                if row is None:
                    return Outcome("retry", self.backoff_seconds)
                if not allowed:
                    self._reject(session, message, "authority_revoked")
                elif rejection is not None:
                    self._reject(session, message, rejection)
                else:
                    assert metadata is not None and etag is not None
                    result = accept_original(session, claimed.original, metadata)
                    for job in result.jobs:
                        add_publication(session, job, "processing")
                    if result.state == "duplicate":
                        cleanup_message = message.model_copy(
                            update={"job_id": row["cleanup_job_id"]}
                        )
                        add_publication(session, cleanup_message, "cleanup", message.job_id)
                    completed = session.scalar(
                        text("""UPDATE marathon.photo_validation_jobs SET
                        status=:status,photo_id=:photo,validated_sha256=:sha,observed_etag=:etag,
                        rejection_code=:code,cleanup_status=:cleanup,lease_owner=NULL,
                        lease_expires_at=NULL,
                        finished_at=clock_timestamp(),updated_at=clock_timestamp()
                        WHERE organization_id=:org AND event_id=:event AND id=:id
                          AND lease_owner=:token AND lease_expires_at>clock_timestamp()
                          RETURNING id"""),
                        {
                            **_params(message),
                            "status": result.state,
                            "photo": result.photo_id,
                            "sha": metadata.sha256,
                            "etag": etag,
                            "code": "duplicate" if result.state == "duplicate" else None,
                            "cleanup": "pending" if result.state == "duplicate" else "not_required",
                            "token": claimed.token,
                        },
                    )
                    if completed is None:
                        raise RuntimeError("lease_lost")
                    # Check only after the canonical accepted receipt exists. The
                    # optional job and publication still commit with acceptance.
                    if result.state == "accepted" and face_index_eligible(
                        session, message.organization_id, message.event_id, result.photo_id
                    ):
                        face_job = enqueue_job(
                            session,
                            organization_id=message.organization_id,
                            event_id=message.event_id,
                            photo_id=result.photo_id,
                            job_kind="face_index",
                        )
                        add_publication(session, face_job, "processing")
            return self._terminal(message)
        except Exception as exc:
            note_failure("validation_commit", exc)
            return self.fail_validation(claimed)

    def fail_validation(self, claim: ValidationClaim) -> Outcome:
        message = claim.message
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            row = self._fence_validation(session, claim)
            if row is None:
                return Outcome("retry", self.backoff_seconds)
            if row["attempt_count"] >= min(row["max_attempts"], self.max_attempts):
                self._reject(session, message, "processing_failed", dead=True)
                return Outcome("dead_letter", self.backoff_cap_seconds)
            delay = self.backoff(row["attempt_count"])
            session.execute(
                text("""UPDATE marathon.photo_validation_jobs SET status='queued',
                lease_owner=NULL,lease_expires_at=NULL,last_error_code='processing_failed',
                next_attempt_at=clock_timestamp()+make_interval(secs=>:delay),
                updated_at=clock_timestamp()
                WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                {**_params(message), "delay": delay},
            )
        return Outcome("retry", delay)

    def cleanup(self, message: ProcessingMessage, validation: UUID) -> Outcome:
        canonical = message.model_copy(update={"job_id": validation})
        # Persist the cleanup claim separately from deletion. It survives process death.
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            row = self._row(session, canonical, lock=True)
            if (
                row is None
                or row["cleanup_job_id"] != message.job_id
                or row["status"] != "duplicate"
            ):
                return Outcome("retry", self.backoff_cap_seconds)
            if row["cleanup_status"] == "completed":
                return Outcome("completed")
            if row["cleanup_status"] == "dead_letter":
                return Outcome("dead_letter", self.backoff_cap_seconds)
            if (
                row["cleanup_lease_expires_at"] is not None
                and row["cleanup_lease_expires_at"] > row["db_now"]
            ):
                return Outcome("retry", self.lease_seconds)
            if row["cleanup_next_attempt_at"] > row["db_now"]:
                return Outcome(
                    "retry",
                    max(
                        1,
                        math.ceil((row["cleanup_next_attempt_at"] - row["db_now"]).total_seconds()),
                    ),
                )
            if row["cleanup_attempt_count"] >= self.max_attempts:
                session.execute(
                    text("""UPDATE marathon.photo_validation_jobs
                        SET cleanup_status='dead_letter',
                    cleanup_error_code='retries_exhausted',cleanup_lease_owner=NULL,
                    cleanup_lease_expires_at=NULL
                    WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                    _params(canonical),
                )
                return Outcome("dead_letter", self.backoff_cap_seconds)
            token = str(uuid4())
            session.execute(
                text("""UPDATE marathon.photo_validation_jobs SET cleanup_status='running',
                cleanup_attempt_count=cleanup_attempt_count+1,cleanup_lease_owner=:token,
                cleanup_lease_expires_at=clock_timestamp()+make_interval(secs=>:lease)
                WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                {**_params(canonical), "token": token, "lease": self.lease_seconds},
            )
        failure = "cleanup_failed"
        try:
            with (
                self.database.tenant(message.organization_id) as session,
                root_mutation_transaction(session),
            ):
                mutation_timeouts(session)
                session.execute(
                    text("SELECT set_config('idle_in_transaction_session_timeout','60000ms',true)")
                )
                row = self._row(session, canonical, lock=True)
                if (
                    row is None
                    or row["cleanup_lease_owner"] != token
                    or row["cleanup_lease_expires_at"] <= row["db_now"]
                ):
                    return Outcome("retry", self.backoff_seconds)
                session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                    {"key": "photo-original:" + row["object_key"]},
                )
                protected = session.scalar(
                    text("SELECT marathon.upload_original_referenced(:event,:upload)"),
                    {"event": message.event_id, "upload": row["upload_session_id"]},
                )
                if protected:
                    failure = "accepted_original_protected"
                    raise RuntimeError("cleanup_protected")
                try:
                    self.stores(message.organization_id, message.event_id).delete(
                        row["object_key"], etag=row["observed_etag"]
                    )
                except OriginalChanged:
                    failure = "object_changed"
                    raise
                completed = session.scalar(
                    text("""UPDATE marathon.photo_validation_jobs SET cleanup_status='completed',
                    cleanup_error_code=NULL,cleanup_lease_owner=NULL,cleanup_lease_expires_at=NULL,
                    updated_at=clock_timestamp() WHERE organization_id=:org AND event_id=:event
                    AND id=:id
                    AND cleanup_lease_owner=:token AND
                    cleanup_lease_expires_at>clock_timestamp() RETURNING id"""),
                    {**_params(canonical), "token": token},
                )
                if completed is None:
                    raise RuntimeError("lease_lost")
            return Outcome("completed")
        except Exception as exc:
            note_failure("cleanup", exc)
            with self.database.tenant(message.organization_id) as session:
                mutation_timeouts(session)
                row = self._row(session, canonical, lock=True)
                if (
                    row is None
                    or row["cleanup_lease_owner"] != token
                    or row["cleanup_lease_expires_at"] <= row["db_now"]
                ):
                    return Outcome("retry", self.backoff_seconds)
                terminal = (
                    failure != "cleanup_failed" or row["cleanup_attempt_count"] >= self.max_attempts
                )
                delay = self.backoff(row["cleanup_attempt_count"])
                session.execute(
                    text("""UPDATE marathon.photo_validation_jobs SET cleanup_status=:status,
                    cleanup_error_code=:code,cleanup_lease_owner=NULL,cleanup_lease_expires_at=NULL,
                    cleanup_next_attempt_at=clock_timestamp()+make_interval(secs=>:delay),
                    updated_at=clock_timestamp()
                    WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                    {
                        **_params(canonical),
                        "status": "dead_letter" if terminal else "pending",
                        "code": failure,
                        "delay": delay,
                    },
                )
            return (
                Outcome("dead_letter", self.backoff_cap_seconds)
                if terminal
                else Outcome("retry", delay)
            )

    def _publication(self, message: ProcessingMessage) -> RowMapping | None:
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            return (
                session.execute(
                    text("""SELECT purpose,validation_job_id,rematch_page_id,status,attempt_count
                FROM marathon.job_publications
                WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                    _params(message),
                )
                .mappings()
                .one_or_none()
            )

    def process(self, message: ProcessingMessage) -> Outcome:
        try:
            publication = self._publication(message)
            if publication is None or publication["purpose"] == "processing":
                return super().process(message)
            if publication["purpose"] == "bib_rematch":
                return schedule_page(self.database, self.publisher.queue, message)
            if publication["purpose"] == "validation":
                return self.validate(message)
            return self.cleanup(message, publication["validation_job_id"])
        except Exception as exc:
            note_failure("publication", exc)
            return Outcome("retry", self.backoff_cap_seconds)

    def reconcile_dead_letter(
        self, message: ProcessingMessage, *, replayable: bool = True
    ) -> Outcome:
        try:
            publication = self._publication(message)
            # A budgeted job is left for recovery only while its publication can still be
            # replayed (publication.py dead-letters it after 5 sends); otherwise exhaust it
            # visibly instead of stranding it queued.
            replayable = replayable and (
                publication is None
                or (publication["status"] != "dead_letter" and publication["attempt_count"] < 5)
            )
            if publication is None or publication["purpose"] == "processing":
                return super().reconcile_dead_letter(message, replayable=replayable)
            if publication["purpose"] == "bib_rematch":
                with self.database.tenant(message.organization_id) as session:
                    session.execute(
                        text("""UPDATE marathon.bib_rematch_pages
                        SET status='dead_letter',finished_at=clock_timestamp()
                        WHERE organization_id=:org AND event_id=:event AND id=:id
                        AND status='queued'"""),
                        _params(message),
                    )
                return Outcome("completed")
            canonical = message.model_copy(update={"job_id": publication["validation_job_id"]})
            with self.database.tenant(message.organization_id) as session:
                mutation_timeouts(session)
                row = self._row(session, canonical, lock=True)
                if row is None:
                    return Outcome("completed")
                if publication["purpose"] == "validation":
                    if row["status"] not in {"queued", "running"}:
                        return Outcome("completed")
                    if (
                        row["lease_expires_at"] is not None
                        and row["lease_expires_at"] > row["db_now"]
                    ):
                        return Outcome("retry", self.lease_seconds)
                    # Receives are not attempts; publication replay recovers budgeted work.
                    if replayable and row["attempt_count"] < min(
                        row["max_attempts"], self.max_attempts
                    ):
                        return Outcome("completed")
                    self._reject(session, canonical, "transport_exhausted", dead=True)
                else:
                    if row["cleanup_status"] not in {"pending", "running"}:
                        return Outcome("completed")
                    if (
                        row["cleanup_lease_expires_at"] is not None
                        and row["cleanup_lease_expires_at"] > row["db_now"]
                    ):
                        return Outcome("retry", self.lease_seconds)
                    if replayable and row["cleanup_attempt_count"] < self.max_attempts:
                        return Outcome("completed")
                    session.execute(
                        text("""UPDATE marathon.photo_validation_jobs
                        SET cleanup_status='dead_letter',
                        cleanup_error_code='transport_exhausted',cleanup_lease_owner=NULL,
                        cleanup_lease_expires_at=NULL
                        WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                        _params(canonical),
                    )
            return Outcome("completed")
        except Exception as exc:
            note_failure("dead_letter", exc)
            return Outcome("retry", self.backoff_cap_seconds)
