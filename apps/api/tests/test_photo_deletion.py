"""P3-021 photo deletion on restricted LOGINs, real RLS and synthetic S3/DetectText.

Covers authorization, hidden access paths, idempotent audited tombstones, usage
retention, single platform reversal, purge (completion, partial failure, retry,
dead-letter, in-flight previews, late variants) and tenant/event isolation.
"""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from botocore.exceptions import ClientError
from test_bib_ocr import evidence, process, results, runner, sql
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_previews import endpoint, jpeg
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import expire
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.storage import Namespace, S3Storage, generate_key
from marathon_api.worker.acceptance import CompletedOriginal, accept_original
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.photo_purge import purge_all_deleted_photos, purge_deleted_photos
from marathon_api.worker.reconcile import RecoveryScope
from marathon_api.worker.validation import validate_original

ORIGINALS, PREVIEWS = "synthetic-originals", "synthetic-previews"


def _etag(data):
    return '"' + hashlib.md5(data, usedforsecurity=False).hexdigest() + '"'


@pytest.fixture
def deletion_case(request):
    w = request.getfixturevalue("_ocr_case")
    sdk = w["sdk"]
    sdk.deletes, sdk.delete_failures = [], set()

    def head_object(*, Bucket, Key):
        data = sdk.objects.get((Bucket, Key))
        if data is None:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return dict(ContentLength=len(data), ETag=_etag(data))

    def delete_object(*, Bucket, Key, IfMatch=None):
        if Key in sdk.delete_failures or "*" in sdk.delete_failures:
            raise RuntimeError("synthetic-private-S3-diagnostics")
        data = sdk.objects.get((Bucket, Key))
        if Bucket == ORIGINALS:
            assert IfMatch is not None  # IAM requires conditional original deletes
            if data is not None and IfMatch != _etag(data):
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "DeleteObject")
        else:
            assert IfMatch is None and Key.startswith(("previews/", "thumbnails/"))
        sdk.deletes.append((Bucket, Key))
        sdk.objects.pop((Bucket, Key), None)
        return {}

    sdk.head_object, sdk.delete_object = head_object, delete_object
    platform = uuid4()
    sql(
        "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES (%s,%s,%s)",
        (platform, str(platform), uuid4().hex + "@example.invalid"),
    )
    sql("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (platform,))
    w["users"]["platform"] = platform
    yield w
    orgs = ([w["org"], w["foreign"]],)
    sql("DELETE FROM marathon.platform_audit_events WHERE organization_id=ANY(%s::uuid[])", orgs)
    sql("DELETE FROM marathon.photo_deletions WHERE organization_id=ANY(%s::uuid[])", orgs)
    # The sweep test accepts a photo in the foreign tenant; the shared fixtures only
    # clean the primary tenant's photo rows.
    for table in (
        "photo_variants",
        "photo_processing_jobs",
        "job_publications",
        "photo_usage_events",
        "photos",
    ):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["foreign"],))
    sql("DELETE FROM marathon.platform_admins WHERE user_id=%s", (platform,))


def originals(w):
    return lambda org, event: S3OriginalStore(w["sdk"], ORIGINALS, org, event)


def variants(w):
    return lambda org, event: S3Storage(ORIGINALS, PREVIEWS, org, event, client=w["sdk"])


def purge(w, *, event=None, org=None):
    return purge_deleted_photos(
        w["db"],
        originals(w),
        variants(w),
        organization=org or w["org"],
        event=event or w["event"],
    )


def delete(w, photo=None, actor="owner", event=None):
    return call(w, "DELETE", f"photos/{photo or w['photo']}", actor=actor, event=event)


def bulk(w, photos, actor="owner"):
    return call(
        w, "POST", "photos/deletions", actor=actor, body={"photoIds": [str(p) for p in photos]}
    )


def reverse(w, photo=None, actor="platform", body=None):
    return w["client"].post(
        f"/v1/admin/photos/{photo or w['photo']}/usage-reversal",
        headers={"Authorization": f"Bearer {actor}"},
        json=body if body is not None else {"reason": "billing_error"},
    )


def tombstone(w, photo=None):
    rows = sql(
        """SELECT source,deleted_by_user_id,purge_status,attempt_count,last_error_code,
        purged_at IS NOT NULL FROM marathon.photo_deletions WHERE photo_id=%s""",
        (photo or w["photo"],),
    )
    return rows[0] if rows else None


def audits(w, photo=None):
    return sql(
        "SELECT action,safe_metadata FROM marathon.audit_events WHERE resource_id=%s "
        "AND action LIKE 'photo.deleted'",
        (photo or w["photo"],),
    )


def platform_audits(w, photo=None):
    return sql(
        "SELECT action,safe_metadata FROM marathon.platform_audit_events WHERE resource_id=%s "
        "ORDER BY action",
        (photo or w["photo"],),
    )


def usage(w, photo=None):
    return sorted(
        sql(
            "SELECT usage_kind,photo_delta FROM marathon.photo_usage_events WHERE photo_id=%s",
            (photo or w["photo"],),
        )
    )


def due(w, photo=None):
    sql(
        "UPDATE marathon.photo_deletions SET next_attempt_at=clock_timestamp()-interval '1 s' "
        "WHERE photo_id=%s",
        (photo or w["photo"],),
    )


def stored_keys(w):
    return {k for (_, k) in w["sdk"].objects}


def another_photo(w):
    batch = sql("SELECT upload_batch_id FROM marathon.photos WHERE id=%s", (w["photo"],))[0][0]
    source = jpeg((900 + uuid4().int % 50, 600))
    key = generate_key(w["org"], w["event"], Namespace.ORIGINALS)
    with w["db"].tenant(w["org"]) as session:
        accepted = accept_original(
            session,
            CompletedOriginal(
                w["org"], w["event"], batch, w["members"]["photo"], key, "synthetic.jpg"
            ),
            validate_original(source, event_timezone=ZoneInfo("UTC")),
        )
    w["sdk"].objects[(ORIGINALS, key)] = source
    return accepted.photo_id, accepted.jobs[0], key


def publish(w, photo=None):
    response = call(
        w,
        "PATCH",
        f"photos/{photo or w['photo']}",
        body={"publicationStatus": "published"},
        actor="owner",
    )
    return response.status_code


def library_ids(w):
    return {item["id"] for item in call(w, "GET", "photos", actor="owner").json()["items"]}


def test_organizer_deletion_hides_everywhere_keeps_usage_and_is_idempotent(deletion_case):
    w = deletion_case
    runner(w)
    assert w["worker"].process(w["message"]).state == "completed"
    assert process(w).state == "completed"
    assert publish(w) == 204
    match, _, _, bib, _ = results(w)[0]
    assert str(w["photo"]) in library_ids(w)
    assert endpoint(w).status_code == 200
    assert call(w, "GET", "matches", actor="owner").json()["items"]
    before_usage = usage(w)

    response = delete(w)
    assert response.status_code == 204 and response.content == b""
    assert str(w["photo"]) not in library_ids(w)
    for kind in ("thumbnail", "watermarked_preview"):
        assert endpoint(w, kind).status_code == 404
    assert publish(w) == 404
    assert all(
        i["photoId"] != str(w["photo"])
        for i in call(w, "GET", "matches", actor="owner").json()["items"]
    )
    assert call(w, "GET", f"detected-bibs/{bib}", actor="owner").status_code == 404
    assert call(w, "GET", f"matches/{match}/history", actor="owner").status_code == 404
    assert call(w, "GET", "pipeline-progress", actor="owner").status_code == 200
    assert usage(w) == before_usage == [("accepted_original", 1)]
    owner = w["users"]["owner"]
    assert tombstone(w) == ("organizer", owner, "pending", 0, None, False)
    assert audits(w) == [("photo.deleted", {"source": "organizer", "from": "published"})]
    # Irreversible and idempotent: a repeat succeeds without a second audit row,
    # and publishing again is impossible.
    assert delete(w).status_code == 204
    assert len(audits(w)) == 1
    assert publish(w) == 404
    # Admin members may delete too.
    other, _, _ = another_photo(w)
    assert delete(w, other, actor="admin").status_code == 204
    assert tombstone(w, other)[0] == "organizer"


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_photographers_and_other_members_cannot_delete(deletion_case, actor):
    w = deletion_case
    assert delete(w, actor=actor).status_code in {403, 404}
    assert bulk(w, [w["photo"]], actor=actor).status_code in {403, 404}
    assert tombstone(w) is None and audits(w) == []


def test_cross_event_unknown_and_invalid_requests_change_nothing(deletion_case):
    w = deletion_case
    assert delete(w, event=w["other"]).status_code == 404
    assert delete(w, uuid4()).status_code == 404
    assert call(w, "DELETE", "photos/not-a-uuid", actor="owner").status_code == 422
    assert bulk(w, [w["photo"], uuid4()]).status_code == 404  # atomic: nothing deleted
    assert bulk(w, [w["photo"], w["photo"]]).status_code == 422
    assert bulk(w, []).status_code == 422
    assert bulk(w, [uuid4() for _ in range(101)]).status_code == 422
    assert stranger_status(w) == 401
    assert tombstone(w) is None


def stranger_status(w):
    return delete(w, actor="stranger").status_code


def test_bulk_deletion_is_atomic_audited_and_idempotent(deletion_case):
    w = deletion_case
    second, _, _ = another_photo(w)
    assert bulk(w, [w["photo"], second]).status_code == 204
    assert tombstone(w)[0] == tombstone(w, second)[0] == "organizer"
    assert len(audits(w)) == len(audits(w, second)) == 1
    assert bulk(w, [second, w["photo"]]).status_code == 204
    assert len(audits(w)) == len(audits(w, second)) == 1


def test_concurrent_organizer_deletes_write_one_tombstone_and_audit(deletion_case):
    w = deletion_case
    with ThreadPoolExecutor(4) as pool:
        statuses = list(pool.map(lambda _: delete(w).status_code, range(4)))
    # Contended row locks are bounded (55P03 -> 503, retryable); none may conflict or fail.
    assert set(statuses) <= {204, 503} and 204 in statuses
    assert delete(w).status_code == 204
    assert len(audits(w)) == 1
    assert sql(
        "SELECT count(*) FROM marathon.photo_deletions WHERE photo_id=%s", (w["photo"],)
    ) == [(1,)]


def _as_app(statement, params, org):
    with psycopg.connect(os.environ["MARATHON_APP_DSN"].replace("+psycopg", "")) as conn:
        conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(org),))
        conn.execute(statement, params)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE marathon.photo_deletions SET purge_status='completed',purged_at=now() "
        "WHERE photo_id=%(photo)s",
        "DELETE FROM marathon.photo_deletions WHERE photo_id=%(photo)s",
        "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
        "deleted_by_user_id) VALUES (%(org)s,%(event)s,%(photo)s,'platform_admin',%(user)s)",
        "INSERT INTO marathon.photo_usage_events(organization_id,event_id,photo_id,usage_kind,"
        "photo_delta) VALUES (%(org)s,%(event)s,%(photo)s,'reversed_original',-1)",
        "DELETE FROM marathon.photos WHERE id=%(photo)s",
        "SELECT * FROM marathon.admin_reverse_photo_usage(%(user)s,%(photo)s,'billing_error')",
        "SELECT * FROM marathon.claim_photo_purge(%(event)s,gen_random_uuid())",
    ],
)
def test_api_login_cannot_tamper_with_deletion_or_usage(deletion_case, statement):
    w = deletion_case
    if "UPDATE" in statement or "DELETE FROM marathon.photo_deletions" in statement:
        assert delete(w).status_code == 204
    params = dict(org=w["org"], event=w["event"], photo=w["photo"], user=w["users"]["owner"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_app(statement, params, w["org"])


def test_api_login_cannot_tombstone_another_tenant(deletion_case):
    w = deletion_case
    params = dict(org=w["org"], event=w["event"], photo=w["photo"], user=w["users"]["owner"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _as_app(
            "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
            "deleted_by_user_id) VALUES (%(org)s,%(event)s,%(photo)s,'organizer',%(user)s)",
            params,
            w["foreign"],
        )


def test_worker_login_cannot_create_tombstones_or_reverse_usage(deletion_case):
    w = deletion_case
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    for statement in (
        "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
        "deleted_by_user_id) VALUES (:org,:event,:photo,'organizer',:user)",
        "SELECT * FROM marathon.admin_reverse_photo_usage(:user,:photo,'billing_error')",
        "INSERT INTO marathon.photo_usage_events(organization_id,event_id,photo_id,usage_kind,"
        "photo_delta) VALUES (:org,:event,:photo,'reversed_original',-1)",
    ):
        with pytest.raises(DBAPIError) as error, w["db"].tenant(w["org"]) as session:
            session.execute(
                text(statement),
                dict(org=w["org"], event=w["event"], photo=w["photo"], user=w["users"]["platform"]),
            )
        assert error.value.orig.sqlstate == "42501"


def test_platform_reversal_happens_once_and_requires_platform_admin(deletion_case):
    w = deletion_case
    assert reverse(w, actor="owner").status_code == 403
    assert reverse(w, actor="photo").status_code == 403
    assert usage(w) == [("accepted_original", 1)] and tombstone(w) is None
    first = reverse(w)
    assert first.status_code == 200, first.text
    assert first.json() == dict(
        photoId=str(w["photo"]),
        organizationId=str(w["org"]),
        eventId=str(w["event"]),
        reversed=True,
        deleted=True,
    )
    assert usage(w) == [("accepted_original", 1), ("reversed_original", -1)]
    assert tombstone(w)[:3] == ("platform_admin", w["users"]["platform"], "pending")
    assert [a for a, _ in platform_audits(w)] == ["photo.deleted", "photo.usage_reversed"]
    assert platform_audits(w)[1][1]["reason"] == "billing_error"
    again = reverse(w, body={"reason": "duplicate_upload"})
    assert again.status_code == 200 and again.json()["reversed"] is False
    assert again.json()["deleted"] is False
    assert usage(w) == [("accepted_original", 1), ("reversed_original", -1)]
    assert len(platform_audits(w)) == 2
    assert str(w["photo"]) not in library_ids(w)


def test_reversal_of_organizer_deleted_photo_and_invalid_requests(deletion_case):
    w = deletion_case
    assert delete(w).status_code == 204
    response = reverse(w)
    assert response.status_code == 200
    assert (response.json()["reversed"], response.json()["deleted"]) == (True, False)
    assert tombstone(w)[0] == "organizer"
    assert [a for a, _ in platform_audits(w)] == ["photo.usage_reversed"]
    assert reverse(w, uuid4()).status_code == 404
    assert reverse(w, body={"reason": "because"}).status_code == 422
    body = {"reason": "billing_error", "organizationId": str(w["foreign"])}
    assert reverse(w, body=body).status_code == 422


def test_concurrent_reversals_write_exactly_one_reversed_original(deletion_case):
    w = deletion_case
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: reverse(w), range(4)))
    assert all(r.status_code == 200 for r in responses)
    assert sum(r.json()["reversed"] for r in responses) == 1
    assert usage(w).count(("reversed_original", -1)) == 1


def test_purge_removes_original_and_variants_and_is_idempotent(deletion_case):
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    keys = {
        r[0]
        for r in sql(
            "SELECT private_object_key FROM marathon.photo_variants WHERE photo_id=%s",
            (w["photo"],),
        )
    } | {w["key"]}
    assert keys <= stored_keys(w) and len(keys) == 3
    assert delete(w).status_code == 204
    result = purge(w)
    assert (result.claimed, result.completed, result.pending) == (1, 1, 0)
    assert not keys & stored_keys(w)
    assert tombstone(w)[2:] == ("completed", 1, None, True)
    deletes = list(w["sdk"].deletes)
    assert purge(w).claimed == 0 and w["sdk"].deletes == deletes
    # Rows remain as immutable tombstoned history, invisible to the API.
    assert str(w["photo"]) not in library_ids(w)


def test_purge_partial_failure_retries_with_backoff_then_completes(deletion_case):
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    preview = sql(
        "SELECT private_object_key FROM marathon.photo_variants WHERE photo_id=%s "
        "AND variant_kind='watermarked_preview'",
        (w["photo"],),
    )[0][0]
    w["sdk"].delete_failures.add(preview)
    assert delete(w).status_code == 204
    result = purge(w)
    assert (result.claimed, result.completed, result.pending) == (1, 0, 1)
    assert tombstone(w)[2:5] == ("pending", 1, "provider_unavailable")
    wait = sql(
        "SELECT next_attempt_at-clock_timestamp() > interval '4 minutes' "
        "FROM marathon.photo_deletions WHERE photo_id=%s",
        (w["photo"],),
    )
    assert wait == [(True,)]
    assert purge(w).claimed == 0  # not yet due
    w["sdk"].delete_failures.clear()
    due(w)
    assert purge(w).completed == 1
    assert preview not in stored_keys(w) and w["key"] not in stored_keys(w)
    assert tombstone(w)[2:] == ("completed", 2, None, True)


def test_purge_dead_letters_after_five_failed_attempts(deletion_case):
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    w["sdk"].delete_failures.add("*")
    assert delete(w).status_code == 204
    for attempt in range(1, 6):
        due(w)
        assert purge(w).pending == 1
        state = tombstone(w)
        assert state[3] == attempt
    assert state[2:5] == ("dead_letter", 5, "retries_exhausted")
    due(w)
    assert purge(w).claimed == 0


def test_purge_waits_for_queued_preview_and_deleted_photo_gets_no_derivatives(deletion_case):
    w = deletion_case
    assert delete(w).status_code == 204
    assert purge(w).claimed == 0  # preview job still queued
    assert tombstone(w)[2:4] == ("pending", 0)
    puts = list(w["sdk"].puts)
    reads = len(w["sdk"].reads)
    assert w["worker"].process(w["message"]).state == "completed"
    assert w["sdk"].puts == puts and len(w["sdk"].reads) == reads
    assert sql("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=%s", (w["photo"],)) == [
        (0,)
    ]
    due(w)
    assert purge(w).completed == 1
    assert w["key"] not in stored_keys(w)


def test_deletion_during_preview_render_still_purges_every_put_variant(deletion_case):
    w = deletion_case
    sdk = w["sdk"]
    original_put = sdk.put_object
    state = {"deleted": False}

    def put_then_delete(**params):
        original_put(**params)
        if not state["deleted"]:
            state["deleted"] = True
            assert delete(w).status_code == 204

    sdk.put_object = put_then_delete
    assert w["worker"].process(w["message"]).state == "completed"
    keys = {
        r[0]
        for r in sql(
            "SELECT private_object_key FROM marathon.photo_variants WHERE photo_id=%s",
            (w["photo"],),
        )
    }
    assert len(keys) == 2 and {k for (_, k) in sdk.puts} == keys
    assert purge(w).completed == 1
    assert not (keys | {w["key"]}) & stored_keys(w)


def test_ocr_makes_no_detect_text_call_or_candidate_for_deleted_photo(deletion_case):
    w = deletion_case
    runner(w)
    assert delete(w).status_code == 204
    assert process(w).state == "completed"
    assert w["ocr_sdk"].calls == []
    assert evidence(w) == [] and results(w) == []


def test_purge_is_scoped_to_tenant_and_event(deletion_case):
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    assert delete(w).status_code == 204
    assert purge(w, event=w["other"]).claimed == 0
    assert purge(w, org=w["foreign"], event=w["foreign_event"]).claimed == 0
    assert tombstone(w)[2:4] == ("pending", 0)
    # A key outside the photo's own tenant/event is refused before any provider call.
    foreign_key = generate_key(w["foreign"], w["foreign_event"], Namespace.PREVIEWS)
    w["sdk"].objects[(PREVIEWS, foreign_key)] = b"synthetic"
    sql(
        "UPDATE marathon.photo_variants SET private_object_key=%s WHERE photo_id=%s "
        "AND variant_kind='thumbnail'",
        (foreign_key, w["photo"]),
    )
    result = purge(w)
    assert (result.completed, result.pending, result.scope_errors) == (0, 0, 1)
    assert (PREVIEWS, foreign_key) in w["sdk"].objects
    # Every key is validated before any deletion: nothing of this photo was removed.
    assert w["sdk"].deletes == []
    assert w["key"] in stored_keys(w)
    assert tombstone(w)[2:5] == ("dead_letter", 1, "key_out_of_scope")


def test_purge_lease_fencing_rejects_wrong_token(deletion_case):
    w = deletion_case
    from sqlalchemy import text

    assert w["worker"].process(w["message"]).state == "completed"
    assert delete(w).status_code == 204
    token, wrong = uuid4(), uuid4()
    with w["db"].tenant(w["org"]) as session:
        assert (
            session.scalar(
                text("SELECT photo_id FROM marathon.claim_photo_purge(:e,:t)"),
                dict(e=w["event"], t=token),
            )
            == w["photo"]
        )
    with w["db"].tenant(w["org"]) as session:
        params = dict(e=w["event"], p=w["photo"], t=wrong)
        assert (
            session.execute(text("SELECT * FROM marathon.lock_photo_purge(:e,:p,:t)"), params).all()
            == []
        )
        assert (
            session.scalar(text("SELECT marathon.finish_photo_purge(:e,:p,:t,'completed')"), params)
            is False
        )
    assert tombstone(w)[2] == "running"


def test_recovery_scope_purge_flag_is_strict():
    base = dict(organization_id=str(uuid4()), event_id=str(uuid4()))
    assert RecoveryScope.model_validate(base).purge_deleted_photos is False
    assert RecoveryScope.model_validate({**base, "purge_deleted_photos": True}).purge_limit == 25
    with pytest.raises(ValueError):
        RecoveryScope.model_validate({**base, "purge_deleted_photos": "yes"})
    with pytest.raises(ValueError):
        RecoveryScope.model_validate({**base, "purge_limit": 101})


def test_failed_preview_attempt_and_rerender_copies_are_all_purged(deletion_case):
    """M-1: keys are ledgered before upload, so unrecorded copies are purged too."""
    w = deletion_case
    sdk = w["sdk"]
    original_put = sdk.put_object
    state = {"puts": 0}

    def put_then_fail(**params):
        original_put(**params)
        state["puts"] += 1
        raise RuntimeError("synthetic-private-S3-diagnostics")

    sdk.put_object = put_then_fail
    assert w["worker"].process(w["message"]).state != "completed"
    first = {k for (_, k) in sdk.puts}
    assert len(first) == 1  # one copy uploaded, never recorded in photo_variants
    sdk.put_object = original_put
    # A renamed event changes the watermark, so the retry renders different bytes/keys.
    sql("UPDATE marathon.events SET name='Renamed synthetic event' WHERE id=%s", (w["event"],))
    expire(w["message"], due=True)
    assert w["worker"].process(w["message"]).state == "completed"
    recorded = {
        r[0]
        for r in sql(
            "SELECT private_object_key FROM marathon.photo_variants WHERE photo_id=%s",
            (w["photo"],),
        )
    }
    assert first and not first & recorded and len(recorded) == 2
    assert delete(w).status_code == 204
    assert purge(w).completed == 1
    assert not (first | recorded | {w["key"]}) & stored_keys(w)


def test_sweep_purges_every_event_with_due_deletions(deletion_case):
    """M-2: one scheduled run covers deletions in other events and tenants."""
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    batch = uuid4()
    foreign_member = w["members"]["foreign"]
    sql(
        "INSERT INTO marathon.photo_upload_batches(id,organization_id,event_id,"
        "uploader_membership_id) VALUES (%s,%s,%s,%s)",
        (batch, w["foreign"], w["foreign_event"], foreign_member),
    )
    source = jpeg((777, 555))
    key = generate_key(w["foreign"], w["foreign_event"], Namespace.ORIGINALS)
    with w["db"].tenant(w["foreign"]) as session:
        accepted = accept_original(
            session,
            CompletedOriginal(
                w["foreign"], w["foreign_event"], batch, foreign_member, key, "synthetic.jpg"
            ),
            validate_original(source, event_timezone=ZoneInfo("UTC")),
        )
    w["sdk"].objects[(ORIGINALS, key)] = source
    assert w["worker"].process(accepted.jobs[0]).state == "completed"
    assert delete(w).status_code == 204
    sql(
        "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
        "deleted_by_user_id) VALUES (%s,%s,%s,'organizer',%s)",
        (w["foreign"], w["foreign_event"], accepted.photo_id, w["users"]["foreign"]),
    )
    result = purge_all_deleted_photos(
        w["db"], originals(w), variants(w), session_organization=w["org"]
    )
    assert (result.scopes, result.completed) == (2, 2)
    assert w["key"] not in stored_keys(w) and key not in stored_keys(w)
    assert tombstone(w, accepted.photo_id)[2] == "completed"
    again = purge_all_deleted_photos(
        w["db"], originals(w), variants(w), session_organization=w["org"]
    )
    assert (again.scopes, again.claimed) == (0, 0)


def test_purge_stuck_behind_preview_dead_letters_after_twelve_hours(deletion_case):
    w = deletion_case
    assert delete(w).status_code == 204  # preview job still queued
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")  # bypass the immutability guard
        conn.execute(
            "UPDATE marathon.photo_deletions SET deleted_at=clock_timestamp()-interval '13 h' "
            "WHERE photo_id=%s",
            (w["photo"],),
        )
    assert purge(w).claimed == 0
    assert tombstone(w)[2:5] == ("dead_letter", 0, "preview_in_progress")


def test_expired_claim_behind_new_preview_returns_to_pending_and_unblocks_event(deletion_case):
    w = deletion_case
    assert w["worker"].process(w["message"]).state == "completed"
    photo2, job2, key2 = another_photo(w)
    assert w["worker"].process(job2).state == "completed"
    assert delete(w).status_code == 204
    assert delete(w, photo=photo2).status_code == 204
    # A purge invocation died after claiming; later a preview job for that photo is queued.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "UPDATE marathon.photo_deletions SET purge_status='running',attempt_count=1,"
            "lease_token=gen_random_uuid(),lease_expires_at=clock_timestamp()-interval '1 s',"
            "next_attempt_at=clock_timestamp()-interval '1 h' WHERE photo_id=%s",
            (w["photo"],),
        )
        conn.execute(
            "UPDATE marathon.photo_processing_jobs SET status='queued' WHERE photo_id=%s "
            "AND job_kind='preview'",
            (w["photo"],),
        )
    result = purge(w)
    assert result.completed == 1
    assert tombstone(w, photo2)[2] == "completed" and key2 not in stored_keys(w)
    assert tombstone(w)[2:5] == ("pending", 1, None)  # waits for the preview, no lease


def test_sweep_survives_a_failed_scope_listing(deletion_case, caplog):
    w = deletion_case

    class Broken:
        def tenant(self, organization):
            raise RuntimeError("synthetic-private-diagnostics")

    result = purge_all_deleted_photos(
        Broken(), originals(w), variants(w), session_organization=w["org"]
    )
    assert (result.scopes, result.claimed) == (0, 0)
    assert "photo_purge_scope_list_failed" in caplog.text
    assert "synthetic-private-diagnostics" not in caplog.text


def test_deletion_role_can_lock_but_never_update_photos(deletion_case):
    w = deletion_case
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET ROLE marathon_photo_deletion")
        conn.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(w["org"]),))
        assert conn.execute(
            "SELECT id FROM marathon.photos WHERE id=%s FOR UPDATE", (w["photo"],)
        ).fetchall() == [(w["photo"],)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE marathon.photos SET id=id WHERE id=%s", (w["photo"],))


def test_purge_functions_refuse_null_arguments(deletion_case):
    w = deletion_case
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    params = dict(e=w["event"], p=w["photo"], t=uuid4())
    for statement in (
        "SELECT marathon.finish_photo_purge(:e,:p,:t,NULL)",
        "SELECT * FROM marathon.lock_photo_purge(:e,NULL,:t)",
        "SELECT * FROM marathon.list_photo_purge_scopes(NULL)",
    ):
        with pytest.raises(DBAPIError), w["db"].tenant(w["org"]) as session:
            session.execute(text(statement), params)
