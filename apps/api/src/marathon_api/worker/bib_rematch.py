"""Bounded durable roster sweeps. Every page commits before publishing its children."""

from uuid import UUID

from sqlalchemy import text

from marathon_api.context import AppContext
from marathon_api.database import WorkerDatabase, catalog_connection, mutation_timeouts
from marathon_api.worker.contracts import Outcome, ProcessingMessage
from marathon_api.worker.publication import Publisher
from marathon_api.worker.queue import Queue


def publish_roster_change(context: AppContext, organization: UUID, event: UUID) -> None:
    """Post-commit best effort ONE sweep message; failures retain durable intent."""
    try:
        from marathon_api.routers.uploads import _configured_queue

        queue = context.queue
        if queue is None and context.config.worker_queue_url:
            queue = _configured_queue(context.config.worker_queue_url, context.config.aws_region)
        if queue is None:
            return
        with context.db.tenant(organization) as session:
            identifier = session.scalar(
                text("""SELECT id FROM marathon.bib_rematch_pages
                WHERE organization_id=:org AND event_id=:event AND status='queued'"""),
                {"org": organization, "event": event},
            )
        if identifier is not None:
            Publisher(context.db, queue).publish(
                ProcessingMessage(organization_id=organization, event_id=event, job_id=identifier)
            )
    except Exception:
        pass


def schedule_page(database: WorkerDatabase, queue: Queue, message: ProcessingMessage) -> Outcome:
    """No long-running compute/lease: one bounded, atomic, row-locked page transaction.

    A duplicate completed page never advances another page. Cursor, versioned jobs,
    and their publication rows roll back together on interruption. Normal photo jobs
    continue to use the existing runtime leases/fencing. Recovery retries lost sends.
    """
    with database.tenant(message.organization_id) as session:
        mutation_timeouts(session)
        identifiers = list(
            session.scalars(
                text("""SELECT publication_id
            FROM marathon.schedule_bib_rematch_page(:event,:id,100)"""),
                {"event": message.event_id, "id": message.job_id},
            )
        )
    publisher = Publisher(database, queue)
    for identifier in identifiers:
        try:
            if not publisher.publish(message.model_copy(update={"job_id": identifier})):
                break
        except Exception:
            # Stop after one unavailable transport; all remaining sends are durable.
            break
    return Outcome("completed")


def verify_matching(database: WorkerDatabase) -> None:
    """Fail closed when the new RLS/definer boundary or internal-column grants drift."""
    database.verify()
    with catalog_connection(database.worker) as connection:
        safe = connection.scalar(
            text("""SELECT
            to_regprocedure('marathon.schedule_bib_rematch_page(uuid,uuid,integer)') IS NOT NULL
            AND (SELECT count(*)=7 FROM pg_class WHERE oid IN (
                to_regclass('marathon.bib_rematch_state'),to_regclass('marathon.bib_rematch_pages'),
                to_regclass('marathon.bib_rematch_jobs'),to_regclass('marathon.photo_match_evidence'),
                to_regclass('marathon.photo_match_validity_events'),to_regclass('marathon.photo_bib_snapshots'),
                to_regclass('marathon.photo_bib_evaluations'))
                AND relrowsecurity AND relforcerowsecurity)
            AND EXISTS(SELECT 1 FROM pg_roles WHERE rolname='marathon_bib_matching'
                AND NOT (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR
                rolcreaterole OR rolreplication))
            AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE
                roleid=to_regrole('marathon_bib_matching') OR
                member=to_regrole('marathon_bib_matching'))
            AND (SELECT count(*)=10 FROM pg_proc WHERE pronamespace='marathon'::regnamespace
                AND proname IN ('lock_bib_event','request_bib_rematch','bib_edit_lock',
                    'bib_roster_changed','bib_settings_changed','refresh_photo_match_validity',
                    'capture_match_evidence','audit_match_validity',
                    'contribute_photo_match','schedule_bib_rematch_page')
                AND prosecdef AND proowner=to_regrole('marathon_bib_matching')
                AND 'search_path=pg_catalog, marathon, pg_temp'=ANY(proconfig)
                AND NOT EXISTS(SELECT 1 FROM aclexplode(proacl) WHERE grantee=0))
            AND NOT
            has_column_privilege(current_user,'marathon.photo_registration_matches','is_active','UPDATE')
            AND NOT
            has_table_privilege(current_user,'marathon.photo_match_evidence','INSERT,UPDATE,DELETE,TRUNCATE')
            AND NOT
            has_table_privilege(current_user,'marathon.photo_match_validity_events','INSERT,UPDATE,DELETE,TRUNCATE')
            AND NOT
            has_table_privilege(current_user,'marathon.photo_bib_snapshots','UPDATE,DELETE,TRUNCATE')
            AND has_function_privilege(current_user,
                'marathon.schedule_bib_rematch_page(uuid,uuid,integer)','EXECUTE')""")
        )
        if not safe:
            raise RuntimeError("Bib matching security migration is missing or unsafe")
