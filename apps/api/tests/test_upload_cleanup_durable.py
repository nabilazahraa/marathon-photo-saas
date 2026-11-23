"""0013 durable cleanup regressions using real RLS PostgreSQL and offline providers."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_validation import image_bytes
from test_upload_cleanup import cleanup_case as _cleanup_case  # noqa: F401
from test_upload_cleanup import expired, finish_jobs, head, reject, seal
from test_upload_workflow import PART, PARTS, call, location, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import message, stored, upload
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import uploads
from marathon_api.storage import S3Storage
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.upload_cleanup import recover_uploads


@pytest.fixture
def durable(request):
    return request.getfixturevalue("_cleanup_case")


def recover(w, **kwargs):
    return recover_uploads(
        w["database"],
        w["worker"].stores,
        lambda org, event: S3Storage(
            "synthetic-originals", "synthetic-previews", org, event, client=w["stub"].client
        ),
        organization=kwargs.pop("organization", w["org"]),
        event=kwargs.pop("event", w["event"]),
        **kwargs,
    )


def state(uid):
    return sql(
        "SELECT status,attempt_count,abort_confirmed_at IS NOT NULL,lease_token IS NOT NULL "
        "FROM marathon.upload_cleanup_jobs WHERE upload_session_id=%s",
        (uid,),
    )[0]


def due(uid, *, lease=False):
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET next_attempt_at=now()-interval '1 second', "
        "abort_confirmed_at=CASE WHEN abort_confirmed_at IS NOT NULL "
        "THEN now()-interval '16 minutes' END "
        + (",lease_expires_at=now()-interval '1 second' " if lease else "")
        + "WHERE upload_session_id=%s",
        (uid,),
    )


def abort(w, uid, *, missing=False):
    if missing:
        w["stub"].add_client_error(
            "abort_multipart_upload", "NoSuchUpload", expected_params=location(uid, True)
        )
    else:
        w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
        w["stub"].add_response("list_parts", {"Parts": []}, {**location(uid, True), "MaxParts": 1})


def absent(w, uid):
    w["stub"].add_client_error("head_object", "NoSuchKey", expected_params=location(uid))


@pytest.mark.parametrize("lost_completion", [False, True])
def test_automatic_expiry_abort_quiesce_and_object_ack(durable, lost_completion):
    w = durable
    bid, uid = upload(w, finish=False)
    expired(uid)
    # The same persisted live receipt represents an S3 completion whose response/DB
    # commit was lost. Neither completed objects nor multipart listings are enumerated.
    abort(w, uid, missing=lost_completion)
    first = recover(w)
    assert (first.expired, first.claimed, first.pending) == (1, 1, 1)
    assert state(uid) == ("pending", 0, True, False)
    assert sql(
        "SELECT status,provider_multipart_upload_id FROM marathon.photo_upload_sessions "
        "WHERE id=%s",
        (uid,),
    ) == [("expired", None)]
    assert recover(w).claimed == 0  # persisted settling delay, even on duplicate delivery
    due(uid)
    if lost_completion:
        tag = head(w, uid)
        w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    else:
        absent(w, uid)
    assert recover(w).completed == 1
    assert state(uid) == ("completed", 1, True, False)
    assert recover(w).claimed == 0
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]


@pytest.mark.parametrize(
    "operation", ["abort_multipart_upload", "list_parts", "head_object", "delete_object"]
)
def test_provider_failures_preserve_intent_and_retry(durable, operation):
    w = durable
    if operation in {"head_object", "delete_object"}:
        _, uid = reject(w)
        if operation == "delete_object":
            head(w, uid)
        params = {
            **location(uid),
            **({"IfMatch": '"synthetic-etag"'} if operation == "delete_object" else {}),
        }
    else:
        _, uid = upload(w, finish=False)
        expired(uid)
        if operation == "list_parts":
            w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
        params = {**location(uid, True), **({"MaxParts": 1} if operation == "list_parts" else {})}
    w["stub"].add_client_error(operation, "ServiceUnavailable", expected_params=params)
    assert recover(w).pending == 1
    assert state(uid) == ("pending", 1, False, False)
    assert recover(w).claimed == 0
    due(uid)
    if operation in {"head_object", "delete_object"}:
        absent(w, uid)
        assert recover(w).completed == 1
    else:
        abort(w, uid)
        assert recover(w).pending == 1 and state(uid)[2]


def test_inflight_parts_are_not_acknowledged(durable):
    w = durable
    _, uid = upload(w, finish=False)
    expired(uid)
    w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
    w["stub"].add_response(
        "list_parts", {"Parts": [{"PartNumber": 1}]}, {**location(uid, True), "MaxParts": 1}
    )
    assert recover(w).pending == 1
    assert state(uid) == ("pending", 1, False, False)
    assert sql(
        "SELECT provider_multipart_upload_id IS NOT NULL FROM "
        "marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [(True,)]


def test_rejected_ack_ambiguous_delete_is_recoverable(durable, monkeypatch):
    w = durable
    _, uid = reject(w)
    tag = head(w, uid)
    w["stub"].add_response("delete_object", {}, {**location(uid), "IfMatch": tag})
    original = S3OriginalStore.delete

    def interrupted(store, key, *, etag):
        original(store, key, etag=etag)
        raise TimeoutError("synthetic acknowledgement loss")

    monkeypatch.setattr(S3OriginalStore, "delete", interrupted)
    assert recover(w).pending == 1
    assert state(uid)[:2] == ("pending", 1)
    due(uid)
    absent(w, uid)
    assert recover(w).completed == 1
    assert recover(w).claimed == 0


def test_cleanup_leases_fence_concurrent_and_expired_tokens(durable):
    w = durable
    _, uid = reject(w)
    old = uuid4()
    with w["database"].tenant(w["org"]) as session:
        jid = session.scalar(
            text("SELECT job_id FROM marathon.claim_upload_cleanup(:event,:token)"),
            {"event": w["event"], "token": old},
        )
    assert recover(w).claimed == 0
    due(uid, lease=True)
    absent(w, uid)
    assert recover(w).completed == 1
    with w["database"].tenant(w["org"]) as session:
        assert not session.scalar(
            text("SELECT marathon.finish_upload_cleanup(:event,:job,:token,'retry')"),
            dict(event=w["event"], job=jid, token=old),
        )
    assert state(uid)[0] == "completed"


def test_retry_exhaustion_and_explicit_recovery(durable):
    w = durable
    _, uid = reject(w)
    for i in range(5):
        w["stub"].add_client_error("head_object", "RequestTimeout", expected_params=location(uid))
        assert recover(w).pending == 1
        assert state(uid)[1] == i + 1
        due(uid)
    assert state(uid)[0] == "dead_letter"
    assert recover(w).claimed == 0
    jid = sql("SELECT id FROM marathon.upload_cleanup_jobs WHERE upload_session_id=%s", (uid,))[0][
        0
    ]
    with w["database"].tenant(w["org"]) as session:
        assert session.scalar(
            text("SELECT marathon.retry_upload_cleanup(:event,:id)"), dict(event=w["event"], id=jid)
        )
    absent(w, uid)
    assert recover(w).completed == 1


def test_durable_rejected_cleanup_is_idempotent_and_bounded(durable):
    w = durable
    ids = [reject(w)[1] for _ in range(3)]
    assert recover(w, has_budget=lambda: False).claimed == 0
    # Stubs are metadata-only; order comes from the due index.
    order = sql(
        "SELECT upload_session_id FROM marathon.upload_cleanup_jobs WHERE "
        "organization_id=%s ORDER BY next_attempt_at,id",
        (w["org"],),
    )
    for (uid,) in order:
        absent(w, str(uid))
    assert recover(w, limit=2).completed == 2
    assert recover(w, limit=2).completed == 1
    assert recover(w).claimed == 0
    assert all(state(uid)[0] == "completed" for uid in ids)


def test_unattended_batch_reconciliation_and_accepted_preservation(durable):
    w = durable
    bid, uid = upload(w)
    assert seal(w, bid).json()["status"] == "processing"
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert recover(w).claimed == 0  # validation accepted originals have no intent
    assert sql("SELECT status FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        ("processing",)
    ]
    finish_jobs(w)
    sql(
        "UPDATE marathon.upload_batch_cleanup_state SET reconcile_after=now() "
        "WHERE upload_batch_id=%s",
        (bid,),
    )
    assert recover(w).claimed == 0
    assert sql(
        "SELECT status,original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)
    ) == [("completed", 1)]


def test_abandoned_unsealed_batch_is_sealed_without_polling(durable):
    w = durable
    bid, uid = upload(w, finish=False)
    expired(uid)
    sql(
        "UPDATE marathon.photo_upload_batches SET created_at=now()-interval '25 hours' WHERE id=%s",
        (bid,),
    )
    sql(
        "UPDATE marathon.upload_batch_cleanup_state SET reconcile_after=now() "
        "WHERE upload_batch_id=%s",
        (bid,),
    )
    abort(w, uid)
    assert recover(w).expired == 1
    assert sql(
        "SELECT status,original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)
    ) == [("failed", 0)]


@pytest.mark.parametrize("foreign", ["event", "tenant"])
def test_expiration_and_claims_cannot_cross_scope(durable, foreign):
    w = durable
    _, uid = upload(w, finish=False)
    expired(uid)
    if foreign == "event":
        assert recover(w, event=w["other"]).expired == 0
    else:
        assert recover(w, organization=w["foreign"], event=w["foreign_event"]).expired == 0
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("initiated",)
    ]
    with pytest.raises(DBAPIError):
        recover(w, organization=w["foreign"])
    assert state_or_none(uid) == []


def state_or_none(uid):
    return sql("SELECT id FROM marathon.upload_cleanup_jobs WHERE upload_session_id=%s", (uid,))


@pytest.mark.parametrize("other_event", [False, True])
def test_existing_photo_references_protect_abandoned_objects(durable, other_event):
    w = durable
    bid, uid = upload(w, finish=False)
    event = w["other"] if other_event else w["event"]
    if other_event:
        bid = uuid4()
        sql(
            "INSERT INTO "
            "marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id) "
            "VALUES(%s,%s,%s,%s)",
            (bid, w["org"], event, w["members"]["photo"]),
        )
    sql(
        "INSERT INTO "
        "marathon.photos(organization_id,event_id,upload_batch_id,original_obje"
        "ct_key,original_sha256,byte_size,mime_type,width_px,height_px) "
        "VALUES(%s,%s,%s,%s,%s,1,'image/jpeg',1,1)",
        (w["org"], event, bid, location(uid)["Key"], uuid4().bytes * 2),
    )
    expired(uid)
    abort(w, uid)
    assert recover(w).protected == 1
    assert state(uid)[0] == "protected"
    assert recover(w).claimed == 0


def test_concurrent_cleanup_delivery_claims_once(durable, monkeypatch):
    w = durable
    _, uid = reject(w)
    absent(w, uid)
    entered, release = Event(), Event()
    original = S3OriginalStore.head_etag

    def hold(store, key):
        entered.set()
        assert release.wait(10)
        return original(store, key)

    monkeypatch.setattr(S3OriginalStore, "head_etag", hold)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(recover, w)
        try:
            assert entered.wait(10)
            assert pool.submit(recover, w).result(10).claimed == 0
        finally:
            release.set()
        assert first.result(10).completed == 1


def test_expiry_wins_completion_and_terminal_identity_cannot_resume(durable):
    w = durable
    bid, uid = upload(w, finish=False)
    expired(uid)
    abort(w, uid)
    assert recover(w).expired == 1
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 409
    replay = call(
        w,
        "POST",
        f"upload-batches/{bid}/sessions",
        body={"uploadId": uid, "sourceFilename": "synthetic.jpg"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == uid
    assert replay.json()["status"] == "expired"
    assert (
        call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": 1, **PART}).status_code == 409
    )
    with pytest.raises(psycopg.Error):
        sql(
            "UPDATE marathon.photo_upload_sessions SET "
            "status='completed',completed_at=now() WHERE id=%s",
            (uid,),
        )
    assert sql(
        "SELECT status,completed_at,provider_multipart_upload_id "
        "FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [("expired", None, None)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    ) == [(0,)]
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]
    assert state(uid) == ("pending", 0, True, False)


def test_startup_detects_missing_cleanup_interface_and_unsafe_grants(durable):
    w = durable
    w["database"].verify_cleanup()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("GRANT SELECT ON marathon.upload_cleanup_jobs TO marathon_worker_role")
        try:
            # Make the grant visible to the independent startup connection.
            conn.commit()
            with pytest.raises(RuntimeError, match="cleanup security"):
                w["database"].verify_cleanup()
        finally:
            conn.execute("REVOKE SELECT ON marathon.upload_cleanup_jobs FROM marathon_worker_role")
            conn.commit()
    w["database"].verify_cleanup()


def test_scheduled_entrypoint_uses_persisted_scoped_work(durable, monkeypatch):
    from marathon_api.worker import lambda_handler, upload_cleanup
    from marathon_api.worker.reconcile import cleanup_handler

    w = durable
    _, uid = upload(w, finish=False)
    expired(uid)
    abort(w, uid)
    monkeypatch.setattr(
        lambda_handler, "_runtime", lambda: (w["worker"], w["queue"], "local:test", None, "")
    )
    monkeypatch.setattr(
        upload_cleanup,
        "cleanup_adapters",
        lambda: (
            w["worker"].stores,
            lambda org, event: S3Storage(
                "synthetic-originals", "synthetic-previews", org, event, client=w["stub"].client
            ),
        ),
    )
    result = cleanup_handler(dict(organization_id=w["org"], event_id=w["event"]))
    assert result["uploads"]["expired"] == 1
    assert result["uploads"]["pending"] == 1
    assert "object_key" not in str(result) and "provider_handle" not in str(result)


def test_completion_holding_batch_lock_wins_over_sweeper(durable, monkeypatch):
    from test_upload_workflow import completion

    w = durable
    bid, uid = upload(w, finish=False)
    expired(uid)
    expires_at = sql("SELECT expires_at FROM marathon.photo_upload_sessions WHERE id=%s", (uid,))[
        0
    ][0]
    # Completion observes a live receipt at its expiry check. PostgreSQL's clock
    # stays real, so the sweeper sees a due receipt regardless of setup duration.
    monkeypatch.setattr(uploads, "_now", lambda session: expires_at - timedelta(seconds=1))
    entered, release = Event(), Event()
    original = S3Storage.complete_multipart

    def hold(store, *args, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(store, *args, **kwargs)

    monkeypatch.setattr(S3Storage, "complete_multipart", hold)
    with ThreadPoolExecutor(max_workers=2) as pool:
        completing = pool.submit(completion, w, uid)
        try:
            assert entered.wait(10)
            assert sql(
                "SELECT status,expires_at<=clock_timestamp() "
                "FROM marathon.photo_upload_sessions WHERE id=%s",
                (uid,),
            ) == [("initiated", True)]
            # Verify the real batch lock, not just arrival at the provider barrier.
            with pytest.raises(psycopg.errors.LockNotAvailable):
                sql(
                    "SELECT id FROM marathon.photo_upload_batches WHERE id=%s FOR UPDATE NOWAIT",
                    (bid,),
                )
            swept = pool.submit(recover, w).result(10)
            assert (swept.expired, swept.claimed) == (0, 0)
            assert state_or_none(uid) == []
        finally:
            release.set()
        assert completing.result(10).status_code == 200
    assert recover(w).claimed == 0
    assert sql(
        "SELECT status,completed_at IS NOT NULL FROM marathon.photo_upload_sessions WHERE id=%s",
        (uid,),
    ) == [("completed", True)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    ) == [(1,)]
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]
    assert state_or_none(uid) == []


def test_tombstone_blocks_new_original_reference_after_cleanup(durable):
    w = durable
    bid, uid = upload(w, finish=False)
    expired(uid)
    abort(w, uid)
    assert recover(w).expired == 1
    # Even a privileged legacy writer without tenant context cannot resurrect a key.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        sql(
            """INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,
          original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
          VALUES(%s,%s,%s,%s,%s,1,'image/jpeg',1,1)""",
            (w["org"], w["other"], bid, location(uid)["Key"], uuid4().bytes * 2),
        )


def test_legacy_cross_tenant_reference_is_protected_without_exposure(durable):
    w = durable
    bid, uid = upload(w, finish=False)
    foreign_batch = uuid4()
    # Simulate an already-stored malformed legacy reference. The new guard denies
    # creation of this reference, so seed it with an owned admin transaction only.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        member = conn.execute(
            "SELECT id FROM marathon.organization_memberships WHERE organization_id=%s LIMIT 1",
            (w["foreign"],),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO marathon.photo_upload_batches(id,organization_id,event"
            "_id,uploader_membership_id) VALUES(%s,%s,%s,%s)",
            (foreign_batch, w["foreign"], w["foreign_event"], member),
        )
        conn.execute("ALTER TABLE marathon.photos DISABLE TRIGGER original_reference_guard")
        conn.execute(
            """INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,
          original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
          VALUES(%s,%s,%s,%s,%s,1,'image/jpeg',1,1)""",
            (
                w["foreign"],
                w["foreign_event"],
                foreign_batch,
                location(uid)["Key"],
                uuid4().bytes * 2,
            ),
        )
        conn.execute("ALTER TABLE marathon.photos ENABLE TRIGGER original_reference_guard")
    expired(uid)
    abort(w, uid)
    assert recover(w).protected == 1
    with w["database"].tenant(w["org"]) as session:
        assert not session.scalar(
            text("SELECT EXISTS(SELECT 1 FROM marathon.photos WHERE organization_id=:org)"),
            {"org": w["foreign"]},
        )
    assert sql(
        "SELECT count(*) FROM marathon.photos WHERE organization_id=%s", (w["foreign"],)
    ) == [(1,)]


@pytest.mark.parametrize(
    "change,restore",
    [
        (
            "GRANT EXECUTE ON FUNCTION marathon.claim_upload_cleanup(uuid,uuid) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION marathon.claim_upload_cleanup(uuid,uuid) FROM PUBLIC",
        ),
        (
            "ALTER TABLE marathon.upload_cleanup_jobs NO FORCE ROW LEVEL SECURITY",
            "ALTER TABLE marathon.upload_cleanup_jobs FORCE ROW LEVEL SECURITY",
        ),
        (
            "ALTER TABLE marathon.photo_upload_sessions DISABLE TRIGGER upload_cleanup_intent",
            "ALTER TABLE marathon.photo_upload_sessions ENABLE TRIGGER upload_cleanup_intent",
        ),
    ],
)
def test_cleanup_startup_fails_closed_on_security_drift(durable, change, restore):
    w = durable
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(change)
        conn.commit()
        try:
            with pytest.raises(RuntimeError, match="cleanup security"):
                w["database"].verify_cleanup()
        finally:
            conn.execute(restore)
            conn.commit()
    w["database"].verify_cleanup()


def test_exhausted_interrupted_lease_moves_to_dead_letter(durable):
    w = durable
    _, uid = reject(w)
    token = uuid4()
    with w["database"].tenant(w["org"]) as session:
        session.execute(
            text("SELECT job_id FROM marathon.claim_upload_cleanup(:event,:token)"),
            {"event": w["event"], "token": token},
        )
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET attempt_count=5 WHERE upload_session_id=%s", (uid,)
    )
    due(uid, lease=True)
    assert recover(w).claimed == 0
    assert state(uid) == ("dead_letter", 5, False, False)


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "SERIALIZABLE"])
def test_reference_and_cleanup_guards_reject_stale_snapshot_isolation(durable, isolation):
    w = durable
    bid, uid = reject(w)
    token = uuid4()
    with w["database"].tenant(w["org"]) as session:
        job = session.scalar(
            text("SELECT job_id FROM marathon.claim_upload_cleanup(:event,:token)"),
            {"event": w["event"], "token": token},
        )
    statements = [
        (
            "SELECT marathon.upload_original_referenced(:event,:upload)",
            {"event": w["event"], "upload": uid},
        ),
        (
            "SELECT * FROM marathon.lock_upload_cleanup(:event,:job,:token)",
            {"event": w["event"], "job": job, "token": token},
        ),
        (
            """INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,
           original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
           VALUES(:org,:event,:batch,:key,:digest,1,'image/jpeg',1,1)""",
            {
                "org": w["org"],
                "event": w["event"],
                "batch": bid,
                "key": f"originals/{w['org']}/{w['event']}/{uuid4().hex}.bin",
                "digest": uuid4().bytes * 2,
            },
        ),
    ]
    for statement, parameters in statements:
        with w["database"].worker.connect().execution_options(isolation_level=isolation) as conn:
            with conn.begin():
                conn.execute(
                    text("SELECT set_config('marathon.organization_id',:org,true)"),
                    {"org": str(w["org"])},
                )
                with pytest.raises(DBAPIError) as failed:
                    conn.execute(text(statement), parameters)
                assert failed.value.orig.sqlstate == "42501"
                assert "cleanup isolation denied" in str(failed.value.orig)
                conn.rollback()
    w["database"].verify_cleanup()
    assert sql("SELECT count(*) FROM marathon.photos WHERE organization_id=%s", (w["org"],)) == [
        (0,)
    ]
