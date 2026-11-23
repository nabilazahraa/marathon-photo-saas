"""P3-010 local regression: real restricted PostgreSQL roles and offline S3."""

import os
import runpy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import psycopg
import pytest
import yaml
from botocore.stub import ANY
from fastapi import FastAPI
from openapi_schema_validator import OAS30Validator
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_validation import image_bytes
from test_upload_workflow import PARTS, batch, call, location, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import (
    exhaust,
    message,
    stored,
    upload,
)
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import uploads
from marathon_api.worker.cleanup import sweep_rejected
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.reconcile import recovery_handler


@pytest.fixture
def cleanup_case(request):
    return request.getfixturevalue("_pipeline_case")


def seal(w, bid):
    return call(w, "POST", f"upload-batches/{bid}/complete")


def view(w, bid):
    response = call(w, "GET", f"upload-batches/{bid}")
    assert response.status_code == 200, response.text
    return response.json()


def finish_jobs(w):
    for (identifier,) in sql(
        "SELECT id FROM marathon.photo_processing_jobs WHERE organization_id=%s",
        (w["org"],),
    ):
        assert (
            w["worker"]
            .process(
                ProcessingMessage(organization_id=w["org"], event_id=w["event"], job_id=identifier)
            )
            .state
            == "completed"
        )


def reject(w, bid=None):
    bid, uid = upload(w, bid=bid)
    stored(w, uid, b"synthetic invalid image")
    assert w["worker"].process(message(w, uid)).state == "completed"
    return bid, uid


def sweep(w, **kwargs):
    options = dict(organization=w["org"], event=w["event"])
    options.update(kwargs)
    return sweep_rejected(w["database"], w["worker"].stores, **options)


def head(w, uid, tag='"synthetic-etag"'):
    w["stub"].add_response("head_object", {"ContentLength": 100, "ETag": tag}, location(uid))
    return tag


def expired(uid):
    sql(
        "UPDATE marathon.photo_upload_sessions SET created_at=now()-interval '25 hours', "
        "expires_at=now()-interval '1 hour' WHERE id=%s",
        (uid,),
    )


def test_batch_success_sealing_waits_for_validation_and_downstream(cleanup_case):
    w = cleanup_case
    bid, uid = upload(w)
    assert view(w, bid)["status"] == "uploading"
    assert seal(w, bid).json()["status"] == "processing"
    assert view(w, bid)["originalCount"] == 0
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert view(w, bid)["status"] == "processing"
    finish_jobs(w)
    assert view(w, bid)["status"] == "completed"
    assert view(w, bid)["originalCount"] == 1
    assert seal(w, bid).json()["status"] == "completed"
    assert (
        call(
            w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": str(uuid4())}
        ).status_code
        == 409
    )
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]


def test_partial_batch_failed_without_discarding_accepted_original(cleanup_case):
    w = cleanup_case
    bid, accepted = upload(w)
    _, rejected = upload(w, bid=bid)
    _, duplicate = upload(w, bid=bid)
    assert seal(w, bid).json()["status"] == "processing"
    for uid, data in [
        (accepted, image_bytes()),
        (rejected, b"invalid"),
        (duplicate, image_bytes()),
    ]:
        stored(w, uid, data)
        assert w["worker"].process(message(w, uid)).state == "completed"
    finish_jobs(w)
    state = view(w, bid)
    assert (
        state["status"],
        state["originalCount"],
        state["rejectedCount"],
        state["duplicateCount"],
    ) == ("failed", 1, 1, 1)
    assert len(state["sessions"]) == 3
    assert seal(w, bid).json() == state
    assert sql("SELECT count(*) FROM marathon.photos WHERE event_id=%s", (w["event"],)) == [(1,)]


def test_duplicate_only_batch_completes_with_zero_new_originals(cleanup_case):
    w = cleanup_case
    _, first = upload(w)
    stored(w, first, image_bytes())
    assert w["worker"].process(message(w, first)).state == "completed"
    bid, second = upload(w)
    stored(w, second, image_bytes())
    assert w["worker"].process(message(w, second)).state == "completed"
    state = seal(w, bid).json()
    assert (state["status"], state["originalCount"], state["duplicateCount"]) == ("completed", 0, 1)


@pytest.mark.parametrize(
    "kind", ["rejected", "validation_dead_letter", "processing_dead_letter", "empty"]
)
def test_terminal_failure_batches(cleanup_case, kind):
    w = cleanup_case
    if kind == "empty":
        bid = batch(w)
    elif kind == "rejected":
        bid, _ = reject(w)
    else:
        bid, uid = upload(w)
        if kind == "validation_dead_letter":
            exhaust(uid)
            assert w["worker"].reconcile_dead_letter(message(w, uid)).state == "completed"
        else:
            stored(w, uid, image_bytes())
            assert w["worker"].process(message(w, uid)).state == "completed"
            sql(
                "UPDATE marathon.photo_processing_jobs SET status='dead_letter' WHERE event_id=%s",
                (w["event"],),
            )
    state = seal(w, bid).json()
    assert state["status"] == "failed"
    assert state["originalCount"] == (1 if kind == "processing_dead_letter" else 0)


def test_unfinished_session_blocks_seal_then_expiry_persists_on_provider_failure(cleanup_case):
    w = cleanup_case
    bid, uid = upload(w, finish=False)
    assert seal(w, bid).status_code == 409
    assert view(w, bid)["status"] == "uploading"
    expired(uid)
    handle = location(uid, True)
    w["stub"].add_client_error("abort_multipart_upload", "SlowDown", expected_params=handle)
    result = seal(w, bid)
    assert result.status_code == 202 and result.json()["status"] == "failed"
    assert sql(
        "SELECT status,provider_multipart_upload_id IS NOT NULL FROM "
        "marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [("expired", True)]
    w["stub"].add_client_error("abort_multipart_upload", "NoSuchUpload", expected_params=handle)
    assert view(w, bid)["status"] == "failed"
    assert sql(
        "SELECT provider_multipart_upload_id FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [(None,)]
    assert view(w, bid)["status"] == "failed"  # No further provider calls.
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 409


def test_expiry_and_abort_calls_are_bounded_and_persist_acknowledgements(cleanup_case, monkeypatch):
    w = cleanup_case
    monkeypatch.setattr(uploads, "MAX_ABORTS_PER_READ", 2)
    bid = batch(w)
    identifiers = [upload(w, bid=bid, finish=False)[1] for _ in range(5)]
    for uid in identifiers:
        expired(uid)
    ordered = sql(
        "SELECT id FROM marathon.photo_upload_sessions WHERE upload_batch_id=%s "
        "ORDER BY expires_at,id",
        (bid,),
    )
    for start in [0, 2, 4]:
        for (uid,) in ordered[start : start + 2]:
            w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
            w["stub"].add_client_error(
                "list_parts",
                "NoSuchUpload",
                expected_params={**location(uid, True), "MaxParts": 1},
            )
        state = view(w, bid)
        assert all(item["status"] == "expired" for item in state["sessions"])
        remaining = sql(
            "SELECT count(*) FROM marathon.photo_upload_sessions WHERE "
            "upload_batch_id=%s AND provider_multipart_upload_id IS NOT NULL",
            (bid,),
        )[0][0]
        assert remaining == max(0, 5 - start - 2)
    assert seal(w, bid).json()["status"] == "failed"


def test_abort_interruption_retries_missing_provider_handle(cleanup_case, monkeypatch):
    w = cleanup_case
    bid, uid = upload(w, finish=False)
    expired(uid)
    handle = location(uid, True)
    from marathon_api.storage import S3Storage

    abort = S3Storage.abort_multipart
    w["stub"].add_response("abort_multipart_upload", {}, handle)
    w["stub"].add_client_error(
        "list_parts",
        "NoSuchUpload",
        expected_params={**handle, "MaxParts": 1},
    )

    def interrupted(storage, upload):
        abort(storage, upload)
        raise SystemExit("synthetic interruption")

    context = w["client"].app.state.context
    from marathon_api.auth import resolve_staff

    actor = resolve_staff(context.db, str(w["users"]["photo"]))
    pending: uploads.Pending = []
    with context.db.tenant(w["org"]) as session:
        row = session.get(uploads.PhotoUploadSession, uid)
        uploads._expire(session, row, pending)
    with monkeypatch.context() as patch:
        patch.setattr(S3Storage, "abort_multipart", interrupted)
        with pytest.raises(SystemExit):
            # Interrupted after the provider abort, before its acknowledgement commits.
            uploads._settle_aborts(context, actor, w["org"], w["event"], pending)
    # Provider success was not acknowledged by the transaction.
    w["stub"].add_client_error("abort_multipart_upload", "NoSuchUpload", expected_params=handle)
    assert seal(w, bid).json()["status"] == "failed"
    assert sql(
        "SELECT provider_multipart_upload_id FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [(None,)]


@pytest.mark.parametrize(
    "actor,event_name", [("second", "event"), ("foreign", "foreign_event"), ("photo", "other")]
)
def test_seal_is_uploader_tenant_and_event_scoped(cleanup_case, actor, event_name):
    w = cleanup_case
    bid, _ = upload(w)
    response = call(w, "POST", f"upload-batches/{bid}/complete", actor=actor, event=w[event_name])
    assert response.status_code in {403, 404}
    assert view(w, bid)["status"] == "uploading"


def test_concurrent_sealing_and_validation_converges(cleanup_case):
    w = cleanup_case
    bid, uid = upload(w)
    stored(w, uid, image_bytes())
    with ThreadPoolExecutor(max_workers=2) as pool:
        sealed = pool.submit(seal, w, bid)
        validated = pool.submit(w["worker"].process, message(w, uid))
        assert sealed.result(timeout=20).status_code == 202
        assert validated.result(timeout=20).state == "completed"
    finish_jobs(w)
    assert view(w, bid)["status"] == "completed"
    assert view(w, bid)["originalCount"] == 1


def test_rejected_cleanup_is_conditional_bounded_and_repeated(cleanup_case):
    w = cleanup_case
    _, uid = reject(w)
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    result = sweep(w)
    assert (result.scanned, result.cleaned, result.pending) == (1, 1, 0)
    w["stub"].add_client_error("head_object", "NoSuchKey", expected_params=location(uid))
    assert sweep(w).cleaned == 1
    assert sql(
        "SELECT original_count FROM marathon.photo_upload_batches WHERE event_id=%s", (w["event"],)
    ) == [(0,)]


@pytest.mark.parametrize(
    "operation,error",
    [
        ("head_object", "SlowDown"),
        ("delete_object", "SlowDown"),
        ("delete_object", "PreconditionFailed"),
    ],
)
def test_rejected_provider_failure_can_retry_without_unconditional_delete(
    cleanup_case, operation, error
):
    w = cleanup_case
    _, uid = reject(w)
    params = location(uid)
    if operation == "delete_object":
        params = {**params, "IfMatch": head(w, uid)}
    w["stub"].add_client_error(operation, error, expected_params=params)
    assert sweep(w).pending == 1
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    assert sweep(w).cleaned == 1


def test_interrupted_rejected_deletion_recovers_from_missing_object(cleanup_case, monkeypatch):
    w = cleanup_case
    _, uid = reject(w)
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    delete = S3OriginalStore.delete

    def interrupted(store, key, **kwargs):
        delete(store, key, **kwargs)
        raise SystemExit("synthetic interruption")

    with monkeypatch.context() as patch:
        patch.setattr(S3OriginalStore, "delete", interrupted)
        with pytest.raises(SystemExit):
            sweep(w)
    w["stub"].add_client_error("head_object", "404", expected_params=location(uid))
    assert sweep(w).cleaned == 1


def test_concurrent_rejected_sweeps_skip_locked_receipts(cleanup_case, monkeypatch):
    w = cleanup_case
    _, uid = reject(w)
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    entered, release = Event(), Event()
    original = S3OriginalStore.head_etag

    def hold(store, key):
        entered.set()
        assert release.wait(10)
        return original(store, key)

    monkeypatch.setattr(S3OriginalStore, "head_etag", hold)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(sweep, w)
        try:
            assert entered.wait(10)
            assert pool.submit(sweep, w).result(timeout=10).pending == 1
        finally:
            release.set()
        assert first.result(timeout=10).cleaned == 1


@pytest.mark.parametrize("other_event", [False, True])
def test_referenced_original_is_preserved_even_in_another_event(cleanup_case, other_event):
    w = cleanup_case
    bid, uid = upload(w)
    photo_batch, photo_event = bid, w["event"]
    if other_event:
        photo_batch, photo_event = uuid4(), w["other"]
        sql(
            "INSERT INTO "
            "marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id) "
            "VALUES (%s,%s,%s,%s)",
            (photo_batch, w["org"], photo_event, w["members"]["photo"]),
        )
    # A legacy photograph already references the object before rejection commits.
    sql(
        "INSERT INTO "
        "marathon.photos(organization_id,event_id,upload_batch_id,original_object_key,"
        "original_sha256,byte_size,mime_type,width_px,height_px) "
        "VALUES (%s,%s,%s,%s,%s,1,'image/jpeg',1,1)",
        (w["org"], photo_event, photo_batch, location(uid)["Key"], uuid4().bytes * 2),
    )
    stored(w, uid, b"invalid")
    assert w["worker"].process(message(w, uid)).state == "completed"
    result = sweep(w)
    assert (result.protected, result.cleaned, result.pending) == (1, 0, 0)
    assert sql("SELECT count(*) FROM marathon.photos WHERE organization_id=%s", (w["org"],)) == [
        (1,)
    ]


def test_sweep_never_selects_accepted_originals_or_cross_scope(cleanup_case):
    w = cleanup_case
    _, accepted = upload(w)
    stored(w, accepted, image_bytes())
    assert w["worker"].process(message(w, accepted)).state == "completed"
    _, rejected = reject(w)
    assert sweep(w, organization=w["foreign"]).scanned == 0
    assert sweep(w, event=w["other"]).scanned == 0
    assert sweep(w, organization=w["foreign"], event=w["foreign_event"]).scanned == 0
    tag = head(w, rejected)
    w["stub"].add_response("delete_object", {}, {**location(rejected), "IfMatch": tag})
    assert sweep(w).scanned == 1
    assert sql("SELECT count(*) FROM marathon.photos WHERE event_id=%s", (w["event"],)) == [(1,)]


def test_sweep_pagination_budget_and_retry_cursor(cleanup_case):
    w = cleanup_case
    for _ in range(3):
        reject(w)
    assert sweep(w, has_budget=lambda: False).scanned == 0
    for _ in range(2):
        w["stub"].add_client_error(
            "head_object",
            "NoSuchKey",
            expected_params={"Bucket": "synthetic-originals", "Key": ANY},
        )
    first = sweep(w, limit=2)
    assert first.scanned == first.cleaned == 2
    w["stub"].add_client_error(
        "head_object", "NoSuchKey", expected_params={"Bucket": "synthetic-originals", "Key": ANY}
    )
    second = sweep(w, limit=2, after=first.cursor)
    assert second.scanned == second.cleaned == 1 and second.cursor > first.cursor
    assert sweep(w, after=second.cursor).scanned == 0


def test_recovery_entrypoint_opt_in_uses_independent_cleanup_cursor(cleanup_case, monkeypatch):
    from marathon_api.worker import lambda_handler

    w = cleanup_case
    _, uid = reject(w)
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    monkeypatch.setattr(
        lambda_handler, "_runtime", lambda: (w["worker"], w["queue"], "local:test", None, "")
    )
    result = recovery_handler(
        dict(organization_id=w["org"], event_id=w["event"], cleanup_rejected=True, cleanup_limit=1)
    )
    assert result["cleanup"]["cleaned"] == 1
    assert result["cleanup"]["cursor"] == str(message(w, uid).job_id)


def test_existing_schema_blocks_worker_expiry_and_durable_rejected_cleanup(cleanup_case):
    w = cleanup_case
    _, uid = reject(w)
    with w["database"].tenant(w["org"]) as session:
        for column in ["expires_at", "provider_multipart_upload_id"]:
            assert not session.scalar(
                text(
                    "SELECT "
                    "has_column_privilege(current_user,'marathon.photo_upload_sessions',:column,'SELECT')"
                ),
                {"column": column},
            )
        with pytest.raises(DBAPIError):
            session.execute(
                text(
                    "UPDATE marathon.photo_validation_jobs SET "
                    "cleanup_status='pending' WHERE id=:id"
                ),
                {"id": message(w, uid).job_id},
            )
    for table in ["photo_upload_batches", "photo_upload_sessions"]:
        with w["database"].tenant(w["org"]) as session:
            assert not session.scalar(
                text("SELECT has_any_column_privilege(current_user,:table,'UPDATE')"),
                {"table": "marathon." + table},
            )


@pytest.mark.parametrize("limit", [0, 101, True, "1"])
def test_sweep_rejects_invalid_budgets_before_database_use(limit):
    with pytest.raises(ValueError, match="invalid_cleanup_limit"):
        sweep_rejected(None, None, organization=uuid4(), event=uuid4(), limit=limit)


def test_cleanup_contract_preserves_history_and_matches_live_seal():
    docs = Path(__file__).resolve().parents[3] / "docs/api"
    generator = runpy.run_path(str(docs / "update_p3_010_contract.py"))
    spec = yaml.safe_load((docs / "marathon_photo_openapi_v0_8.yaml").read_text())
    assert spec == generator["build"]()
    OAS30Validator.check_schema(spec)
    operation = spec["paths"]["/organizer/events/{eventId}/upload-batches/{batchId}/complete"][
        "post"
    ]
    assert operation["x-runtime-status"] == "implemented"
    assert operation["responses"]["202"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/UploadBatchView"
    }
    app = FastAPI()
    app.include_router(uploads.router)
    assert (
        "requestBody"
        not in app.openapi()["paths"]["/events/{event_id}/upload-batches/{batch_id}/complete"][
            "post"
        ]
    )


def test_large_event_sweep_materializes_only_a_page(cleanup_case):
    w = cleanup_case
    # 30,000 persisted synthetic receipts, across 15 capacity-bounded batches.
    sql(
        """INSERT INTO marathon.photo_upload_batches
        (organization_id,event_id,uploader_membership_id)
        SELECT %s,%s,%s FROM generate_series(1,15)""",
        (w["org"], w["event"], w["members"]["photo"]),
    )
    sql(
        """INSERT INTO marathon.photo_upload_sessions
        (organization_id,event_id,upload_batch_id,object_key,status,expires_at,completed_at)
        SELECT b.organization_id,b.event_id,b.id,
          'originals/'||b.organization_id||'/'||b.event_id||'/'||
          replace(gen_random_uuid()::text,'-','')||'.bin',
          'completed',now()+interval '24 hours',now()
        FROM marathon.photo_upload_batches b CROSS JOIN generate_series(1,2000)
        WHERE b.organization_id=%s AND b.event_id=%s""",
        (w["org"], w["event"]),
    )
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(w["org"]),))
        conn.execute(
            """INSERT INTO marathon.photo_validation_jobs
            (organization_id,event_id,upload_session_id,status,rejection_code)
            SELECT organization_id,event_id,id,'rejected','invalid_image'
            FROM marathon.photo_upload_sessions WHERE organization_id=%s AND event_id=%s""",
            (w["org"], w["event"]),
        )
    assert sql(
        "SELECT count(*) FROM marathon.photo_validation_jobs WHERE event_id=%s", (w["event"],)
    ) == [(30000,)]
    for _ in range(3):
        w["stub"].add_client_error(
            "head_object",
            "NoSuchKey",
            expected_params={"Bucket": "synthetic-originals", "Key": ANY},
        )
    result = sweep(w, limit=3)
    assert result.scanned == result.cleaned == 3
    assert result.pending == 0
    # The durable queue is also page bounded across this 30,000-receipt event.
    from marathon_api.worker.upload_cleanup import recover_uploads

    for _ in range(3):
        w["stub"].add_client_error(
            "head_object",
            "NoSuchKey",
            expected_params={"Bucket": "synthetic-originals", "Key": ANY},
        )
    durable = recover_uploads(
        w["database"],
        w["worker"].stores,
        lambda org, event: None,
        organization=w["org"],
        event=w["event"],
        limit=3,
    )
    assert durable.claimed == durable.completed == 3
    assert sql(
        "SELECT count(*) FROM marathon.upload_cleanup_jobs "
        "WHERE organization_id=%s AND status='pending'",
        (w["org"],),
    ) == [(29997,)]


@pytest.mark.parametrize("expired_first", [False, True])
def test_inflight_part_confirmation_retains_terminal_receipt_for_retry(cleanup_case, expired_first):
    w = cleanup_case
    bid, uid = upload(w, finish=False)
    if expired_first:
        expired(uid)
    handle = location(uid, True)
    w["stub"].add_response("abort_multipart_upload", {}, handle)
    w["stub"].add_response("list_parts", {"Parts": [{"PartNumber": 1}]}, {**handle, "MaxParts": 1})
    if expired_first:
        state = view(w, bid)["sessions"][0]["status"]
    else:
        state = call(w, "POST", f"uploads/{uid}/abort").json()["status"]
    assert state == ("expired" if expired_first else "aborted")
    assert sql(
        "SELECT provider_multipart_upload_id IS NOT NULL "
        "FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [(True,)]
    w["stub"].add_client_error("abort_multipart_upload", "NoSuchUpload", expected_params=handle)
    assert view(w, bid)["sessions"][0]["status"] == state
    assert sql(
        "SELECT provider_multipart_upload_id FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [(None,)]


def _pending_for(w, uid):
    context = w["client"].app.state.context
    from marathon_api.auth import resolve_staff

    actor = resolve_staff(context.db, str(w["users"]["photo"]))
    pending: uploads.Pending = []
    with context.db.tenant(w["org"]) as session:
        uploads._expire(session, session.get(uploads.PhotoUploadSession, uid), pending)
    return context, actor, pending


def _stub_abort(w, uid):
    handle = location(uid, True)
    w["stub"].add_response("abort_multipart_upload", {}, handle)
    w["stub"].add_client_error(
        "list_parts", "NoSuchUpload", expected_params={**handle, "MaxParts": 1}
    )


def _upload_logs(caplog):
    return [r.getMessage() for r in caplog.records if r.name == uploads.__name__]


def _handle_kept(uid):
    return sql(
        "SELECT provider_multipart_upload_id IS NOT NULL FROM marathon.photo_upload_sessions "
        "WHERE id=%s",
        (uid,),
    )[0][0]


def test_upload_slots_never_take_owner_admin_write_slots(cleanup_case):
    from contextlib import ExitStack

    from fastapi import HTTPException

    db = cleanup_case["client"].app.state.context.db
    org = cleanup_case["org"]
    with ExitStack() as uploads_held:
        for _ in range(2):
            uploads_held.enter_context(db.upload_admission(org))
        with pytest.raises(HTTPException) as busy:
            uploads_held.enter_context(db.upload_admission(org))
        assert busy.value.status_code == 503
        # Owner/admin writes (revocation, closing the window) still get both slots.
        with db.mutation_admission(org), db.mutation_admission(org):
            pass
    with db.upload_admission(org):
        pass  # Released slots are reusable.


def test_revoked_uploader_cannot_acknowledge_abort(cleanup_case, caplog):
    w = cleanup_case
    _, uid = upload(w, finish=False)
    expired(uid)
    context, actor, pending = _pending_for(w, uid)
    _stub_abort(w, uid)
    sql(
        "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
        (w["members"]["photo"],),
    )
    caplog.set_level("WARNING", logger=uploads.__name__)
    uploads._settle_aborts(context, actor, w["org"], w["event"], pending)
    assert _handle_kept(uid)  # The acknowledgement transaction rechecks authority.
    assert _upload_logs(caplog) == ["upload_abort_acknowledgement_deferred"]
    assert uploads._settling == set()


def test_acknowledgement_is_noop_after_worker_cleared_handle(cleanup_case, caplog):
    w = cleanup_case
    _, uid = upload(w, finish=False)
    expired(uid)
    context, actor, pending = _pending_for(w, uid)
    _stub_abort(w, uid)
    sql(
        "UPDATE marathon.photo_upload_sessions SET provider_multipart_upload_id=NULL WHERE id=%s",
        (uid,),
    )
    caplog.set_level("WARNING", logger=uploads.__name__)
    uploads._settle_aborts(context, actor, w["org"], w["event"], pending)
    assert not _handle_kept(uid)
    assert _upload_logs(caplog) == []


def test_cleanup_provider_calls_run_after_locks_and_slots_are_released(cleanup_case, monkeypatch):
    w = cleanup_case
    bid, uid = upload(w, finish=False)
    expired(uid)
    context = w["client"].app.state.context
    from marathon_api.storage import S3Storage

    abort = S3Storage.abort_multipart
    seen = []

    def checked(storage, handle):
        # No upload slot is held, and revocation could take its row lock right now.
        slots = dict(context.db._uploads)
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            for table, column, value in [
                ("organizations", "id", w["org"]),
                ("organization_memberships", "id", w["members"]["photo"]),
                ("event_staff_assignments", "membership_id", w["members"]["photo"]),
                ("events", "id", w["event"]),
            ]:
                conn.execute(
                    f"SELECT 1 FROM marathon.{table} WHERE {column}=%s FOR UPDATE NOWAIT",
                    (value,),
                )
            conn.rollback()
        # A parallel read for the same organization skips settling instead of
        # repeating provider calls.
        calls = []
        monkeypatch.setattr(S3Storage, "abort_multipart", lambda *a: calls.append(a))
        uploads._settle_aborts(context, None, w["org"], w["event"], [(uid, handle)])
        monkeypatch.setattr(S3Storage, "abort_multipart", checked)
        seen.append((slots, calls, set(uploads._settling)))
        abort(storage, handle)

    monkeypatch.setattr(S3Storage, "abort_multipart", checked)
    _stub_abort(w, uid)
    assert view(w, bid)["sessions"][0]["status"] == "expired"
    assert seen == [({}, [], {w["org"]})]
    assert not _handle_kept(uid)
    assert uploads._settling == set()


class _RecordingStorage:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def abort_multipart(self, handle):
        self.calls.append(handle.upload_id)
        if self.fail:
            raise RuntimeError("synthetic provider failure with handle detail")


def _fake_pending(count):
    from types import SimpleNamespace

    return [(uuid4(), SimpleNamespace(upload_id=f"synthetic-{n}")) for n in range(count)]


def _no_ack(*_args, **_kwargs):
    raise RuntimeError("synthetic acknowledgement failure")


def test_settle_skips_when_process_settle_slots_are_full(monkeypatch):
    storage = _RecordingStorage()
    monkeypatch.setattr(uploads, "_storage", lambda *a: storage)
    monkeypatch.setattr(
        uploads, "_settling", {uuid4() for _ in range(uploads.MAX_CONCURRENT_SETTLES)}
    )
    held = set(uploads._settling)
    uploads._settle_aborts(None, None, uuid4(), uuid4(), _fake_pending(1))
    assert storage.calls == []  # A third organization skips; a later read retries.
    assert uploads._settling == held


def test_settle_aborts_at_most_max_settle_per_request(monkeypatch, caplog):
    storage = _RecordingStorage()
    monkeypatch.setattr(uploads, "_storage", lambda *a: storage)
    monkeypatch.setattr(uploads, "_transaction", _no_ack)
    pending = _fake_pending(uploads.MAX_SETTLE_PER_REQUEST + 1)
    caplog.set_level("WARNING", logger=uploads.__name__)
    uploads._settle_aborts(None, None, uuid4(), uuid4(), pending)
    assert storage.calls == [h.upload_id for _, h in pending[: uploads.MAX_SETTLE_PER_REQUEST]]
    assert pending[-1][1].upload_id not in storage.calls  # The sixth handle is kept.
    assert _upload_logs(caplog) == ["upload_abort_acknowledgement_deferred"]
    assert uploads._settling == set()


def test_settle_gate_released_when_settling_raises(monkeypatch):
    def boom(*_args):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(uploads, "_settle_held", boom)
    org = uuid4()
    with pytest.raises(RuntimeError):
        uploads._settle_aborts(None, None, org, uuid4(), _fake_pending(1))
    assert uploads._settling == set()


def test_provider_construction_failure_keeps_handles_silently(monkeypatch, caplog):
    def broken(*_args):
        raise RuntimeError("synthetic provider construction failure")

    monkeypatch.setattr(uploads, "_storage", broken)
    caplog.set_level("WARNING", logger=uploads.__name__)
    uploads._settle_aborts(None, None, uuid4(), uuid4(), _fake_pending(2))
    assert _upload_logs(caplog) == []
    assert uploads._settling == set()


def test_failed_abort_logs_fixed_event_and_type_only(monkeypatch, caplog):
    storage = _RecordingStorage(fail=True)
    monkeypatch.setattr(uploads, "_storage", lambda *a: storage)
    monkeypatch.setattr(uploads, "_transaction", _no_ack)
    caplog.set_level("WARNING", logger=uploads.__name__)
    uploads._settle_aborts(None, None, uuid4(), uuid4(), _fake_pending(2))
    assert len(storage.calls) == 2  # One failure does not stop the remaining handles.
    assert _upload_logs(caplog) == ["upload_abort_deferred error_type=RuntimeError"] * 2
    assert all("synthetic" not in r.getMessage() for r in caplog.records)
