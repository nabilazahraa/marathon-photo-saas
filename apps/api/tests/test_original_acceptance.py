"""Real PostgreSQL acceptance/concurrency/recovery with the unmodified worker LOGIN.

These exercise internal primitives, not completion-to-validation integration. No
broad session privilege is granted and no schema/DDL is installed by this test suite.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from PIL import Image
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_validation import image_bytes
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.database import root_mutation_transaction
from marathon_api.storage import Namespace, generate_key
from marathon_api.worker import acceptance
from marathon_api.worker.acceptance import CompletedOriginal, accept_original, original_timezone
from marathon_api.worker.dispatch import publish_jobs, recover_event_jobs
from marathon_api.worker.queue import LocalQueue, QueueError
from marathon_api.worker.runtime import Worker
from marathon_api.worker.validation import validate_original


@pytest.fixture(scope="session")
def acceptance_database(request):
    return request.getfixturevalue("_worker_database")


@pytest.fixture
def originals(acceptance_database):
    org, foreign, event, other, foreign_event = (uuid4() for _ in range(5))
    users, members, batches = [uuid4(), uuid4()], [uuid4(), uuid4()], [uuid4() for _ in range(3)]
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        for tenant, user, member in zip((org, foreign), users, members, strict=True):
            conn.execute(
                "INSERT INTO marathon.organizations(id,name,slug) VALUES (%s,'Synthetic',%s)",
                (tenant, uuid4().hex),
            )
            conn.execute(
                "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) "
                "VALUES (%s,%s,%s)",
                (user, str(user), uuid4().hex + "@example.invalid"),
            )
            conn.execute(
                "INSERT INTO "
                "marathon.organization_memberships(id,organization_id,user_id,role,status) "
                "VALUES (%s,%s,%s,'photographer','active')",
                (member, tenant, user),
            )
        for tenant, ev, batch, member in zip(
            (org, org, foreign),
            (event, other, foreign_event),
            batches,
            (members[0], members[0], members[1]),
            strict=True,
        ):
            conn.execute(
                "INSERT INTO "
                "marathon.events(id,organization_id,name,slug,timezone_name) "
                "VALUES (%s,%s,'Synthetic',%s,'Asia/Karachi')",
                (ev, tenant, uuid4().hex),
            )
            conn.execute(
                "INSERT INTO "
                "marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id) "
                "VALUES (%s,%s,%s,%s)",
                (batch, tenant, ev, member),
            )
    receipts = [
        CompletedOriginal(
            tenant,
            ev,
            batch,
            member,
            generate_key(tenant, ev, Namespace.ORIGINALS),
            "synthetic.jpg",
        )
        for tenant, ev, batch, member in zip(
            (org, org, foreign),
            (event, other, foreign_event),
            batches,
            (members[0], members[0], members[1]),
            strict=True,
        )
    ]
    yield receipts
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        for table in (
            "photo_processing_jobs",
            "photo_usage_events",
            "photos",
            "photo_upload_batches",
            "events",
            "organization_memberships",
            "organizations",
        ):
            column = "id" if table == "organizations" else "organization_id"
            conn.execute(
                sql.SQL("DELETE FROM marathon.{} WHERE {}=ANY(%s::uuid[])").format(
                    sql.Identifier(table), sql.Identifier(column)
                ),
                ([org, foreign],),
            )
        conn.execute("DELETE FROM marathon.app_users WHERE id=ANY(%s::uuid[])", (users,))


def accept(db, original, data=None):
    metadata = validate_original(
        image_bytes() if data is None else data, event_timezone=ZoneInfo("Asia/Karachi")
    )
    with db.tenant(original.organization_id) as session, root_mutation_transaction(session):
        return accept_original(session, original, metadata)


def counts(db, original):
    with db.tenant(original.organization_id) as session:
        return tuple(
            session.scalar(
                text(f"SELECT count(*) FROM marathon.{table} WHERE event_id=:event"),
                {"event": original.event_id},
            )
            for table in ("photos", "photo_usage_events", "photo_processing_jobs")
        )


def test_accepts_hidden_pending_metadata_usage_and_two_jobs(acceptance_database, originals):
    original = originals[0]
    result = accept(acceptance_database, original)
    assert result.state == "accepted" and len(result.jobs) == 2
    assert counts(acceptance_database, original) == (1, 1, 2)
    with acceptance_database.tenant(original.organization_id) as session:
        row = (
            session.execute(
                text("SELECT * FROM marathon.photos WHERE id=:id"), {"id": result.photo_id}
            )
            .mappings()
            .one()
        )
        assert row["publication_status"] == "hidden" and row["processing_status"] == "pending"
        assert row["byte_size"] == len(image_bytes()) and (row["width_px"], row["height_px"]) == (
            32,
            24,
        )
        assert (
            row["source_filename"] == "synthetic.jpg"
            and row["upload_batch_id"] == original.upload_batch_id
        )
        assert original_timezone(session, original) == ZoneInfo("Asia/Karachi")
        assert set(
            session.scalars(
                text("SELECT job_kind FROM marathon.photo_processing_jobs WHERE photo_id=:id"),
                {"id": result.photo_id},
            )
        ) == {"preview", "bib_ocr"}
        assert (
            session.scalar(
                text(
                    "SELECT sum(photo_delta) FROM marathon.photo_usage_events WHERE "
                    "photo_id=:id AND usage_kind='accepted_original'"
                ),
                {"id": result.photo_id},
            )
            == 1
        )
    assert original.object_key not in repr(original) + repr(result)


def test_replay_and_concurrent_acceptance_are_exactly_once(acceptance_database, originals):
    original = originals[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: accept(acceptance_database, original), range(4)))
    assert len({r.photo_id for r in results}) == 1
    assert all(r == results[0] for r in results)
    assert accept(acceptance_database, original) == results[0]
    assert counts(acceptance_database, original) == (1, 1, 2)


def test_concurrent_duplicate_objects_create_no_additional_photo_or_charge(
    acceptance_database, originals
):
    first = originals[0]
    second = replace(
        first, object_key=generate_key(first.organization_id, first.event_id, Namespace.ORIGINALS)
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda r: accept(acceptance_database, r), [first, second]))
    assert sorted(r.state for r in results) == ["accepted", "duplicate"]
    assert results[0].photo_id == results[1].photo_id
    assert next(r for r in results if r.state == "duplicate").jobs == ()
    assert counts(acceptance_database, first) == (1, 1, 2)


def test_identical_bytes_in_different_events_and_tenants_accepted(acceptance_database, originals):
    results = [accept(acceptance_database, original) for original in originals]
    assert len({r.photo_id for r in results}) == 3
    assert all(counts(acceptance_database, original) == (1, 1, 2) for original in originals)


@pytest.mark.parametrize(
    "field", ["event_id", "upload_batch_id", "uploader_membership_id", "organization_id"]
)
def test_forged_relationships_deny_without_writes(acceptance_database, originals, field):
    original = replace(originals[0], **{field: uuid4()})
    with pytest.raises(ValueError):
        accept(acceptance_database, original)
    assert counts(acceptance_database, originals[0]) == (0, 0, 0)


def test_wrong_transaction_context_denies(acceptance_database, originals):
    original = originals[0]
    metadata = validate_original(image_bytes(), event_timezone=ZoneInfo("UTC"))
    for org in [originals[2].organization_id, None]:
        if org:
            with acceptance_database.tenant(org) as session, pytest.raises(ValueError):
                accept_original(session, original, metadata)
        else:
            from sqlalchemy.orm import Session

            with (
                Session(acceptance_database.worker) as session,
                session.begin(),
                pytest.raises(ValueError),
            ):
                accept_original(session, original, metadata)
    assert counts(acceptance_database, original) == (0, 0, 0)


def test_revoked_membership_blocks_internal_acceptance(acceptance_database, originals):
    original = originals[0]
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            (original.uploader_membership_id,),
        )
    with pytest.raises(ValueError, match="original_scope_unavailable"):
        accept(acceptance_database, original)
    assert counts(acceptance_database, original) == (0, 0, 0)


def test_changed_bytes_or_filename_on_same_key_are_identity_conflicts(
    acceptance_database, originals
):
    original = originals[0]
    accept(acceptance_database, original)
    for changed, data in [
        (replace(original, source_filename="other.jpg"), None),
        (original, image_bytes(mode="L")),
    ]:
        with pytest.raises(ValueError, match="original_identity_conflict"):
            accept(acceptance_database, changed, data)
    assert counts(acceptance_database, original) == (1, 1, 2)


@pytest.mark.parametrize(
    "filename",
    ["../image.jpg", "folder/image.jpg", "private\\image.jpg", "bad\nname.jpg", "x" * 256],
)
def test_unsafe_source_filename_is_not_persisted(acceptance_database, originals, filename):
    with pytest.raises(ValueError, match="invalid_source_filename"):
        accept(acceptance_database, replace(originals[0], source_filename=filename))
    assert counts(acceptance_database, originals[0]) == (0, 0, 0)


def test_failure_during_second_job_rolls_back_photo_usage_and_first_job(
    acceptance_database, originals, monkeypatch
):
    enqueue = acceptance.enqueue_job

    def failing(session, **kwargs):
        if kwargs["job_kind"] == "bib_ocr":
            session.execute(text("SELECT 1/0"))
        return enqueue(session, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(acceptance, "enqueue_job", failing)
        with pytest.raises(DBAPIError):
            accept(acceptance_database, originals[0])
    assert counts(acceptance_database, originals[0]) == (0, 0, 0)
    assert accept(acceptance_database, originals[0]).state == "accepted"


def test_following_receipt_write_failure_would_rollback_all_acceptance(
    acceptance_database, originals
):
    original = originals[0]
    with (
        pytest.raises(DBAPIError),
        acceptance_database.tenant(original.organization_id) as session,
        root_mutation_transaction(session),
    ):
        accept_original(
            session, original, validate_original(image_bytes(), event_timezone=ZoneInfo("UTC"))
        )
        session.execute(text("SELECT 1/0"))
    assert counts(acceptance_database, original) == (0, 0, 0)


def test_lost_response_replay_does_not_reset_completed_jobs(acceptance_database, originals):
    original = originals[0]
    result = accept(acceptance_database, original)

    class Noop:
        def prepare(self, job):
            return lambda session: None

    worker = Worker(acceptance_database, {"preview": Noop(), "bib_ocr": Noop()})
    for job in result.jobs:
        assert worker.process(job).state == "completed"
    assert accept(acceptance_database, original) == result
    queue = LocalQueue(environment="test")
    assert (
        recover_event_jobs(
            acceptance_database,
            queue,
            organization_id=original.organization_id,
            event_id=original.event_id,
        ).scanned
        == 0
    )
    assert counts(acceptance_database, original) == (1, 1, 2)


def test_queue_failure_after_commit_is_recoverable_and_tenant_event_scoped(
    acceptance_database, originals
):
    original = originals[0]
    result = accept(acceptance_database, original)

    class FailingQueue(LocalQueue):
        def send(self, message):
            raise QueueError()

    assert publish_jobs(FailingQueue(environment="test"), result.jobs) == (0, 2)
    assert counts(acceptance_database, original) == (1, 1, 2)
    queue = LocalQueue(environment="test")
    for org, event in [
        (originals[2].organization_id, original.event_id),
        (original.organization_id, originals[1].event_id),
    ]:
        assert (
            recover_event_jobs(
                acceptance_database, queue, organization_id=org, event_id=event
            ).scanned
            == 0
        )
    first = recover_event_jobs(
        acceptance_database,
        queue,
        organization_id=original.organization_id,
        event_id=original.event_id,
        limit=1,
    )
    second = recover_event_jobs(
        acceptance_database,
        queue,
        organization_id=original.organization_id,
        event_id=original.event_id,
        limit=1,
        after=first.cursor,
    )
    assert first.sent == second.sent == 1 and first.cursor != second.cursor
    assert len(queue.messages) == 2
    assert (
        recover_event_jobs(
            acceptance_database,
            queue,
            organization_id=original.organization_id,
            event_id=original.event_id,
            after=second.cursor,
        ).scanned
        == 0
    )


def test_recovery_skips_live_lease_and_recovers_expired_lease(acceptance_database, originals):
    original = originals[0]
    result = accept(acceptance_database, original)
    worker = Worker(acceptance_database, {})
    worker.claim(result.jobs[0])
    queue = LocalQueue(environment="test")

    def recover():
        return recover_event_jobs(
            acceptance_database,
            queue,
            organization_id=original.organization_id,
            event_id=original.event_id,
        )

    assert recover().scanned == 1
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "UPDATE marathon.photo_processing_jobs SET "
            "lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
            (result.jobs[0].job_id,),
        )
    assert recover().scanned == 2


def test_worker_receipt_access_is_column_limited_after_migration_0011(
    acceptance_database, originals
):
    with acceptance_database.tenant(originals[0].organization_id) as session:
        assert not session.scalar(
            text(
                "SELECT has_table_privilege(current_user,'marathon.photo_upload_sessions','SELECT')"
            )
        )
        assert session.scalar(
            text(
                "SELECT "
                "has_column_privilege(current_user,'marathon.photo_upload_sessions','id','SELECT')"
            )
        )
        assert not session.scalar(
            text(
                "SELECT has_table_privilege(current_user,'marathon.photo_upload_batches','UPDATE')"
            )
        )
        with pytest.raises(DBAPIError):
            session.execute(
                text("SELECT provider_multipart_upload_id FROM marathon.photo_upload_sessions")
            )


def test_exif_capture_time_is_persisted_with_original_attribution(acceptance_database, originals):
    exif = Image.Exif()
    exif[34665] = {36867: "2026:11:20 14:30:00", 36881: "+05:00"}
    result = accept(acceptance_database, originals[0], image_bytes(exif=exif))
    with acceptance_database.tenant(originals[0].organization_id) as session:
        row = session.execute(
            text(
                "SELECT p.captured_at,b.uploader_membership_id "
                "FROM marathon.photos p JOIN marathon.photo_upload_batches b "
                "ON (b.organization_id,b.event_id,b.id)="
                "(p.organization_id,p.event_id,p.upload_batch_id) WHERE p.id=:id"
            ),
            {"id": result.photo_id},
        ).one()
        assert row.captured_at == datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
        assert row.uploader_membership_id == originals[0].uploader_membership_id


def test_recovery_excludes_future_and_terminal_jobs_and_bounds_pages(
    acceptance_database, originals
):
    original = originals[0]
    result = accept(acceptance_database, original)
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "UPDATE marathon.photo_processing_jobs SET "
            "next_attempt_at=clock_timestamp()+interval '1 hour' WHERE id=%s",
            (result.jobs[0].job_id,),
        )
        conn.execute(
            "UPDATE marathon.photo_processing_jobs SET status='dead_letter' WHERE id=%s",
            (result.jobs[1].job_id,),
        )
    queue = LocalQueue(environment="test")
    assert (
        recover_event_jobs(
            acceptance_database,
            queue,
            organization_id=original.organization_id,
            event_id=original.event_id,
        ).scanned
        == 0
    )
    for limit in [0, -1, 1001, True]:
        with pytest.raises(ValueError, match="invalid_dispatch_limit"):
            recover_event_jobs(
                acceptance_database,
                queue,
                organization_id=original.organization_id,
                event_id=original.event_id,
                limit=limit,
            )


def test_partial_send_failure_does_not_block_other_durable_jobs(acceptance_database, originals):
    original = originals[0]
    result = accept(acceptance_database, original)

    class SelectiveQueue(LocalQueue):
        def send(self, message):
            if message == result.jobs[0]:
                raise QueueError()
            super().send(message)

    queue = SelectiveQueue(environment="test")
    assert publish_jobs(queue, result.jobs) == (1, 1)
    assert len(queue.messages) == 1
    assert counts(acceptance_database, original) == (1, 1, 2)


def test_acceptance_lock_contention_is_bounded_and_can_retry(acceptance_database, originals):
    original = originals[0]
    metadata = validate_original(image_bytes(), event_timezone=ZoneInfo("Asia/Karachi"))
    with (
        acceptance_database.tenant(original.organization_id) as session,
        root_mutation_transaction(session),
    ):
        first = accept_original(session, original, metadata)
        with ThreadPoolExecutor(max_workers=1) as pool:
            contending = pool.submit(accept, acceptance_database, original)
            with pytest.raises(DBAPIError) as caught:
                contending.result(timeout=8)
            assert caught.value.orig.sqlstate == "55P03"
    assert accept(acceptance_database, original) == first
    assert counts(acceptance_database, original) == (1, 1, 2)


def test_recovery_table_lock_is_bounded_and_does_not_touch_acceptance(
    acceptance_database, originals
):
    original = originals[0]
    accept(acceptance_database, original)
    queue = LocalQueue(environment="test")
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("LOCK TABLE marathon.photo_processing_jobs IN ACCESS EXCLUSIVE MODE")
        with pytest.raises(DBAPIError) as caught:
            recover_event_jobs(
                acceptance_database,
                queue,
                organization_id=original.organization_id,
                event_id=original.event_id,
            )
        assert caught.value.orig.sqlstate == "55P03"
    assert queue.messages == [] and counts(acceptance_database, original) == (1, 1, 2)
    assert (
        recover_event_jobs(
            acceptance_database,
            queue,
            organization_id=original.organization_id,
            event_id=original.event_id,
        ).sent
        == 2
    )
