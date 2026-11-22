"""Durable identifier-only publication with fenced send attempts outside transactions."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.database import mutation_timeouts
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.dispatch import publish_jobs
from marathon_api.worker.queue import Queue


class TenantDatabase(Protocol):
    def tenant(self, organization_id: UUID) -> AbstractContextManager[Session]: ...


@dataclass(frozen=True)
class PublicationResult:
    scanned: int
    published: int
    pending: int
    cursor: UUID | None


def add_publication(
    session: Session, message: ProcessingMessage, purpose: str, validation_job: UUID | None = None
) -> None:
    session.execute(
        text("""INSERT INTO marathon.job_publications
            (id,organization_id,event_id,purpose,validation_job_id,processing_job_id,
            cleanup_identity)
        VALUES (:id,:org,:event,:purpose,:validation,:processing,:cleanup)
        ON CONFLICT (id) DO NOTHING"""),
        dict(
            id=message.job_id,
            org=message.organization_id,
            event=message.event_id,
            purpose=purpose,
            validation=validation_job,
            processing=message.job_id if purpose == "processing" else None,
            cleanup=message.job_id if purpose == "cleanup" else None,
        ),
    )


def validation_job(
    session: Session,
    *,
    organization: UUID,
    event: UUID,
    upload: UUID,
    filename: str | None,
    etag: str | None,
) -> ProcessingMessage:
    params = dict(org=organization, event=event, upload=upload, filename=filename, etag=etag)
    job = session.scalar(
        text("""INSERT INTO marathon.photo_validation_jobs
        (organization_id,event_id,upload_session_id,source_filename,expected_etag)
        VALUES (:org,:event,:upload,:filename,:etag)
        ON CONFLICT (organization_id,event_id,upload_session_id) DO NOTHING RETURNING id"""),
        params,
    )
    if job is None:
        job = session.scalar(
            text("""SELECT id FROM marathon.photo_validation_jobs
            WHERE organization_id=:org AND event_id=:event AND upload_session_id=:upload"""),
            params,
        )
    if job is None:
        raise RuntimeError("validation_unavailable")
    message = ProcessingMessage(organization_id=organization, event_id=event, job_id=job)
    add_publication(session, message, "validation", job)
    return message


class Publisher:
    def __init__(self, database: TenantDatabase, queue: Queue):
        self.database = database
        self.queue = queue

    def publish(self, message: ProcessingMessage) -> bool:
        params = dict(org=message.organization_id, event=message.event_id, id=message.job_id)
        token = str(uuid4())
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            row = (
                session.execute(
                    text("""SELECT *,clock_timestamp() AS db_now
                FROM marathon.job_publications WHERE organization_id=:org
                AND event_id=:event AND id=:id FOR UPDATE"""),
                    params,
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return False
            if row["status"] == "published":
                return True
            if row["status"] == "dead_letter":
                return False
            if row["next_attempt_at"] > row["db_now"] or (
                row["status"] == "publishing" and row["lease_expires_at"] > row["db_now"]
            ):
                return False
            if row["attempt_count"] >= 5:
                session.execute(
                    text("""UPDATE marathon.job_publications SET status='dead_letter',
                    lease_owner=NULL,lease_expires_at=NULL,last_error_code='retries_exhausted'
                    WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                    params,
                )
                return False
            attempt = row["attempt_count"] + 1
            session.execute(
                text("""UPDATE marathon.job_publications SET status='publishing',
                attempt_count=attempt_count+1,lease_owner=:token,
                lease_expires_at=clock_timestamp()+interval '60 seconds'
                WHERE organization_id=:org AND event_id=:event AND id=:id"""),
                {**params, "token": token},
            )
        # No database locks or transaction survive across SQS.
        successful, _ = publish_jobs(self.queue, (message,))
        sent = successful == 1
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            updated = session.scalar(
                text("""UPDATE marathon.job_publications SET
                status=:status,lease_owner=NULL,lease_expires_at=NULL,
                published_at=CASE WHEN :sent THEN clock_timestamp() ELSE published_at END,
                last_error_code=:code,next_attempt_at=clock_timestamp()+make_interval(secs=>:delay)
                WHERE organization_id=:org AND event_id=:event AND id=:id
                AND lease_owner=:token AND lease_expires_at>clock_timestamp() RETURNING id"""),
                {
                    **params,
                    "token": token,
                    "sent": sent,
                    "status": "published"
                    if sent
                    else ("dead_letter" if attempt >= 5 else "pending"),
                    "code": None if sent else "queue_unavailable",
                    "delay": min(300, 5 * (2 ** (attempt - 1))),
                },
            )
        return sent and updated is not None

    def related(self, message: ProcessingMessage) -> bool:
        """Publish downstream intent before acknowledging a terminal validation delivery."""
        with self.database.tenant(message.organization_id) as session:
            mutation_timeouts(session)
            ids = list(
                session.scalars(
                    text("""SELECT p.id FROM marathon.job_publications p
                LEFT JOIN marathon.photo_processing_jobs k ON
                    (k.organization_id,k.event_id,k.id)=(p.organization_id,p.event_id,
                    p.processing_job_id)
                JOIN marathon.photo_validation_jobs v ON v.organization_id=p.organization_id
                    AND v.event_id=p.event_id AND v.id=:validation
                WHERE p.organization_id=:org AND p.event_id=:event
                    AND p.purpose<>'validation'
                    AND (p.validation_job_id=v.id OR (v.status='accepted' AND
                    k.photo_id=v.photo_id))
                ORDER BY p.id LIMIT 3"""),
                    dict(
                        org=message.organization_id,
                        event=message.event_id,
                        validation=message.job_id,
                    ),
                )
            )
        results = []
        for identifier in ids:
            try:
                results.append(self.publish(message.model_copy(update={"job_id": identifier})))
            except Exception:
                results.append(False)
        return all(results)

    def recover(
        self, *, organization: UUID, event: UUID, limit: int = 100, after: UUID | None = None
    ) -> PublicationResult:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("invalid_recovery_limit")
        with self.database.tenant(organization) as session:
            mutation_timeouts(session)
            ids = list(
                session.scalars(
                    text("""SELECT p.id FROM marathon.job_publications p
                LEFT JOIN marathon.photo_validation_jobs v ON
                  (v.organization_id,v.event_id,v.id)=(p.organization_id,p.event_id,
                  p.validation_job_id)
                LEFT JOIN marathon.photo_processing_jobs k ON
                  (k.organization_id,k.event_id,k.id)=(p.organization_id,p.event_id,
                  p.processing_job_id)
                LEFT JOIN marathon.bib_rematch_pages b ON
                  (b.organization_id,b.event_id,b.id)=(p.organization_id,p.event_id,p.rematch_page_id)
                WHERE p.organization_id=:org AND p.event_id=:event
                  AND (CAST(:after AS uuid) IS NULL OR p.id>CAST(:after AS uuid))
                  AND (p.status='pending' AND p.next_attempt_at<=clock_timestamp()
                    OR p.status='publishing' AND p.lease_expires_at<=clock_timestamp()
                    OR p.status='published' AND p.published_at<clock_timestamp()-interval
                    '15 minutes'
                      AND (p.purpose='validation' AND v.status IN ('queued','running')
                        OR p.purpose='cleanup' AND v.cleanup_status IN ('pending','running')
                        OR p.purpose='processing' AND k.status IN ('queued','running')
                        OR p.purpose='bib_rematch' AND b.status='queued'))
                ORDER BY p.id LIMIT :limit"""),
                    dict(org=organization, event=event, after=after, limit=limit),
                )
            )
            # Old successful sends can be replayed after a transport loss. Never reset
            # attempt budgets; active leases are still fenced in the processing runtime.
            for identifier in ids:
                session.execute(
                    text("""UPDATE marathon.job_publications SET status='pending'
                    WHERE organization_id=:org AND event_id=:event AND id=:id AND
                    status='published'"""),
                    dict(org=organization, event=event, id=identifier),
                )
        sent = 0
        for identifier in ids:
            try:
                sent += self.publish(
                    ProcessingMessage(
                        organization_id=organization, event_id=event, job_id=identifier
                    )
                )
            except Exception:
                pass
        return PublicationResult(len(ids), sent, len(ids) - sent, ids[-1] if ids else None)
