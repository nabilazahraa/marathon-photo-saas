"""Read-only, constant-query pipeline summaries; no reconciliation or provider I/O."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import text

from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.onboarding import _lock_identity
from marathon_api.schemas import PipelineBatchCounts, PipelineProgress

router = APIRouter(prefix="/events/{event_id}", tags=["Pipeline progress"])

# All counts AND live organization/membership/assignment/batch authority share
# one READ COMMITTED statement snapshot. Aggregate independent relations before
# combining their one-row results. No pipeline locks, ORM collections or historical job
# multiplication. Every version participates, as in P3-010 reconciliation.
PROGRESS_SQL = """
WITH authority AS (
  SELECT m.id AS membership_id,m.role FROM marathon.events e
  JOIN marathon.organizations o ON o.id=e.organization_id AND o.status='active'
  JOIN marathon.organization_memberships m ON m.organization_id=o.id
  WHERE e.organization_id=:org AND e.id=:event AND m.user_id=:actor AND m.status='active'
    AND (m.role IN ('owner','admin') OR (
      CAST(:batch AS uuid) IS NOT NULL AND m.role='photographer' AND EXISTS (
        SELECT 1 FROM marathon.event_staff_assignments a
        WHERE a.organization_id=:org AND a.event_id=:event AND a.membership_id=m.id
          AND a.status='active' AND a.event_role='photographer')))
), batches AS (
  SELECT b.id,b.status FROM marathon.photo_upload_batches b JOIN authority a
    ON a.role IN ('owner','admin') OR b.uploader_membership_id=a.membership_id
  WHERE b.organization_id=:org AND b.event_id=:event
    AND (CAST(:batch AS uuid) IS NULL OR b.id=CAST(:batch AS uuid))
), receipts AS (
  SELECT s.status,j.status AS validation FROM marathon.photo_upload_sessions s
  JOIN batches b ON b.id=s.upload_batch_id
  LEFT JOIN marathon.photo_validation_jobs j
    ON (j.organization_id,j.event_id,j.upload_session_id)=(s.organization_id,s.event_id,s.id)
  WHERE s.organization_id=:org AND s.event_id=:event
), photo_work AS (
  SELECT p.id,p.publication_status,
    coalesce(bool_or(j.status IN ('queued','running')),false) AS processing,
    coalesce(bool_or(j.status IN ('failed','dead_letter')),false) AS failed
  FROM marathon.photos p JOIN batches b ON b.id=p.upload_batch_id
  LEFT JOIN marathon.photo_processing_jobs j
    ON (j.organization_id,j.event_id,j.photo_id)=(p.organization_id,p.event_id,p.id)
  WHERE p.organization_id=:org AND p.event_id=:event
  GROUP BY p.id,p.publication_status
), receipt_counts AS (
  SELECT count(*) AS upload_attempt_count,
    count(*) FILTER (WHERE status='completed') AS uploaded_count,
    count(*) FILTER (WHERE status IN ('initiated','uploading')) AS uploading_count,
    count(*) FILTER (WHERE status='completed' AND
      (validation IS NULL OR validation IN ('queued','running'))) AS validation_pending_count,
    count(*) FILTER (WHERE validation='rejected') AS rejected_count,
    count(*) FILTER (WHERE validation='duplicate') AS duplicate_count,
    count(*) FILTER (WHERE validation='dead_letter') AS validation_failed_count,
    count(*) FILTER (WHERE status IN ('expired','aborted')) AS abandoned_count FROM receipts
), photo_counts AS (
  SELECT count(*) AS accepted_photo_count,
    count(*) FILTER (WHERE processing) AS processing_count,
    count(*) FILTER (WHERE failed) AS processing_failed_count,
    count(*) FILTER (WHERE publication_status='published') AS published_count FROM photo_work
), batch_counts AS (
  SELECT count(*) FILTER (WHERE status='uploading') AS uploading,
    count(*) FILTER (WHERE status='processing') AS processing,
    count(*) FILTER (WHERE status='completed') AS completed,
    count(*) FILTER (WHERE status='failed') AS failed,
    (SELECT status FROM batches WHERE id=CAST(:batch AS uuid)) AS batch_status FROM batches
)
SELECT r.*,p.*,b.uploading,b.processing,b.completed,b.failed,b.batch_status,
  r.validation_failed_count+r.abandoned_count+p.processing_failed_count AS failed_count
FROM authority CROSS JOIN receipt_counts r CROSS JOIN photo_counts p CROSS JOIN batch_counts b
WHERE CAST(:batch AS uuid) IS NULL OR EXISTS (SELECT 1 FROM batches)
"""


def _progress(
    event_id: UUID, batch_id: UUID | None, actor: StaffDep, context: ContextDep
) -> PipelineProgress:
    org, _ = event_scope(context, actor, event_id, "review" if batch_id is None else "metadata")
    # Reuse the existing verified identity ticket/user SHARE lock so disabling
    # the user cannot race a summary. No organization/batch/photo/job locks.
    # This is a fixed SELECT, not a guarded mutation. The mutation statement
    # envelope intentionally refuses CTEs and remains unchanged.
    with mapped_db_errors(), context.db.tenant(org) as session:
        mutation_timeouts(session)
        _lock_identity(context.db, session, actor, org)
        row = (
            session.execute(
                text(PROGRESS_SQL),
                dict(org=org, event=event_id, batch=batch_id, actor=actor.user_id),
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise denied(404)
        return PipelineProgress(
            event_id=event_id,
            batch_id=batch_id,
            batches=PipelineBatchCounts.model_validate(row),
            **{key: value for key, value in row.items() if key in PipelineProgress.model_fields},
        )


@router.get("/pipeline-progress", response_model=PipelineProgress)
def event_progress(event_id: UUID, actor: StaffDep, context: ContextDep) -> PipelineProgress:
    return _progress(event_id, None, actor, context)


@router.get("/upload-batches/{batch_id}/progress", response_model=PipelineProgress)
def batch_progress(
    event_id: UUID, batch_id: UUID, actor: StaffDep, context: ContextDep
) -> PipelineProgress:
    return _progress(event_id, batch_id, actor, context)
