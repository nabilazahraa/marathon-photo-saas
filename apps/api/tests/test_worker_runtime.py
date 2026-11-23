"""Real least-privilege PostgreSQL runtime tests; included by the normal harness."""

import hashlib
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, ORG_B
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from marathon_api.database import WorkerDatabase
from marathon_api.settings import WorkerSettings
from marathon_api.worker.contracts import Job, Outcome, ProcessingMessage
from marathon_api.worker.lambda_handler import batch_handler
from marathon_api.worker.queue import LocalQueue
from marathon_api.worker.runtime import Worker, enqueue_job


@pytest.fixture(scope="session")
def worker_database(seeded):
    """The shared harness deliberately does not export its worker's random password."""
    admin = os.environ["MARATHON_TEST_DSN"]
    role = "mp_p3005_" + uuid4().hex[:12]
    password = secrets.token_urlsafe(32)
    with psycopg.connect(admin, autocommit=True) as conn:
        assert (
            conn.execute("SELECT current_database()")
            .fetchone()[0]
            .startswith("marathon_photo_test_")
        )
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE marathon_worker_role").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
    parts = conninfo_to_dict(admin)
    dsn = URL.create(
        "postgresql+psycopg",
        username=role,
        password=password,
        host=parts["host"],
        port=int(parts.get("port", 5432)),
        database=parts["dbname"],
    ).render_as_string(hide_password=False)
    db = None
    try:
        db = WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=dsn))
        yield db
    finally:
        if db:
            db.close()
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


@pytest.fixture
def photo(worker_database):
    batch, photo = uuid4(), uuid4()
    admin = os.environ["MARATHON_TEST_DSN"]
    with psycopg.connect(admin) as conn:
        conn.execute(
            """INSERT INTO marathon.photo_upload_batches
            (id,organization_id,event_id,uploader_membership_id)
            VALUES (%s,%s,%s,'12000000-0000-4000-8000-000000000003')""",
            (batch, ORG_A, EVENT_A),
        )
        conn.execute(
            """INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,
            original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
            VALUES (%s,%s,%s,%s,%s,%s,1,'image/jpeg',1,1)""",
            (photo, ORG_A, EVENT_A, batch, str(uuid4()), hashlib.sha256(photo.bytes).digest()),
        )
    yield photo
    with psycopg.connect(admin) as conn:
        for table in ("photo_variants", "photo_processing_jobs"):
            conn.execute(
                sql.SQL("DELETE FROM marathon.{} WHERE photo_id=%s").format(sql.Identifier(table)),
                (photo,),
            )
        conn.execute("DELETE FROM marathon.photos WHERE id=%s", (photo,))
        conn.execute("DELETE FROM marathon.photo_upload_batches WHERE id=%s", (batch,))


def make_job(db, photo, **kwargs):
    with db.tenant(ORG_A) as session:
        return enqueue_job(
            session,
            organization_id=ORG_A,
            event_id=EVENT_A,
            photo_id=photo,
            job_kind="preview",
            **kwargs,
        )


def state(db, msg):
    with db.tenant(msg.organization_id) as session:
        return dict(
            session.execute(
                text("SELECT * FROM marathon.photo_processing_jobs WHERE id=:job"),
                {"job": msg.job_id},
            )
            .mappings()
            .one()
        )


def expire(msg, *, due=False):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "UPDATE marathon.photo_processing_jobs SET "
            + (
                "next_attempt_at=clock_timestamp()-interval '1 second'"
                if due
                else "lease_expires_at=clock_timestamp()-interval '1 second'"
            )
            + " WHERE id=%s",
            (msg.job_id,),
        )


class VariantProcessor:
    def __init__(self, *, fail=False, interrupt=False):
        self.calls = []
        self.fail = fail
        self.interrupt = interrupt

    def prepare(self, job):
        self.calls.append(job.idempotency_key)
        if self.interrupt:
            raise SystemExit("synthetic interruption")
        if self.fail:
            raise RuntimeError("synthetic-private-processor-error")

        def apply(session):
            session.execute(
                text("""INSERT INTO marathon.photo_variants
                (organization_id,event_id,photo_id,variant_kind,private_object_key,
                width_px,height_px,watermark_version)
                VALUES (:org,:event,:photo,'thumbnail',:key,1,1,:version)
                ON CONFLICT (organization_id,event_id,photo_id,variant_kind)
                DO UPDATE SET watermark_version=EXCLUDED.watermark_version
            """),
                {
                    "org": job.message.organization_id,
                    "event": job.message.event_id,
                    "photo": job.photo_id,
                    "key": str(job.photo_id),
                    "version": job.processing_version,
                },
            )

        return apply


def test_repeated_enqueue_and_delivery_are_idempotent(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    assert make_job(db, photo).job_id == msg.job_id
    processor = VariantProcessor()
    worker = Worker(db, {"preview": processor})
    assert worker.process(msg).state == "completed"
    assert worker.process(msg).state == "completed"
    assert processor.calls == [(photo, "preview", 1)]
    assert state(db, msg)["attempt_count"] == 1
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=:p"), {"p": photo}
            )
            == 1
        )
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_processing_jobs WHERE photo_id=:p"),
                {"p": photo},
            )
            == 1
        )
    version2 = make_job(db, photo, processing_version=2)
    assert version2.job_id != msg.job_id
    assert worker.process(version2).state == "completed"
    assert processor.calls[-1] == (photo, "preview", 2)


def test_duplicate_concurrent_delivery_claims_once(worker_database, photo):
    msg = make_job(worker_database, photo)
    worker = Worker(worker_database, {})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker.claim(msg), range(2)))
    assert sum(isinstance(result, Job) for result in results) == 1
    assert state(worker_database, msg)["attempt_count"] == 1


def test_concurrent_enqueue_uses_database_unique_identity(worker_database, photo):
    with ThreadPoolExecutor(max_workers=2) as pool:
        messages = list(pool.map(lambda _: make_job(worker_database, photo), range(2)))
    assert messages[0] == messages[1]


def test_cross_tenant_event_and_missing_context_deny(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    worker = Worker(db, {"preview": VariantProcessor()})
    for invalid in (
        msg.model_copy(update={"organization_id": ORG_B}),
        msg.model_copy(update={"event_id": EVENT_OTHER}),
        msg.model_copy(update={"job_id": uuid4()}),
    ):
        assert worker.process(invalid).state == "retry"
    assert state(db, msg)["attempt_count"] == 0
    with db.worker.connect() as conn, conn.begin():
        assert conn.scalar(text("SELECT count(*) FROM marathon.photo_processing_jobs")) == 0
        with pytest.raises(DBAPIError):
            conn.execute(
                text(
                    "INSERT INTO marathon.photo_processing_jobs "
                    "(organization_id,event_id,photo_id,job_kind) "
                    "VALUES (:org,:event,:photo,'preview')"
                ),
                {"org": ORG_A, "event": EVENT_A, "photo": photo},
            )
    with db.tenant(ORG_B) as session:
        assert session.scalar(text("SELECT count(*) FROM marathon.photo_processing_jobs")) == 0
    with db.tenant(ORG_A) as session:
        assert session.scalar(text("SELECT count(*) FROM marathon.photo_processing_jobs")) >= 1


def test_retries_backoff_and_terminal_dead_letter(worker_database, photo, caplog):
    db = worker_database
    msg = make_job(db, photo, max_attempts=3)
    worker = Worker(db, {"preview": VariantProcessor(fail=True)})
    assert worker.process(msg) == Outcome("retry", 5)
    assert worker.process(msg).state == "retry"  # before next_attempt_at: no claim
    assert state(db, msg)["attempt_count"] == 1
    expire(msg, due=True)
    assert worker.process(msg) == Outcome("retry", 10)
    expire(msg, due=True)
    assert worker.process(msg).state == "dead_letter"
    assert worker.process(msg).state == "dead_letter"
    row = state(db, msg)
    assert row["attempt_count"] == 3 and row["lease_owner"] is None
    assert row["last_error_code"] == "processing_failed"
    assert "synthetic-private" not in caplog.text


def test_interrupted_processing_recovers_expired_lease(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    with pytest.raises(SystemExit):
        Worker(db, {"preview": VariantProcessor(interrupt=True)}).process(msg)
    worker = Worker(db, {"preview": VariantProcessor()})
    assert worker.process(msg).state == "retry"
    assert state(db, msg)["attempt_count"] == 1
    expire(msg)
    assert worker.process(msg).state == "completed"
    assert state(db, msg)["attempt_count"] == 2


def test_stale_owner_cannot_apply_results_or_fail_replacement(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    worker = Worker(db, {})
    first = worker.claim(msg)
    expire(msg)
    second = worker.claim(msg)
    assert isinstance(first, Job) and isinstance(second, Job)
    assert first.lease_owner != second.lease_owner
    applied = []
    assert worker.complete(first, lambda session: applied.append(True)).state == "retry"
    from marathon_api.worker.contracts import ErrorCode

    assert worker.fail(first, ErrorCode.PROCESSING_FAILED).state == "retry"
    assert not applied
    assert state(db, msg)["lease_owner"] == second.lease_owner
    assert worker.complete(second, VariantProcessor().prepare(second)).state == "completed"


def test_expired_final_attempt_is_dead_lettered(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo, max_attempts=1)
    worker = Worker(db, {})
    assert isinstance(worker.claim(msg), Job)
    expire(msg)
    assert worker.process(msg).state == "dead_letter"
    assert state(db, msg)["attempt_count"] == 1


def test_partial_database_outputs_rollback_and_retry(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)

    class Broken(VariantProcessor):
        def prepare(self, job):
            insert = super().prepare(job)

            def apply(session):
                insert(session)
                session.execute(text("SELECT 1/0"))

            return apply

    worker = Worker(db, {"preview": Broken()})
    assert worker.process(msg).state == "retry"
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=:p"), {"p": photo}
            )
            == 0
        )
    assert state(db, msg)["last_error_code"] == "processing_failed"
    expire(msg, due=True)
    assert Worker(db, {"preview": VariantProcessor()}).process(msg).state == "completed"


def test_result_callback_cannot_commit_early(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)

    class EarlyCommit(VariantProcessor):
        def prepare(self, job):
            insert = super().prepare(job)

            def apply(session):
                insert(session)
                session.commit()

            return apply

    assert Worker(db, {"preview": EarlyCommit()}).process(msg).state == "retry"
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=:p"), {"p": photo}
            )
            == 0
        )


def test_poison_does_not_block_good_job_and_native_redrive(worker_database, photo):
    db = worker_database
    poison = make_job(db, photo, max_attempts=1)
    good = make_job(db, photo, processing_version=2)

    class Selective(VariantProcessor):
        def prepare(self, job):
            if job.processing_version == 1:
                raise RuntimeError("synthetic-private-error")
            return super().prepare(job)

    worker = Worker(db, {"preview": Selective()})
    queue = LocalQueue(environment="test", max_receives=2)
    queue.send(poison)
    queue.send(good)
    event = queue.receive()
    response = batch_handler(event, worker, queue, source_arn="local:test")
    assert len(response["batchItemFailures"]) == 1
    queue.settle(event, response)
    assert state(db, good)["status"] == "completed"
    assert state(db, poison)["status"] == "dead_letter"
    queue.advance(720)
    event = queue.receive()
    queue.settle(event, batch_handler(event, worker, queue, source_arn="local:test"))
    queue.advance(720)
    queue.receive()
    assert len(queue.dead_letters) == 1
    assert state(db, poison)["attempt_count"] == 1


def test_dlq_reconciles_outages_and_respects_live_leases(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    worker = Worker(db, {})
    assert isinstance(worker.claim(msg), Job)
    assert worker.reconcile_dead_letter(msg).state == "retry"
    expire(msg)
    # Attempt 1 of 5: receives are not attempts, so the job stays for scoped recovery.
    assert worker.reconcile_dead_letter(msg).state == "completed"
    assert state(db, msg)["status"] == "running"
    assert state(db, msg)["last_error_code"] is None
    queued = make_job(db, photo, processing_version=2)
    assert worker.reconcile_dead_letter(queued).state == "completed"
    assert state(db, queued)["status"] == "queued"
    assert state(db, queued)["attempt_count"] == 0
    # Only a spent attempt budget is exhausted by DLQ delivery.
    spent = make_job(db, photo, processing_version=3, max_attempts=1)
    assert isinstance(worker.claim(spent), Job)
    expire(spent)
    assert worker.reconcile_dead_letter(spent).state == "completed"
    assert state(db, spent)["status"] == "dead_letter"
    assert state(db, spent)["last_error_code"] == "transport_exhausted"
    assert worker.reconcile_dead_letter(spent).state == "completed"


def test_missing_processor_and_biometrics_fail_closed(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo, max_attempts=1)
    assert Worker(db, {}).process(msg).state == "dead_letter"
    assert state(db, msg)["last_error_code"] == "processor_unavailable"
    face_id = uuid4()
    with db.tenant(ORG_A) as session:
        session.execute(
            text("""INSERT INTO marathon.photo_processing_jobs
            (id,organization_id,event_id,photo_id,job_kind)
            VALUES (:job,:org,:event,:photo,'face_index')
        """),
            {"job": face_id, "org": ORG_A, "event": EVENT_A, "photo": photo},
        )
    face = ProcessingMessage(organization_id=ORG_A, event_id=EVENT_A, job_id=face_id)
    processor = VariantProcessor()
    assert Worker(db, {"face_index": processor}).process(face).state == "dead_letter"
    assert not processor.calls
    assert state(db, face)["last_error_code"] == "biometrics_disabled"


def test_50000_queued_jobs_with_worker_stopped_leave_api_responsive(worker_database, photo, client):
    db = worker_database
    queue = LocalQueue(environment="test")
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        jobs = conn.execute(
            """INSERT INTO marathon.photo_processing_jobs
            (organization_id,event_id,photo_id,job_kind,processing_version)
            SELECT %s,%s,%s,'preview',n FROM generate_series(1,50000) n RETURNING id""",
            (ORG_A, EVENT_A, photo),
        ).fetchall()
    for (job_id,) in jobs:
        queue.send(ProcessingMessage(organization_id=ORG_A, event_id=EVENT_A, job_id=job_id))
    assert len(queue.messages) == 50000

    def request(path):
        started = time.monotonic()
        response = client.get(path, headers={"Authorization": "Bearer owner-a"})
        return response.status_code, time.monotonic() - started

    paths = ["/health/live", "/health/ready", f"/v1/organizer/events/{EVENT_A}"] * 5
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(request, paths))
    assert all(status == 200 for status, _ in results), results
    assert max(elapsed for _, elapsed in results) < 5, results
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("""SELECT count(*) FROM marathon.photo_processing_jobs
            WHERE photo_id=:photo AND status='queued' AND attempt_count=0"""),
                {"photo": photo},
            )
            == 50000
        )
    assert all(item.receive_count == 0 for item in queue.messages)


def test_expiry_during_apply_rolls_back_all_outputs(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)

    class SlowApply(VariantProcessor):
        def prepare(self, job):
            insert = super().prepare(job)

            def apply(session):
                insert(session)
                session.execute(text("SELECT pg_sleep(1.1)"))

            return apply

    assert Worker(db, {"preview": SlowApply()}, lease_seconds=1).process(msg).state == "retry"
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=:p"), {"p": photo}
            )
            == 0
        )
    assert Worker(db, {"preview": VariantProcessor()}).process(msg).state == "completed"


def test_completed_job_survives_late_dlq_delivery(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    worker = Worker(db, {"preview": VariantProcessor()})
    assert worker.process(msg).state == "completed"
    assert worker.reconcile_dead_letter(msg).state == "completed"
    assert state(db, msg)["status"] == "completed"
    assert state(db, msg)["last_error_code"] is None


def test_database_budget_cannot_exceed_runtime_cap(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            """UPDATE marathon.photo_processing_jobs
            SET max_attempts=100,attempt_count=5 WHERE id=%s""",
            (msg.job_id,),
        )
    worker = Worker(db, {"preview": VariantProcessor()})
    assert worker.process(msg).state == "dead_letter"
    assert state(db, msg)["attempt_count"] == 5
    assert worker.backoff(1000) == 300


def test_database_exception_is_sanitized_and_does_not_block_batch(worker_database, photo):
    db = worker_database
    msg = make_job(db, photo)

    class SelectiveDatabaseFailure(Worker):
        def claim(self, message):
            if message.job_id != msg.job_id:
                raise RuntimeError("synthetic-private-database-error")
            return super().claim(message)

    queue = LocalQueue(environment="test")
    queue.send(msg.model_copy(update={"job_id": uuid4()}))
    queue.send(msg)
    event = queue.receive()
    response = batch_handler(
        event,
        SelectiveDatabaseFailure(db, {"preview": VariantProcessor()}),
        queue,
        source_arn="local:test",
    )
    assert response == {"batchItemFailures": [{"itemIdentifier": event["Records"][0]["messageId"]}]}
    assert state(db, msg)["status"] == "completed"
