"""Short tenant transactions, durable claims, and fenced atomic result application."""

import math
from collections.abc import Mapping
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from marathon_api.database import (
    WorkerDatabase,
    mutation_timeouts,
    root_mutation_transaction,
)
from marathon_api.worker.contracts import (
    ErrorCode,
    Job,
    Outcome,
    ProcessingFailure,
    ProcessingMessage,
)
from marathon_api.worker.face_indexing import face_index_eligible
from marathon_api.worker.failures import note_failure


class ApplyResult(Protocol):
    def __call__(self, session: Session) -> None: ...


class Processor(Protocol):
    def prepare(self, job: Job) -> ApplyResult:
        """Compute outside a DB transaction. External effects use job.idempotency_key."""
        ...


# Always qualify every identifier. A message selects a scope, never an object key,
# photo identity, processing version, attempt budget, or lease token.
_SCOPE = """
    j.organization_id=:org AND j.event_id=:event AND j.id=:job
"""
_SELECT = (
    """
    SELECT j.*, clock_timestamp() AS db_now
    FROM marathon.photo_processing_jobs j
    JOIN marathon.photos p ON (p.organization_id,p.event_id,p.id)=
        (j.organization_id,j.event_id,j.photo_id)
    JOIN marathon.events e ON (e.organization_id,e.id)=(j.organization_id,j.event_id)
    WHERE """
    + _SCOPE
)


def _params(message: ProcessingMessage) -> dict[str, object]:
    return {"org": message.organization_id, "event": message.event_id, "job": message.job_id}


def enqueue_job(
    session: Session,
    *,
    organization_id: UUID,
    event_id: UUID,
    photo_id: UUID,
    job_kind: Literal["preview", "bib_ocr", "face_index"],
    processing_version: int = 1,
    max_attempts: int = 5,
) -> ProcessingMessage:
    """Insert once under caller's tenant transaction; publish only AFTER commit.

    A repeat returns the existing canonical job and never resets its attempts/state.
    This is not an outbox: the upload integration must recover commit/send gaps.
    """
    if job_kind not in {"preview", "bib_ocr", "face_index"} or not (1 <= max_attempts <= 5):
        raise ValueError("invalid_job_configuration")
    if processing_version < 1:
        raise ValueError("invalid_job_configuration")
    if job_kind == "face_index" and not face_index_eligible(
        session, organization_id, event_id, photo_id
    ):
        raise ValueError("face_index_unavailable")
    params = {
        "org": organization_id,
        "event": event_id,
        "photo": photo_id,
        "kind": job_kind,
        "version": processing_version,
        "maximum": max_attempts,
    }
    job_id = session.scalar(
        text("""
        INSERT INTO marathon.photo_processing_jobs
            (organization_id,event_id,photo_id,job_kind,processing_version,max_attempts)
        VALUES (:org,:event,:photo,:kind,:version,:maximum)
        ON CONFLICT (organization_id,event_id,photo_id,job_kind,processing_version)
            DO NOTHING RETURNING id
    """),
        params,
    )
    if job_id is None:
        job_id = session.scalar(
            text("""
            SELECT id FROM marathon.photo_processing_jobs WHERE organization_id=:org
            AND event_id=:event AND photo_id=:photo AND job_kind=:kind
            AND processing_version=:version
        """),
            params,
        )
    if job_id is None:
        raise RuntimeError("job_unavailable")
    return ProcessingMessage(organization_id=organization_id, event_id=event_id, job_id=job_id)


class Worker:
    def __init__(
        self,
        database: WorkerDatabase,
        processors: Mapping[str, Processor],
        *,
        lease_seconds: int = 150,
        max_attempts: int = 5,
        backoff_seconds: int = 5,
        backoff_cap_seconds: int = 300,
    ):
        if not (1 <= lease_seconds <= 600 and 1 <= max_attempts <= 5):
            raise ValueError("invalid_worker_configuration")
        if not (1 <= backoff_seconds <= backoff_cap_seconds <= 43200):
            raise ValueError("invalid_worker_configuration")
        self.database = database
        self.processors = dict(processors)
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.backoff_cap_seconds = backoff_cap_seconds

    def backoff(self, attempt: int) -> int:
        return min(
            self.backoff_cap_seconds, self.backoff_seconds * (1 << max(0, min(attempt - 1, 16)))
        )

    @staticmethod
    def _wait(row: RowMapping) -> Outcome | None:
        if row["status"] == "running" and row["lease_expires_at"] > row["db_now"]:
            return Outcome(
                "retry",
                max(1, math.ceil((row["lease_expires_at"] - row["db_now"]).total_seconds())),
            )
        if row["next_attempt_at"] > row["db_now"]:
            return Outcome(
                "retry", max(1, math.ceil((row["next_attempt_at"] - row["db_now"]).total_seconds()))
            )
        return None

    @staticmethod
    def _dead_letter(session: Session, params: dict[str, object], code: ErrorCode) -> None:
        session.execute(
            text(
                """
            UPDATE marathon.photo_processing_jobs j SET status='dead_letter',
                lease_owner=NULL,lease_expires_at=NULL,
                started_at=COALESCE(started_at,clock_timestamp()),
                finished_at=clock_timestamp(),last_error_code=:code,
                last_error_at=clock_timestamp(),updated_at=clock_timestamp()
            WHERE """
                + _SCOPE
            ),
            {**params, "code": code.value},
        )

    def _synthetic_face_claim(self, session: Session, row: RowMapping) -> bool:
        """Normal runtimes always deny, even with a face processor registered.

        Only the separately constructed disposable-database synthetic test worker
        overrides this hook. No queue field, setting or processor opts into it.
        """
        return False

    def claim(self, message: ProcessingMessage) -> Job | Outcome:
        params = _params(message)
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            row = (
                session.execute(text(_SELECT + " FOR UPDATE OF j"), params).mappings().one_or_none()
            )
            if row is None:
                return Outcome("retry", self.backoff_cap_seconds)
            if row["status"] == "completed":
                return Outcome("completed")
            if row["status"] == "dead_letter":
                return Outcome("dead_letter", self.backoff_cap_seconds)
            wait = self._wait(row)
            if wait:
                return wait
            if row["job_kind"] == "face_index" and not self._synthetic_face_claim(session, row):
                self._dead_letter(session, params, ErrorCode.BIOMETRICS_DISABLED)
                return Outcome("dead_letter", self.backoff_cap_seconds)
            if row["attempt_count"] >= min(row["max_attempts"], self.max_attempts):
                self._dead_letter(session, params, ErrorCode.RETRIES_EXHAUSTED)
                return Outcome("dead_letter", self.backoff_cap_seconds)
            token = str(uuid4())
            session.execute(
                text(
                    """
                UPDATE marathon.photo_processing_jobs j SET status='running',
                    attempt_count=attempt_count+1,lease_owner=:token,
                    lease_expires_at=clock_timestamp()+make_interval(secs=>:lease),
                    started_at=clock_timestamp(),finished_at=NULL,updated_at=clock_timestamp()
                WHERE """
                    + _SCOPE
                ),
                {**params, "token": token, "lease": self.lease_seconds},
            )
            return Job(
                message,
                row["photo_id"],
                row["job_kind"],
                row["processing_version"],
                row["attempt_count"] + 1,
                token,
            )

    def _fenced(self, session: Session, job: Job) -> RowMapping | None:
        row = (
            session.execute(text(_SELECT + " FOR UPDATE OF j"), _params(job.message))
            .mappings()
            .one_or_none()
        )
        if row is None or row["status"] != "running" or row["lease_owner"] != job.lease_owner:
            return None
        if row["lease_expires_at"] <= row["db_now"]:
            return None
        return row

    def complete(self, job: Job, apply: ApplyResult) -> Outcome:
        with self.database.tenant(job.message.organization_id) as session:
            try:
                mutation_timeouts(session)
                with root_mutation_transaction(session):
                    row = self._fenced(session, job)
                    if row is None:
                        return Outcome("retry", self.backoff_seconds)
                    apply(session)
                    # Check time again after applying: an expired lease rolls ALL output back.
                    completed_id = session.scalar(
                        text(
                            """
                        UPDATE marathon.photo_processing_jobs j SET status='completed',
                            lease_owner=NULL,lease_expires_at=NULL,finished_at=clock_timestamp(),
                            last_error_code=NULL,last_error_at=NULL,updated_at=clock_timestamp()
                        WHERE """
                            + _SCOPE
                            + """ AND lease_owner=:token
                            AND lease_expires_at>clock_timestamp() RETURNING id
                    """
                        ),
                        {**_params(job.message), "token": job.lease_owner},
                    )
                    if completed_id is None:
                        raise RuntimeError("lease_lost")
            except BaseException:
                # A rejected manual commit can leave SQLAlchemy's transaction state
                # ahead of the driver. Discard rather than return a dirty connection.
                session.invalidate()
                raise
        return Outcome("completed")

    def fail(self, job: Job, code: ErrorCode) -> Outcome:
        params = _params(job.message)
        with self.database.tenant(job.message.organization_id) as session:
            mutation_timeouts(session)
            row = self._fenced(session, job)
            if row is None:
                return Outcome("retry", self.backoff_seconds)
            if row["attempt_count"] >= min(row["max_attempts"], self.max_attempts):
                self._dead_letter(session, params, code)
                return Outcome("dead_letter", self.backoff_cap_seconds)
            delay = self.backoff(row["attempt_count"])
            session.execute(
                text(
                    """
                UPDATE marathon.photo_processing_jobs j SET status='queued',
                    lease_owner=NULL,lease_expires_at=NULL,finished_at=NULL,
                    next_attempt_at=clock_timestamp()+make_interval(secs=>:delay),
                    last_error_code=:code,last_error_at=clock_timestamp(),updated_at=clock_timestamp()
                WHERE """
                    + _SCOPE
                ),
                {**params, "delay": delay, "code": code.value},
            )
        return Outcome("retry", delay)

    def process(self, message: ProcessingMessage) -> Outcome:
        try:
            claimed = self.claim(message)
        except Exception as exc:
            note_failure("job_claim", exc)
            return Outcome("retry", self.backoff_cap_seconds)
        if isinstance(claimed, Outcome):
            return claimed
        # Only fixed codes cross persistence/handler boundaries; an unexpected exception is
        # logged by class name and fixed label only (worker/failures.py), never its message.
        code = ErrorCode.PROCESSING_FAILED
        try:
            processor = self.processors.get(claimed.job_kind)
            if processor is None:
                code = ErrorCode.PROCESSOR_UNAVAILABLE
            else:
                return self.complete(claimed, processor.prepare(claimed))
        except ProcessingFailure as exc:
            code = exc.code
        except Exception as exc:
            note_failure("job_process", exc)
        try:
            return self.fail(claimed, code)
        except Exception as exc:
            note_failure("job_fail", exc)
            return Outcome("retry", self.backoff_cap_seconds)

    def reconcile_dead_letter(
        self, message: ProcessingMessage, *, replayable: bool = True
    ) -> Outcome:
        """Separate DLQ entrypoint: no processing and no overwriting a live lease.

        ``replayable`` is False when the job's durable publication can no longer be
        replayed (dead-lettered or out of attempts); the job is then exhausted.
        """
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            row = (
                session.execute(text(_SELECT + " FOR UPDATE OF j"), _params(message))
                .mappings()
                .one_or_none()
            )
            if row is None or row["status"] in {"completed", "dead_letter"}:
                return Outcome("completed")
            if row["status"] == "running" and row["lease_expires_at"] > row["db_now"]:
                return Outcome("retry", self.lease_seconds)
            # SQS receives are not attempts (lease waits, guard rejections, outages and
            # duplicate publishes also consume them). Leave a job with attempt budget for
            # the scoped recovery sweep instead of exhausting it here.
            if replayable and row["attempt_count"] < min(row["max_attempts"], self.max_attempts):
                return Outcome("completed")
            self._dead_letter(session, _params(message), ErrorCode.TRANSPORT_EXHAUSTED)
        return Outcome("completed")
