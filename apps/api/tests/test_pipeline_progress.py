"""P3-013 progress against real PostgreSQL 17, restricted LOGINs and offline workers."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import event as sa_event
from sqlalchemy import text
from test_original_validation import image_bytes
from test_previews import preview_case as _preview_case  # noqa: F401
from test_previews import process
from test_upload_cleanup import finish_jobs, seal, view
from test_upload_workflow import batch, call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import exhaust, message, stored, upload
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import progress


@pytest.fixture
def progress_case(request):
    w = request.getfixturevalue("_pipeline_case")
    yield w
    sql("DELETE FROM marathon.event_fee_contracts WHERE organization_id=%s", (w["org"],))


def get_progress(w, bid=None, *, actor="owner", event=None):
    return call(
        w,
        "GET",
        f"upload-batches/{bid}/progress" if bid else "pipeline-progress",
        actor=actor,
        event=event,
    )


def counts(w, bid=None, **kwargs):
    r = get_progress(w, bid, **kwargs)
    assert r.status_code == 200, r.text
    return r.json()


def accept(w, bid=None, *, data=None):
    bid, uid = upload(w, bid=bid)
    stored(w, uid, data or image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"
    photo = sql(
        "SELECT photo_id FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    )[0][0]
    return bid, uid, photo


def test_pipeline_progress_empty_and_read_only(progress_case):
    w = progress_case
    empty = counts(w)
    assert all(v == 0 for k, v in empty.items() if k.endswith("Count"))
    assert empty["batchId"] is None and empty["batchStatus"] is None
    bid = batch(w)
    before = sql(
        "SELECT status,original_count,xmin::text FROM marathon.photo_upload_batches WHERE id=%s",
        (bid,),
    )
    audits = sql("SELECT count(*) FROM marathon.audit_events WHERE event_id=%s", (w["event"],))
    v = counts(w, bid, actor="photo")
    assert v["batchStatus"] == "uploading" and v["batches"] == {
        "uploading": 1,
        "processing": 0,
        "completed": 0,
        "failed": 0,
    }
    assert all(v == 0 for k, v in v.items() if k.endswith("Count"))
    assert (
        sql(
            "SELECT status,original_count,xmin::text FROM marathon.photo_upload_batches "
            "WHERE id=%s",
            (bid,),
        )
        == before
    )
    assert (
        sql("SELECT count(*) FROM marathon.audit_events WHERE event_id=%s", (w["event"],)) == audits
    )
    assert seal(w, bid).json()["status"] == "failed"
    assert counts(w, bid)["batches"]["failed"] == 1


def test_pipeline_progress_receipts_acceptance_mixed_outcomes_and_cleanup(progress_case):
    w = progress_case
    bid, pending = upload(w)
    _, unfinished = upload(w, bid=bid, finish=False)
    sql("UPDATE marathon.photo_upload_sessions SET status='uploading' WHERE id=%s", (unfinished,))
    c = counts(w, bid)
    assert (
        c["uploadAttemptCount"],
        c["uploadedCount"],
        c["uploadingCount"],
        c["validationPendingCount"],
    ) == (2, 1, 1, 1)
    # A completed receipt with no job (legacy interrupted enqueue) is also pending.
    legacy = uuid4()
    sql(
        """INSERT INTO marathon.photo_upload_sessions
      (id,organization_id,event_id,upload_batch_id,object_key,status,expires_at,completed_at)
      VALUES (%s,%s,%s,%s,%s,'completed',now()+interval '1 day',now())""",
        (legacy, w["org"], w["event"], bid, f"synthetic/{legacy}"),
    )
    assert counts(w, bid)["validationPendingCount"] == 2
    # Abort keeps a tombstone; GET must not contact the provider or mutate it.
    sql("UPDATE marathon.photo_upload_sessions SET status='aborted' WHERE id=%s", (unfinished,))
    stored(w, pending, image_bytes())
    assert w["worker"].process(message(w, pending)).state == "completed"
    _, rejected = upload(w, bid=bid)
    stored(w, rejected, b"invalid synthetic JPEG")
    assert w["worker"].process(message(w, rejected)).state == "completed"
    _, duplicate = upload(w, bid=bid)
    stored(w, duplicate, image_bytes())
    assert w["worker"].process(message(w, duplicate)).state == "completed"
    _, dead = upload(w, bid=bid)
    exhaust(dead)
    assert w["worker"].reconcile_dead_letter(message(w, dead)).state == "completed"
    c = counts(w, bid, actor="photo")
    expected = {
        "uploadAttemptCount": 6,
        "uploadedCount": 5,
        "acceptedPhotoCount": 1,
        "uploadingCount": 0,
        "validationPendingCount": 1,
        "rejectedCount": 1,
        "duplicateCount": 1,
        "validationFailedCount": 1,
        "abandonedCount": 1,
        "processingCount": 1,
        "processingFailedCount": 0,
        "failedCount": 2,
        "publishedCount": 0,
    }
    assert {k: c[k] for k in expected} == expected
    # Remove only the synthetic legacy pending receipt by rejecting it through a
    # canonical job; all genuine worker history remains intact.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as fixture:
        # The receipt guard is FORCE RLS even when the harness seeds fixtures.
        fixture.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(w["org"]),))
        fixture.execute(
            """INSERT INTO marathon.photo_validation_jobs
            (organization_id,event_id,upload_session_id,status,rejection_code)
            VALUES (%s,%s,%s,'rejected','invalid_image')""",
            (w["org"], w["event"], legacy),
        )
    finish_jobs(w)
    assert seal(w, bid).json()["status"] == "failed"
    settled = counts(w, bid)
    assert (
        settled["processingCount"],
        settled["acceptedPhotoCount"],
        settled["rejectedCount"],
    ) == (0, 1, 2)
    assert counts(w) == {**settled, "batchId": None, "batchStatus": None}
    assert sql(
        "SELECT coalesce(sum(photo_delta),0) FROM marathon.photo_usage_events WHERE event_id=%s",
        (w["event"],),
    ) == [(1,)]
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]
    # Existing durable cleanup can settle abandoned work without losing counts.
    with w["database"].tenant(w["org"]) as session:
        session.execute(text("SELECT marathon.prepare_upload_cleanup(:e,25)"), {"e": w["event"]})
    assert counts(w, bid) == settled


@pytest.mark.parametrize(
    "preview,ocr,pending,failed",
    [
        ("queued", "queued", 1, 0),
        ("running", "completed", 1, 0),
        ("completed", "running", 1, 0),
        ("completed", "completed", 0, 0),
        ("failed", "completed", 0, 1),
        ("dead_letter", "queued", 1, 1),
        ("completed", "dead_letter", 0, 1),
    ],
)
def test_pipeline_progress_distinct_photos_across_stages_versions(
    progress_case, preview, ocr, pending, failed
):
    w = progress_case
    bid, _, photo = accept(w)
    for kind, status in [("preview", preview), ("bib_ocr", ocr)]:
        sql(
            """UPDATE marathon.photo_processing_jobs SET status=%s,started_at=now(),
          finished_at=CASE WHEN %s='completed' THEN now() ELSE NULL END,
          lease_owner=CASE WHEN %s='running' THEN 'synthetic' ELSE NULL END,
          lease_expires_at=CASE WHEN %s='running' THEN now()+interval '1 hour' ELSE NULL END
          WHERE photo_id=%s AND job_kind=%s""",
            (status, status, status, status, photo, kind),
        )
    c = counts(w, bid)
    assert (
        c["acceptedPhotoCount"],
        c["processingCount"],
        c["processingFailedCount"],
        c["failedCount"],
    ) == (1, pending, failed, failed)
    # New completed versions never multiply photographs or hide older pending/failure.
    for version in range(2, 6):
        for kind in ("preview", "bib_ocr"):
            sql(
                """INSERT INTO marathon.photo_processing_jobs
              (organization_id,event_id,photo_id,job_kind,processing_version,status,started_at,finished_at)
              VALUES (%s,%s,%s,%s,%s,'completed',now(),now())""",
                (w["org"], w["event"], photo, kind, version),
            )
    assert counts(w, bid) == c


def test_pipeline_progress_validation_retries_and_completed_batches(progress_case):
    w = progress_case
    bid, uid = upload(w)
    claim = w["worker"].claim_validation(message(w, uid))
    assert counts(w, bid)["validationPendingCount"] == 1
    assert w["worker"].fail_validation(claim).state == "retry"
    assert counts(w, bid)["validationPendingCount"] == 1
    sql(
        "UPDATE marathon.photo_validation_jobs SET next_attempt_at=now() "
        "WHERE upload_session_id=%s",
        (uid,),
    )
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"
    finish_jobs(w)
    assert seal(w, bid).json()["status"] == "completed"
    c = counts(w, bid)
    assert c["batches"]["completed"] == 1 and c["uploadedCount"] == c["acceptedPhotoCount"] == 1
    assert c["failedCount"] == c["processingCount"] == c["validationPendingCount"] == 0


@pytest.mark.parametrize("actor", ["owner", "admin"])
def test_pipeline_progress_owner_admin_without_assignment(progress_case, actor):
    w = progress_case
    bid, _, _ = accept(w)
    assert counts(w, actor=actor)["acceptedPhotoCount"] == 1
    assert counts(w, bid, actor=actor)["acceptedPhotoCount"] == 1
    assert counts(w, actor=actor, event=w["other"])["acceptedPhotoCount"] == 0


def test_pipeline_progress_photographer_ownership_and_event_tenant_scope(progress_case):
    w = progress_case
    bid, _, _ = accept(w)
    assert counts(w, bid, actor="photo")["acceptedPhotoCount"] == 1
    for actor in ("second", "billing", "viewer", "foreign"):
        assert get_progress(w, bid, actor=actor).status_code in {403, 404}
    for actor in ("photo", "second", "billing", "viewer", "foreign"):
        assert get_progress(w, actor=actor).status_code in {403, 404}
    for ev in (w["other"], w["foreign_event"]):
        assert get_progress(w, bid, actor="photo", event=ev).status_code in {403, 404}
        assert get_progress(w, bid, event=ev).status_code == 404
    # The assigned second photographer sees only their empty batch.
    second = uuid4()
    sql(
        """INSERT INTO marathon.photo_upload_batches
        (id,organization_id,event_id,uploader_membership_id) VALUES (%s,%s,%s,%s)""",
        (second, w["org"], w["event"], w["members"]["second"]),
    )
    assert counts(w, second, actor="second")["acceptedPhotoCount"] == 0
    assert get_progress(w, second, actor="photo").status_code == 404
    for suffix in ("pipeline-progress", f"upload-batches/{bid}/progress"):
        url = f"/v1/organizer/events/{w['event']}/{suffix}"
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            assert w["client"].get(url, headers=headers).status_code == 401
    assert get_progress(w, "malformed", actor="photo").status_code == 422


@pytest.mark.parametrize(
    "table,status",
    [
        ("app_users", "disabled"),
        ("organizations", "suspended"),
        ("organization_memberships", "revoked"),
        ("event_staff_assignments", "revoked"),
    ],
)
def test_pipeline_progress_revocation_rechecked_at_summary(
    progress_case, monkeypatch, table, status
):
    w = progress_case
    bid = batch(w)
    real = progress.event_scope

    def revoke(*args, **kwargs):
        result = real(*args, **kwargs)
        if table == "event_staff_assignments":
            sql(
                "UPDATE marathon.event_staff_assignments SET status=%s WHERE membership_id=%s",
                (status, w["members"]["photo"]),
            )
        else:
            identifier = (
                w["users"]["photo"]
                if table == "app_users"
                else w["org"]
                if table == "organizations"
                else w["members"]["photo"]
            )
            sql(f"UPDATE marathon.{table} SET status=%s WHERE id=%s", (status, identifier))
        return result

    monkeypatch.setattr(progress, "event_scope", revoke)
    r = get_progress(w, bid, actor="photo")
    assert r.status_code in {401, 403, 404}
    assert "synthetic" not in r.text and str(bid) not in r.text


@pytest.mark.parametrize("role", ["manager", "editor", "viewer"])
def test_pipeline_progress_photographer_requires_exact_event_role(progress_case, role):
    w = progress_case
    bid = batch(w)
    sql(
        "UPDATE marathon.event_staff_assignments SET event_role=%s WHERE membership_id=%s",
        (role, w["members"]["photo"]),
    )
    assert get_progress(w, bid, actor="photo").status_code == 404


def test_pipeline_progress_missing_forged_rls_context(progress_case):
    w = progress_case
    bid, _, _ = accept(w)
    db = w["client"].app.state.context.db
    params = dict(org=w["org"], event=w["event"], batch=bid, actor=w["users"]["photo"])
    with db.app.connect() as conn, conn.begin():
        assert conn.execute(text(progress.PROGRESS_SQL), params).all() == []
    with db.tenant(w["foreign"]) as session:
        assert session.execute(text(progress.PROGRESS_SQL), params).all() == []
    with db.tenant(w["org"]) as session:
        # Forging only the tenant GUC never grants foreign identity or batch ownership.
        assert (
            session.execute(
                text(progress.PROGRESS_SQL), {**params, "actor": w["users"]["foreign"]}
            ).all()
            == []
        )
    assert sql(
        "SELECT bool_and(relforcerowsecurity) FROM pg_class WHERE oid=ANY(%s::regclass[])",
        (
            [
                "marathon." + t
                for t in (
                    "photos",
                    "photo_upload_batches",
                    "photo_upload_sessions",
                    "photo_validation_jobs",
                    "photo_processing_jobs",
                    "photo_usage_events",
                )
            ],
        ),
    ) == [(True,)]


def test_pipeline_progress_single_statement_snapshot_during_atomic_worker_commit(progress_case):
    w = progress_case
    bid, uid = upload(w)
    db = w["client"].app.state.context.db
    read, release = Event(), Event()

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "WITH authority AS" in statement:
            read.set()
            assert release.wait(15)

    sa_event.listen(db.app, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(counts, w, bid)
            assert read.wait(10)
            # Real restricted worker atomically accepts original + ledger + jobs.
            stored(w, uid, image_bytes())
            assert w["worker"].process(message(w, uid)).state == "completed"
            release.set()
            old = result.result(15)
            assert (
                old["validationPendingCount"],
                old["acceptedPhotoCount"],
                old["processingCount"],
            ) == (1, 0, 0)
    finally:
        release.set()
        sa_event.remove(db.app, "after_cursor_execute", pause)
    new = counts(w, bid)
    assert (new["validationPendingCount"], new["acceptedPhotoCount"], new["processingCount"]) == (
        0,
        1,
        1,
    )


def test_pipeline_progress_no_pipeline_row_locks_and_snapshot_reconciliation(progress_case):
    w = progress_case
    bid, _, _ = accept(w)
    assert seal(w, bid).json()["status"] == "processing"
    # An open writer changes all downstream jobs and batch status together.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as writer:
        writer.execute(
            """UPDATE marathon.photo_processing_jobs SET status='completed',
            started_at=now(),finished_at=now() WHERE event_id=%s""",
            (w["event"],),
        )
        writer.execute(
            "UPDATE marathon.photo_upload_batches SET status='completed' WHERE id=%s", (bid,)
        )
        old = counts(w, bid)  # must return without waiting for the writer's photo/job/batch locks
        assert old["processingCount"] == 1 and old["batchStatus"] == "processing"
    new = counts(w, bid)
    assert new["processingCount"] == 0 and new["batchStatus"] == "completed"
    assert view(w, bid)["status"] == "completed"


def test_pipeline_progress_publication_hiding_and_worker_completion_snapshot(request):
    w = request.getfixturevalue("_preview_case")
    assert counts(w)["publishedCount"] == 0
    assert counts(w)["processingCount"] == 1
    assert process(w).state == "completed"
    # OCR still pending; successful preview alone must never imply published.
    assert counts(w)["processingCount"] == 1 and counts(w)["publishedCount"] == 0
    assert (
        call(
            w,
            "PATCH",
            f"photos/{w['photo']}",
            actor="owner",
            body={"publicationStatus": "published"},
        ).status_code
        == 204
    )
    before = sql("SELECT published_at,xmin::text FROM marathon.photos WHERE id=%s", (w["photo"],))
    assert counts(w)["publishedCount"] == 1
    assert (
        sql("SELECT published_at,xmin::text FROM marathon.photos WHERE id=%s", (w["photo"],))
        == before
    )
    db = w["client"].app.state.context.db
    read, release = Event(), Event()

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "WITH authority AS" in statement:
            read.set()
            assert release.wait(15)

    sa_event.listen(db.app, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(counts, w)
            assert read.wait(10)
            assert (
                call(
                    w,
                    "PATCH",
                    f"photos/{w['photo']}",
                    actor="admin",
                    body={"publicationStatus": "hidden"},
                ).status_code
                == 204
            )
            release.set()
            assert result.result(15)["publishedCount"] == 1
    finally:
        release.set()
        sa_event.remove(db.app, "after_cursor_execute", pause)
    assert counts(w)["publishedCount"] == 0
    assert sql("SELECT published_at FROM marathon.photos WHERE id=%s", (w["photo"],)) == [(None,)]
    assert (
        call(
            w, "PATCH", f"photos/{w['photo']}", actor="owner", body={"publicationStatus": "review"}
        ).status_code
        == 204
    )
    assert counts(w)["publishedCount"] == 0
