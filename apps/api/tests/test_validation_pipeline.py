"""P3-007 complete -> durable intent -> queue -> worker, on real restricted LOGINs."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_validation import image_bytes
from test_upload_workflow import (
    PARTS,
    SHA,
    batch,
    call,
    completion,
    location,
    metadata,
    sql,
    window,
)
from test_upload_workflow import (
    workflow as _workflow,  # noqa: F401
)
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.lambda_handler import batch_handler
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.publication import Publisher
from marathon_api.worker.queue import LocalQueue, QueueError
from marathon_api.worker.reconcile import recovery_handler


@pytest.fixture
def pipeline_case(request):
    w = request.getfixturevalue("_workflow")
    db = request.getfixturevalue("_worker_database")
    queue = LocalQueue(environment="test")
    app = w["client"].app
    app.state.context = replace(app.state.context, queue=queue)

    class Noop:
        def prepare(self, job):
            return lambda session: None

    worker = PipelineWorker(
        db,
        {"preview": Noop(), "bib_ocr": Noop()},
        queue,
        lambda org, event: S3OriginalStore(w["stub"].client, "synthetic-originals", org, event),
    )
    w.update(queue=queue, worker=worker, database=db)
    window(w)
    yield w
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        # Sessions/job publication cascade is retained; remove dependent photos before
        # the existing P3-006 fixture deletes its batches. No existing test is removed.
        conn.execute(
            "DELETE FROM marathon.photo_validation_jobs WHERE organization_id=ANY(%s::uuid[])",
            ([w["org"], w["foreign"]],),
        )
        for table in ("photo_processing_jobs", "photo_usage_events", "photos"):
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id=ANY(%s::uuid[])",
                ([w["org"], w["foreign"]],),
            )


def upload(w, *, filename="synthetic.jpg", bid=None, finish=True, actor="photo"):
    bid = bid or batch(w, actor)
    uid = str(uuid4())
    w["stub"].add_response(
        "create_multipart_upload",
        {"UploadId": uuid4().hex},
        {
            "Bucket": "synthetic-originals",
            "Key": ANY,
            "ContentType": "application/octet-stream",
            "ServerSideEncryption": "AES256",
            "ChecksumAlgorithm": "SHA256",
        },
    )
    response = call(
        w,
        "POST",
        f"upload-batches/{bid}/sessions",
        actor=actor,
        body={"uploadId": uid, "sourceFilename": filename},
    )
    assert response.status_code == 201, response.text
    if not finish:
        return bid, uid
    response = completion(w, uid, actor=actor)
    assert response.status_code == 200, response.text
    assert response.json()["validationStatus"] == "pending"
    return bid, uid


def stored(w, uid, data):
    tag = '"' + hashlib.md5(data, usedforsecurity=False).hexdigest() + '"'
    w["stub"].add_response(
        "get_object",
        {"Body": StreamingBody(BytesIO(data), len(data)), "ContentLength": len(data), "ETag": tag},
        location(uid),
    )
    return tag


def consume(w, *, limit=1):
    event = w["queue"].receive(limit=limit)
    assert event["Records"]
    response = batch_handler(event, w["worker"], w["queue"], source_arn="local:test")
    w["queue"].settle(event, response)
    return response, event


def test_validation_pipeline_accepts_atomically_and_replays(pipeline_case):
    w = pipeline_case
    bid, uid = upload(w)
    stored(w, uid, image_bytes())
    response, event = consume(w)
    assert response == {"batchItemFailures": []}
    result = call(w, "GET", f"uploads/{uid}")
    assert result.status_code == 200
    assert result.json()["validationStatus"] == "accepted", result.text
    assert result.json()["photoId"]
    assert len(w["queue"].messages) == 2
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_processing_jobs WHERE event_id=%s", (w["event"],)
    ) == [(2,)]
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).json() == result.json()
    assert batch_handler(event, w["worker"], w["queue"], source_arn="local:test") == {
        "batchItemFailures": []
    }
    assert len(w["queue"].messages) == 2
    assert location(uid)["Key"] not in result.text


def message(w, uid, *, cleanup=False):
    field = "cleanup_job_id" if cleanup else "id"
    identifier = sql(
        f"SELECT {field} FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    )[0][0]
    return ProcessingMessage(organization_id=w["org"], event_id=w["event"], job_id=identifier)


def result(w, uid):
    return call(w, "GET", f"uploads/{uid}").json()


def job_state(w, uid):
    return sql(
        "SELECT "
        "status,rejection_code,attempt_count,cleanup_status,cleanup_attempt_count,"
        "cleanup_error_code "
        "FROM marathon.photo_validation_jobs WHERE upload_session_id=%s",
        (uid,),
    )[0]


def exhaust(uid):
    """SQS receives are not attempts: spend the budget before a DLQ delivery exhausts it."""
    sql(
        "UPDATE marathon.photo_validation_jobs SET attempt_count=max_attempts "
        "WHERE upload_session_id=%s",
        (uid,),
    )


def due(uid, *, cleanup=False, lease=False):
    column = (
        ("cleanup_lease_expires_at" if lease else "cleanup_next_attempt_at")
        if cleanup
        else ("lease_expires_at" if lease else "next_attempt_at")
    )
    sql(
        f"UPDATE marathon.photo_validation_jobs SET {column}=clock_timestamp()-interval '1 second' "
        "WHERE upload_session_id=%s",
        (uid,),
    )


def duplicates(w):
    bid, first = upload(w)
    stored(w, first, image_bytes())
    assert w["worker"].process(message(w, first)).state == "completed"
    _, second = upload(w, bid=bid)
    tag = stored(w, second, image_bytes())
    assert w["worker"].process(message(w, second)).state == "completed"
    assert result(w, second)["validationStatus"] == "duplicate"
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]
    return first, second, tag


def test_validation_pipeline_duplicate_cleanup_is_conditional_and_idempotent(pipeline_case):
    w = pipeline_case
    first, second, tag = duplicates(w)
    w["stub"].add_response("delete_object", {}, {**location(second), "IfMatch": tag})
    assert w["worker"].process(message(w, second, cleanup=True)).state == "completed"
    assert w["worker"].process(message(w, second, cleanup=True)).state == "completed"
    assert job_state(w, second)[3] == "completed"
    assert sql("SELECT count(*) FROM marathon.photos WHERE event_id=%s", (w["event"],)) == [(1,)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]
    assert result(w, first)["validationStatus"] == "accepted"


@pytest.mark.parametrize(
    "data,code",
    [
        (b"corrupt", "invalid_image"),
        (image_bytes(format="PNG"), "unsupported_format"),
        (b"", "invalid_image"),
        (image_bytes()[:-20], "invalid_image"),
    ],
)
def test_validation_pipeline_persists_permanent_rejections(pipeline_case, data, code):
    w = pipeline_case
    bid, uid = upload(w)
    stored(w, uid, data)
    assert consume(w)[0] == {"batchItemFailures": []}
    view = result(w, uid)
    assert (view["validationStatus"], view["validationErrorCode"], view["photoId"]) == (
        "rejected",
        code,
        None,
    )
    assert job_state(w, uid)[2] == 1
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]
    for table in ["photos", "photo_usage_events", "photo_processing_jobs"]:
        assert sql(f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (w["event"],)) == [
            (0,)
        ]
    assert w["worker"].process(message(w, uid)).state == "completed"


@pytest.mark.parametrize("resource", ["user", "organization", "membership", "assignment", "role"])
def test_validation_pipeline_revoked_authority_rejects_before_storage(pipeline_case, resource):
    w = pipeline_case
    _, uid = upload(w)
    statements = {
        "user": (
            "UPDATE marathon.app_users SET status='disabled' WHERE id=%s",
            w["users"]["photo"],
        ),
        "organization": (
            "UPDATE marathon.organizations SET status='suspended' WHERE id=%s",
            w["org"],
        ),
        "membership": (
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            w["members"]["photo"],
        ),
        "assignment": (
            "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
            w["members"]["photo"],
        ),
        "role": (
            "UPDATE marathon.event_staff_assignments SET event_role='editor' WHERE "
            "membership_id=%s",
            w["members"]["photo"],
        ),
    }
    statement, value = statements[resource]
    sql(statement, (value,))
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert job_state(w, uid)[:2] == ("rejected", "authority_revoked")
    assert call(w, "GET", f"uploads/{uid}").status_code in {401, 403, 404}


def test_validation_pipeline_revocation_during_read_prevents_acceptance(pipeline_case, monkeypatch):
    w = pipeline_case
    _, uid = upload(w)
    stored(w, uid, image_bytes())
    read = S3OriginalStore.read

    def revoked(store, key, **kwargs):
        value = read(store, key, **kwargs)
        sql(
            "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
            (w["members"]["photo"],),
        )
        return value

    monkeypatch.setattr(S3OriginalStore, "read", revoked)
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert job_state(w, uid)[:2] == ("rejected", "authority_revoked")
    assert sql("SELECT count(*) FROM marathon.photos WHERE event_id=%s", (w["event"],)) == [(0,)]


def test_validation_pipeline_s3_read_failure_is_bounded_and_recovers(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    w["stub"].add_client_error("get_object", "SlowDown", expected_params=location(uid))
    msg = message(w, uid)
    assert w["worker"].process(msg).state == "retry"
    assert job_state(w, uid)[0:3] == ("queued", None, 1)
    assert w["worker"].process(msg).state == "retry"
    assert job_state(w, uid)[2] == 1
    due(uid)
    stored(w, uid, image_bytes())
    assert w["worker"].process(msg).state == "completed"
    assert job_state(w, uid)[2] == 2


def test_validation_pipeline_final_attempt_is_dead_lettered(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    for attempt in range(5):
        w["stub"].add_client_error("get_object", "SlowDown", expected_params=location(uid))
        outcome = w["worker"].process(message(w, uid))
        assert outcome.state == ("dead_letter" if attempt == 4 else "retry")
        due(uid)
    assert job_state(w, uid)[:3] == ("dead_letter", "processing_failed", 5)
    assert result(w, uid)["validationStatus"] == "failed"
    assert w["worker"].process(message(w, uid)).state == "dead_letter"


def test_validation_pipeline_expired_lease_and_stale_owner(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    msg = message(w, uid)
    first = w["worker"].claim_validation(msg)
    assert first.token
    assert w["worker"].process(msg).state == "retry"
    due(uid, lease=True)
    stored(w, uid, image_bytes())
    assert w["worker"].process(msg).state == "completed"
    with w["database"].tenant(w["org"]) as session:
        assert w["worker"]._fence_validation(session, first) is None
    assert job_state(w, uid)[2] == 2


def test_validation_pipeline_database_failure_rolls_back_all_outputs(pipeline_case, monkeypatch):
    from marathon_api.worker import pipeline

    w = pipeline_case
    bid, uid = upload(w)
    accept = pipeline.accept_original

    def fail(session, *args):
        value = accept(session, *args)
        session.execute(text("SELECT 1/0"))
        return value

    stored(w, uid, image_bytes())
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "accept_original", fail)
        assert w["worker"].process(message(w, uid)).state == "retry"
    for table in ["photos", "photo_usage_events", "photo_processing_jobs"]:
        assert sql(f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (w["event"],)) == [
            (0,)
        ]
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]
    due(uid)
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"


def test_validation_pipeline_concurrent_completion_creates_one_intent(pipeline_case):
    w = pipeline_case
    _, uid = upload(w, finish=False)
    metadata(w, uid, missing=True)
    w["stub"].add_response(
        "complete_multipart_upload",
        {},
        {
            **location(uid, True),
            "MultipartUpload": {
                "Parts": [{"PartNumber": 1, "ETag": "a" * 32, "ChecksumSHA256": SHA}]
            },
        },
    )
    metadata(w, uid, size=100)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda _: call(w, "POST", f"uploads/{uid}/complete", body=PARTS), range(2))
        )
    assert all(r.status_code == 200 for r in responses)
    assert responses[0].json() == responses[1].json()
    assert sql(
        "SELECT count(*) FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    ) == [(1,)]
    assert len(w["queue"].messages) == 1


def test_validation_pipeline_concurrent_delivery_accepts_once(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    stored(w, uid, image_bytes())
    msg = message(w, uid)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: w["worker"].process(msg), range(2)))
    # Two terminal deliveries may each encounter the other's publication lease.
    # Durable acceptance and convergence on replay are the contract, not which
    # delivery happens to acknowledge first.
    assert all(o.state in {"retry", "completed"} for o in outcomes)
    assert job_state(w, uid)[:3] == ("accepted", None, 1)
    assert w["worker"].process(msg).state == "completed"
    for table, count in [("photos", 1), ("photo_usage_events", 1), ("photo_processing_jobs", 2)]:
        assert sql(f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (w["event"],)) == [
            (count,)
        ]
    assert len(w["queue"].messages) == 3  # Original delivery plus two canonical jobs.


def test_validation_pipeline_cleanup_failure_and_retry(pipeline_case):
    w = pipeline_case
    _, uid, tag = duplicates(w)
    params = {**location(uid), "IfMatch": tag}
    w["stub"].add_client_error("delete_object", "SlowDown", expected_params=params)
    assert w["worker"].process(message(w, uid, cleanup=True)).state == "retry"
    assert job_state(w, uid)[3:] == ("pending", 1, "cleanup_failed")
    due(uid, cleanup=True)
    w["stub"].add_response("delete_object", {}, params)
    assert w["worker"].process(message(w, uid, cleanup=True)).state == "completed"
    assert job_state(w, uid)[3:] == ("completed", 2, None)


def test_validation_pipeline_replaced_duplicate_is_not_deleted(pipeline_case):
    w = pipeline_case
    _, uid, tag = duplicates(w)
    w["stub"].add_client_error(
        "delete_object", "PreconditionFailed", expected_params={**location(uid), "IfMatch": tag}
    )
    assert w["worker"].process(message(w, uid, cleanup=True)).state == "dead_letter"
    assert job_state(w, uid)[3:] == ("dead_letter", 1, "object_changed")
    assert result(w, uid)["validationStatus"] == "duplicate"


def test_validation_pipeline_interrupted_cleanup_recovers_without_rereading(
    pipeline_case, monkeypatch
):
    w = pipeline_case
    _, uid, tag = duplicates(w)
    params = {**location(uid), "IfMatch": tag}
    w["stub"].add_response("delete_object", {}, params)
    delete = S3OriginalStore.delete

    def interrupted(store, key, **kwargs):
        delete(store, key, **kwargs)
        raise SystemExit("synthetic interruption")

    with monkeypatch.context() as patch:
        patch.setattr(S3OriginalStore, "delete", interrupted)
        with pytest.raises(SystemExit):
            w["worker"].process(message(w, uid, cleanup=True))
    assert job_state(w, uid)[3] == "running"
    due(uid, cleanup=True, lease=True)
    w["stub"].add_client_error("delete_object", "NoSuchKey", expected_params=params)
    assert w["worker"].process(message(w, uid, cleanup=True)).state == "completed"
    assert job_state(w, uid)[3:] == ("completed", 2, None)


def test_validation_pipeline_publication_failure_recovers_via_entrypoint(
    pipeline_case, monkeypatch
):
    from marathon_api.worker import lambda_handler

    w = pipeline_case

    class InitiallyUnavailable(LocalQueue):
        def __init__(self):
            super().__init__(environment="test")
            self.first = True

        def send(self, msg):
            if self.first:
                self.first = False
                # This independently connected query sees the completed transaction.
                assert sql(
                    "SELECT status FROM marathon.photo_validation_jobs WHERE id=%s", (msg.job_id,)
                ) == [("queued",)]
                raise QueueError()
            super().send(msg)

    queue = InitiallyUnavailable()
    w["queue"] = queue
    context = w["client"].app.state.context
    w["client"].app.state.context = replace(context, queue=queue)
    w["worker"].publisher = Publisher(w["database"], queue)
    _, uid = upload(w)
    assert queue.messages == []
    sql(
        "UPDATE marathon.job_publications SET "
        "next_attempt_at=clock_timestamp()-interval '1 second' WHERE id=%s",
        (message(w, uid).job_id,),
    )
    monkeypatch.setattr(
        lambda_handler, "_runtime", lambda: (w["worker"], queue, "local:test", None, "")
    )
    outcome = recovery_handler({"organization_id": str(w["org"]), "event_id": str(w["event"])})
    assert (outcome["scanned"], outcome["published"], outcome["pending"]) == (1, 1, 0)
    stored(w, uid, image_bytes())
    assert consume(w)[0] == {"batchItemFailures": []}
    assert result(w, uid)["validationStatus"] == "accepted"


def test_validation_pipeline_tenant_event_and_view_isolation(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    msg = message(w, uid)
    for changed in [
        {"organization_id": w["foreign"]},
        {"event_id": w["other"]},
        {"job_id": uuid4()},
    ]:
        assert w["worker"].process(msg.model_copy(update=changed)).state == "retry"
    assert job_state(w, uid)[2] == 0
    with w["database"].tenant(w["foreign"]) as session:
        assert session.scalar(text("SELECT count(*) FROM marathon.photo_validation_jobs")) == 0
        assert session.scalar(text("SELECT count(*) FROM marathon.job_publications")) == 0
    with w["database"].worker.connect() as connection, connection.begin():
        assert connection.scalar(text("SELECT count(*) FROM marathon.photo_validation_jobs")) == 0
        assert connection.scalar(text("SELECT count(*) FROM marathon.job_publications")) == 0
    stored(w, uid, image_bytes())
    assert w["worker"].process(msg).state == "completed"
    assert call(w, "GET", f"uploads/{uid}", actor="second").status_code in {403, 404}
    assert call(
        w, "GET", f"uploads/{uid}", actor="foreign", event=w["foreign_event"]
    ).status_code in {403, 404}
    assert w["worker"].reconcile_dead_letter(msg).state == "completed"
    assert job_state(w, uid)[0] == "accepted"


def test_validation_pipeline_downstream_send_failure_never_loses_acceptance(pipeline_case):
    w = pipeline_case
    bid, uid = upload(w)

    class FailingOnce(LocalQueue):
        def __init__(self):
            super().__init__(environment="test")
            self.first = True

        def send(self, msg):
            if self.first:
                self.first = False
                raise QueueError()
            super().send(msg)

    queue = FailingOnce()
    w["worker"].publisher = Publisher(w["database"], queue)
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "retry"
    assert job_state(w, uid)[0] == "accepted"
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]
    assert w["worker"].process(message(w, uid)).state == "retry"
    sql(
        "UPDATE marathon.job_publications SET "
        "next_attempt_at=clock_timestamp()-interval '1 second' WHERE "
        "organization_id=%s AND purpose='processing'",
        (w["org"],),
    )
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert len(queue.messages) == 2
    assert job_state(w, uid)[2] == 1
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]


def test_validation_pipeline_pins_completion_etag_and_rejects_replacement(pipeline_case):
    w = pipeline_case
    _, uid = upload(w, finish=False)
    metadata(w, uid, missing=True)
    w["stub"].add_response(
        "complete_multipart_upload",
        {},
        {
            **location(uid, True),
            "MultipartUpload": {
                "Parts": [{"PartNumber": 1, "ETag": "a" * 32, "ChecksumSHA256": SHA}]
            },
        },
    )
    tag = '"expected-tag"'
    metadata(w, uid, size=100, etag=tag)
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 200
    w["stub"].add_client_error(
        "get_object", "PreconditionFailed", expected_params={**location(uid), "IfMatch": tag}
    )
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert job_state(w, uid)[:2] == ("rejected", "object_changed")


def test_validation_pipeline_concurrent_duplicate_files_accept_one(pipeline_case):
    w = pipeline_case
    _, first = upload(w)
    _, second = upload(w)
    data = image_bytes()
    tag = '"synthetic-tag"'
    for _ in range(2):
        w["stub"].add_response(
            "get_object",
            {
                "Body": StreamingBody(BytesIO(data), len(data)),
                "ContentLength": len(data),
                "ETag": tag,
            },
            {"Bucket": "synthetic-originals", "Key": ANY},
        )
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(w["worker"].process, [message(w, first), message(w, second)]))
    assert all(o.state == "completed" for o in outcomes)
    assert sorted([job_state(w, first)[0], job_state(w, second)[0]]) == ["accepted", "duplicate"]
    for table, count in [("photos", 1), ("photo_usage_events", 1), ("photo_processing_jobs", 2)]:
        assert sql(f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (w["event"],)) == [
            (count,)
        ]


def test_validation_pipeline_revocation_after_acceptance_keeps_terminal_state(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    stored(w, uid, image_bytes())
    msg = message(w, uid)
    assert w["worker"].process(msg).state == "completed"
    sql(
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
        (w["members"]["photo"],),
    )
    assert w["worker"].process(msg).state == "completed"
    assert job_state(w, uid)[0] == "accepted"
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]


def test_validation_pipeline_cleanup_guard_blocks_referencing_rejected_object(pipeline_case):
    w = pipeline_case
    first, uid, _ = duplicates(w)
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(w["org"]),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,"
                "original_object_key,original_sha256,byte_size,mime_type,width_px,height_px) "
                "SELECT "
                "organization_id,event_id,upload_batch_id,object_key,%s,1,'image/jpeg',1,1 "
                "FROM marathon.photo_upload_sessions WHERE id=%s",
                (uuid4().bytes * 2, uid),
            )
    # Completed receipt identities cannot be changed by the app or worker.
    with w["database"].tenant(w["org"]) as session:
        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE marathon.photo_validation_jobs SET status='queued' WHERE id=:id"),
                {"id": message(w, first).job_id},
            )


def test_validation_pipeline_publication_ack_crash_recovers_fenced_send(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    msg = message(w, uid)
    sql(
        "UPDATE marathon.job_publications SET "
        "status='pending',next_attempt_at=clock_timestamp()-interval '1 "
        "second' WHERE id=%s",
        (msg.job_id,),
    )

    class Interrupted(LocalQueue):
        def send(self, message):
            super().send(message)
            raise SystemExit("synthetic interruption")

    queue = Interrupted(environment="test")
    with pytest.raises(SystemExit):
        Publisher(w["database"], queue).publish(msg)
    assert sql("SELECT status FROM marathon.job_publications WHERE id=%s", (msg.job_id,)) == [
        ("publishing",)
    ]
    sql(
        "UPDATE marathon.job_publications SET "
        "lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
        (msg.job_id,),
    )
    recovered = LocalQueue(environment="test")
    assert (
        Publisher(w["database"], recovered)
        .recover(organization=w["org"], event=w["event"])
        .published
        == 1
    )
    stored(w, uid, image_bytes())
    assert w["worker"].process(msg).state == "completed"
    assert w["worker"].process(msg).state == "completed"
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(1,)]


def test_validation_pipeline_overlapping_publications_both_retry_then_converge(pipeline_case):
    w = pipeline_case
    bid, uid = upload(w)
    msg = message(w, uid)
    first_send, second_send, release_second = Event(), Event(), Event()

    class OverlappingQueue(LocalQueue):
        first_id = None

        def send(self, message):
            if self.first_id is None:
                self.first_id = message.job_id
                first_send.set()
                assert second_send.wait(10), "second publisher did not claim its job"
            else:
                assert message.job_id != self.first_id
                second_send.set()
                assert release_second.wait(10), "first delivery did not finish"
            super().send(message)

    queue = OverlappingQueue(environment="test")
    w["worker"].publisher = Publisher(w["database"], queue)
    stored(w, uid, image_bytes())
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(w["worker"].process, msg)
        try:
            assert first_send.wait(10), "first publisher did not claim its job"
            assert job_state(w, uid)[:3] == ("accepted", None, 1)
            second = pool.submit(w["worker"].process, msg)
            assert first.result(timeout=10).state == "retry"
        finally:
            release_second.set()
        assert second.result(timeout=10).state == "retry"
    # Both individual sends committed, despite neither delivery acknowledging.
    # Replay requires no second image read and creates no duplicate send/usage/job.
    assert w["worker"].process(msg).state == "completed"
    assert len(queue.messages) == 2
    assert len({ProcessingMessage.model_validate_json(m.body).job_id for m in queue.messages}) == 2
    assert job_state(w, uid)[:3] == ("accepted", None, 1)
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]
    for table, count in [("photos", 1), ("photo_usage_events", 1), ("photo_processing_jobs", 2)]:
        assert sql(f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (w["event"],)) == [
            (count,)
        ]


def test_dlq_delivery_leaves_budgeted_validation_for_replay(pipeline_case):
    w = pipeline_case
    _, uid = upload(w)
    msg = message(w, uid)
    assert w["worker"].reconcile_dead_letter(msg).state == "completed"
    assert job_state(w, uid)[:3] == ("queued", None, 0)
    exhaust(uid)
    assert w["worker"].reconcile_dead_letter(msg).state == "completed"
    assert job_state(w, uid)[:2] == ("dead_letter", "transport_exhausted")


@pytest.mark.parametrize("publication", ["dead_letter", "spent"])
def test_dlq_exhausts_budgeted_validation_when_publication_cannot_replay(
    pipeline_case, publication
):
    """Review F2: never strand a budgeted job whose durable publication is exhausted."""
    w = pipeline_case
    _, uid = upload(w)
    msg = message(w, uid)
    sql(
        "UPDATE marathon.job_publications SET "
        + ("status='dead_letter'" if publication == "dead_letter" else "attempt_count=5")
        + " WHERE id=%s",
        (msg.job_id,),
    )
    assert job_state(w, uid)[2] == 0
    assert w["worker"].reconcile_dead_letter(msg).state == "completed"
    assert job_state(w, uid)[:2] == ("dead_letter", "transport_exhausted")


@pytest.mark.parametrize("actor", ["owner", "admin"])
def test_validation_pipeline_accepts_owner_admin_upload(pipeline_case, actor):
    # P4-009: 0031 lets lock_validation_scope accept an owner or admin uploader with no
    # event assignment; the photo is attributed to that membership's batch.
    w = pipeline_case
    bid, uid = upload(w, actor=actor)
    stored(w, uid, image_bytes())
    assert consume(w)[0] == {"batchItemFailures": []}
    result = call(w, "GET", f"uploads/{uid}", actor=actor)
    assert result.json()["validationStatus"] == "accepted", result.text
    assert sql(
        "SELECT b.uploader_membership_id FROM marathon.photos p JOIN "
        "marathon.photo_upload_batches b ON b.id=p.upload_batch_id WHERE p.id=%s",
        (result.json()["photoId"],),
    ) == [(w["members"][actor],)]
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (1,)
    ]


@pytest.mark.parametrize("change", ["billing", "viewer", "photographer", "revoked"])
def test_validation_pipeline_rejects_demoted_owner_admin_upload(pipeline_case, change):
    # A demoted admin (including to an unassigned photographer) or a revoked membership
    # loses the upload before the original is read.
    w = pipeline_case
    _, uid = upload(w, actor="admin")
    statement = (
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s"
        if change == "revoked"
        else "UPDATE marathon.organization_memberships SET role=%s WHERE id=%s"
    )
    params = (w["members"]["admin"],) if change == "revoked" else (change, w["members"]["admin"])
    sql(statement, params)
    assert w["worker"].process(message(w, uid)).state == "completed"
    assert job_state(w, uid)[:2] == ("rejected", "authority_revoked")
