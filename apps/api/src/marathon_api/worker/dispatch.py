"""Bounded event-scoped publication/recovery of durable downstream processing jobs.

SQS is at-least-once. Durable canonical jobs are the recovery source; queue sends
happen after tenant transactions close. A separately authorized scheduler/producer
must call recovery; importing this module starts no polling or external activity.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from marathon_api.database import WorkerDatabase, mutation_timeouts
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.queue import Queue


@dataclass(frozen=True)
class DispatchResult:
    scanned: int
    sent: int
    failed: int
    cursor: UUID | None


def publish_jobs(queue: Queue, messages: tuple[ProcessingMessage, ...]) -> tuple[int, int]:
    """Each failed send is isolated; callers retain durable jobs and retry recovery."""
    sent = failed = 0
    for message in messages:
        try:
            queue.send(message)
            sent += 1
        except Exception:
            failed += 1
    return sent, failed


def recover_event_jobs(
    database: WorkerDatabase,
    queue: Queue,
    *,
    organization_id: UUID,
    event_id: UUID,
    limit: int = 100,
    after: UUID | None = None,
    legacy_only: bool = False,
) -> DispatchResult:
    """Page eligible jobs, including expired leases, in one explicit org/event scope.

    Continue through cursor to reach later jobs even when earlier sends fail. Start
    a new sweep at None to revisit failures. Repeated sends do not reset any job.
    max_attempts is enforced by Worker.claim(), including interrupted last attempts.
    """
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("invalid_dispatch_limit")
    legacy_filter = (
        """
        AND NOT EXISTS (SELECT 1 FROM marathon.job_publications publication
          WHERE publication.organization_id=j.organization_id
            AND publication.event_id=j.event_id AND publication.processing_job_id=j.id)
    """
        if legacy_only
        else ""
    )
    with database.tenant(organization_id) as session:
        mutation_timeouts(session)
        rows: Sequence[UUID] = (
            session.execute(
                text(
                    """SELECT j.id FROM marathon.photo_processing_jobs j
            JOIN marathon.photos p ON (p.organization_id,p.event_id,p.id)=
                (j.organization_id,j.event_id,j.photo_id)
            JOIN marathon.events e ON (e.organization_id,e.id)=(j.organization_id,j.event_id)
            WHERE j.organization_id=:org AND j.event_id=:event
                AND (CAST(:after AS uuid) IS NULL OR j.id>CAST(:after AS uuid))
                AND j.next_attempt_at<=clock_timestamp()
                AND (j.status='queued' OR
                    (j.status='running' AND j.lease_expires_at<=clock_timestamp()))
            """
                    + legacy_filter
                    + " ORDER BY j.id LIMIT :limit"
                ),
                {"org": organization_id, "event": event_id, "after": after, "limit": limit},
            )
            .scalars()
            .all()
        )
        messages = tuple(
            ProcessingMessage(organization_id=organization_id, event_id=event_id, job_id=job_id)
            for job_id in rows
        )
    sent, failed = publish_jobs(queue, messages)
    return DispatchResult(len(rows), sent, failed, rows[-1] if rows else None)
