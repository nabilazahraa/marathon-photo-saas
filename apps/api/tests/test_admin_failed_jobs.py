"""P3-014 real PostgreSQL authorization, recovery, fencing and privacy regressions."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from db_races import database_wait
from psycopg import sql as pg_sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_validation import image_bytes
from test_upload_cleanup import expired, reject
from test_upload_cleanup_durable import abort, absent, recover
from test_upload_workflow import location, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import message, stored, upload
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.admin import admin_session

BASE = "/v1/admin/failed-jobs"
ACTION = "job.cleanup_retry_scheduled"


@pytest.fixture
def failed_jobs_case(request):
    w = request.getfixturevalue("_pipeline_case")
    w["admin"] = w["users"]["viewer"]
    sql("INSERT INTO marathon.platform_admins(user_id) VALUES(%s)", (w["admin"],))
    yield w
    # Disposable synthetic data only; release FK references before inherited teardown.
    sql("DELETE FROM marathon.platform_audit_events WHERE actor_user_id=%s", (w["admin"],))
    sql("DELETE FROM marathon.platform_admins WHERE user_id=%s", (w["admin"],))


def headers(actor="viewer"):
    return {"Authorization": f"Bearer {actor}"}


def retry(w, job, category="upload_cleanup", actor="viewer", body=None):
    return w["client"].post(
        f"{BASE}/{category}/{job}/retry", headers=headers(actor), json={} if body is None else body
    )


def exhausted(w):
    _, uid = reject(w)
    jid = sql("SELECT id FROM marathon.upload_cleanup_jobs WHERE upload_session_id=%s", (uid,))[0][
        0
    ]
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET status='dead_letter',attempt_count=5,"
        "last_error_code='retries_exhausted',finished_at=now() WHERE id=%s",
        (jid,),
    )
    return jid, uid


def state(jid):
    return sql(
        "SELECT status,attempt_count,lease_token,last_error_code FROM marathon.upload_cleanup_jobs "
        "WHERE id=%s",
        (jid,),
    )[0]


def audits(jid):
    return sql(
        "SELECT actor_user_id,organization_id,resource_type,safe_metadata FROM "
        "marathon.platform_audit_events WHERE action=%s AND resource_id=%s",
        (ACTION, jid),
    )


def page(w, **params):
    return w["client"].get(BASE, headers=headers(), params=params)


def all_items(w, limit=100):
    cursor, items = None, []
    while True:
        response = page(w, limit=limit, **({"cursor": cursor} if cursor else {}))
        assert response.status_code == 200, response.text
        data = response.json()
        items.extend(data["items"])
        cursor = data["nextCursor"]
        if cursor is None:
            return items


@pytest.mark.parametrize("actor", ["owner", "admin", "photo", "second", "billing", "foreign"])
def test_failed_jobs_non_admin_has_no_metadata_or_transition(failed_jobs_case, actor):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    for response in (w["client"].get(BASE, headers=headers(actor)), retry(w, jid, actor=actor)):
        assert response.status_code == 403
        assert set(response.json()) == {"status", "title", "code", "requestId"}
        assert str(jid) not in response.text
    assert state(jid)[:2] == ("dead_letter", 5)
    assert audits(jid) == []


@pytest.mark.parametrize("withdrawal", ["revoked", "inactive", "missing_admin"])
def test_failed_jobs_live_admin_authority(failed_jobs_case, withdrawal):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    if withdrawal == "revoked":
        sql(
            "UPDATE marathon.platform_admins SET status='revoked',revoked_at=now() "
            "WHERE user_id=%s",
            (w["admin"],),
        )
    elif withdrawal == "inactive":
        sql("UPDATE marathon.app_users SET status='disabled' WHERE id=%s", (w["admin"],))
    else:
        sql("DELETE FROM marathon.platform_admins WHERE user_id=%s", (w["admin"],))
    expected = 401 if withdrawal == "inactive" else 403
    assert page(w).status_code == expected
    assert retry(w, jid).status_code == expected
    assert audits(jid) == []


@pytest.mark.parametrize(
    "authorization", [None, "Bearer invalid", "Bearer eyJgroups-platform-admin"]
)
def test_failed_jobs_missing_invalid_identity(failed_jobs_case, authorization):
    w = failed_jobs_case
    kwargs = {"headers": {"Authorization": authorization}} if authorization else {}
    assert w["client"].get(BASE, **kwargs).status_code == 401
    assert (
        w["client"].post(f"{BASE}/upload_cleanup/{uuid4()}/retry", json={}, **kwargs).status_code
        == 401
    )


def test_failed_jobs_listing_all_categories_safe_and_keyset_stable(failed_jobs_case):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    # Accepted originals, successful usage and downstream canonical processing identities.
    _, accepted = upload(w)
    stored(w, accepted, image_bytes())
    assert w["worker"].process(message(w, accepted)).state == "completed"
    photo = sql(
        "SELECT photo_id FROM marathon.photo_validation_jobs WHERE upload_session_id=%s",
        (accepted,),
    )[0][0]
    jobs = sql(
        "SELECT id FROM marathon.photo_processing_jobs WHERE photo_id=%s ORDER BY job_kind",
        (photo,),
    )
    for (job,), status in zip(jobs, ["failed", "dead_letter"], strict=True):
        sql(
            "UPDATE marathon.photo_processing_jobs SET status=%s,last_error_code=%s WHERE id=%s",
            (status, "synthetic internal exception must remain private", job),
        )
    sql(
        "UPDATE marathon.job_publications SET status='dead_letter',attempt_count=5,"
        "last_error_code='queue_unavailable' WHERE id=%s",
        (jobs[0][0],),
    )
    _, pending = upload(w)
    sql(
        "UPDATE marathon.photo_validation_jobs SET status='dead_letter',"
        "rejection_code='transport_exhausted' WHERE upload_session_id=%s",
        (pending,),
    )
    _, duplicate = upload(w)
    stored(w, duplicate, image_bytes())
    assert w["worker"].process(message(w, duplicate)).state == "completed"
    sql(
        "UPDATE marathon.photo_validation_jobs SET cleanup_status='dead_letter',"
        "cleanup_error_code='accepted_original_protected' WHERE upload_session_id=%s",
        (duplicate,),
    )
    sql(
        "INSERT INTO marathon.bib_rematch_state(organization_id,event_id) VALUES(%s,%s) "
        "ON CONFLICT DO NOTHING",
        (w["org"], w["event"]),
    )
    sql(
        "INSERT INTO marathon.bib_rematch_pages(organization_id,event_id,status) "
        "VALUES(%s,%s,'dead_letter')",
        (w["org"], w["event"]),
    )
    # A second organization's durable terminal cleanup is visible only to the admin.
    batch, uid = uuid4(), uuid4()
    sql(
        "INSERT INTO marathon.photo_upload_batches"
        "(id,organization_id,event_id,uploader_membership_id) "
        "VALUES(%s,%s,%s,%s)",
        (batch, w["foreign"], w["foreign_event"], w["members"]["foreign"]),
    )
    sql(
        "INSERT INTO marathon.photo_upload_sessions(id,organization_id,event_id,upload_batch_id,"
        "object_key,status,created_at,expires_at) VALUES(%s,%s,%s,%s,%s,'expired',"
        "now()-interval '25 hours',now()-interval '1 hour')",
        (uid, w["foreign"], w["foreign_event"], batch, "synthetic/" + uuid4().hex),
    )
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET status='dead_letter',attempt_count=5 "
        "WHERE upload_session_id=%s",
        (uid,),
    )
    items = all_items(w, limit=2)
    assert items == all_items(w, limit=100)
    pairs = [(x["category"], x["jobId"]) for x in items]
    assert pairs == sorted(set(pairs))
    own = [x for x in items if x["organizationId"] in {str(w["org"]), str(w["foreign"])}]
    assert {x["category"] for x in own} == {
        "processing",
        "validation",
        "publication",
        "duplicate_cleanup",
        "bib_rematch",
        "upload_cleanup",
    }
    assert {x["organizationId"] for x in own} == {str(w["org"]), str(w["foreign"])}
    assert all(x["status"] in {"failed", "dead_letter"} for x in items)
    assert all(x["retryable"] == (x["category"] == "upload_cleanup") for x in own)
    assert all(x["errorCode"] is None for x in own if x["category"] == "processing")
    fields = {
        "jobId",
        "organizationId",
        "eventId",
        "category",
        "jobKind",
        "status",
        "processingVersion",
        "attemptCount",
        "maxAttempts",
        "errorCode",
        "recordedAt",
        "finishedAt",
        "retryable",
        "retryReason",
    }
    assert all(set(x) == fields for x in items)
    assert str(jid) in {x["jobId"] for x in items}
    for raw in (
        "synthetic internal",
        "object_key",
        "sourceFilename",
        "rawOcrText",
        "bibNumber",
        "registrationId",
        "leaseToken",
        "providerHandle",
    ):
        assert raw not in str(items)
    assert page(w, cursor="validation:ffffffff-ffff-ffff-ffff-ffffffffffff").json() == {
        "items": [],
        "nextCursor": None,
    }


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 101}, {"cursor": "private"}, {"cursor": "x" * 65}]
)
def test_failed_jobs_listing_bounds(failed_jobs_case, params):
    assert page(failed_jobs_case, **params).status_code == 422


def test_failed_jobs_cleanup_recovery_atomic_audit_and_idempotent(failed_jobs_case):
    w = failed_jobs_case
    jid, uid = exhausted(w)
    before = sql("SELECT to_jsonb(s) FROM marathon.photo_upload_sessions s WHERE id=%s", (uid,))
    first = retry(w, jid)
    assert first.status_code == 200, first.text
    assert first.json() == dict(
        jobId=str(jid),
        organizationId=str(w["org"]),
        eventId=str(w["event"]),
        category="upload_cleanup",
        status="pending",
        attemptCount=0,
        transitioned=True,
        delivery="durable_cleanup_intent",
    )
    assert state(jid) == ("pending", 0, None, None)
    second = retry(w, jid)
    assert second.status_code == 200 and second.json()["transitioned"] is False
    assert len(audits(jid)) == 1
    actor, org, resource, metadata = audits(jid)[0]
    assert (actor, org, resource) == (w["admin"], w["org"], "upload_cleanup_job")
    assert metadata == dict(
        event_id=str(w["event"]),
        **{"from": "dead_letter", "to": "pending"},
        previous_attempt_count=5,
        attempt_count=0,
    )
    assert (
        sql("SELECT to_jsonb(s) FROM marathon.photo_upload_sessions s WHERE id=%s", (uid,))
        == before
    )
    # API persisted intent without any S3/SQS call. Later trusted P3-010 recovery consumes it.
    absent(w, uid)
    assert recover(w).completed == 1
    assert recover(w).claimed == 0
    assert state(jid)[:2] == ("completed", 1)
    assert retry(w, jid).status_code == 409
    assert len(audits(jid)) == 1


@pytest.mark.parametrize(
    "category", ["processing", "validation", "publication", "bib_rematch", "duplicate_cleanup"]
)
def test_failed_jobs_unsupported_retry_never_mutates(failed_jobs_case, category):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    assert retry(w, jid, category=category).status_code == 409
    assert state(jid)[:2] == ("dead_letter", 5)
    assert audits(jid) == []


@pytest.mark.parametrize(
    "body",
    [
        {"attemptCount": 0},
        {"organizationId": str(uuid4())},
        {"status": "pending"},
        {"leaseToken": str(uuid4())},
        {"processingVersion": 2},
        {"nextAttemptAt": "2026-11-22"},
    ],
)
def test_failed_jobs_client_state_overrides_rejected(failed_jobs_case, body):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    assert retry(w, jid, body=body).status_code == 422
    assert state(jid)[:2] == ("dead_letter", 5) and audits(jid) == []


def test_failed_jobs_missing_invalid_identity_and_category(failed_jobs_case):
    w = failed_jobs_case
    assert retry(w, uuid4()).status_code == 404
    assert retry(w, "invalid").status_code == 422
    assert retry(w, uuid4(), category="unknown").status_code == 422


@pytest.mark.parametrize("status", ["running", "completed", "protected"])
def test_failed_jobs_active_or_terminal_cleanup_rejected(failed_jobs_case, status):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET status=%s,lease_token=%s,lease_expires_at="
        "CASE WHEN %s THEN now()+interval '3 minutes' END WHERE id=%s",
        (status, uuid4() if status == "running" else None, status == "running", jid),
    )
    before = state(jid)
    assert retry(w, jid).status_code == 409
    assert state(jid) == before and audits(jid) == []


def test_failed_jobs_unsafe_source_scope_and_spare_deadletter_budget_denied(failed_jobs_case):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    sql("UPDATE marathon.upload_cleanup_jobs SET attempt_count=4 WHERE id=%s", (jid,))
    assert retry(w, jid).status_code == 409
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET attempt_count=5,reason='abandoned' WHERE id=%s",
        (jid,),
    )
    assert retry(w, jid).status_code == 409
    item = next(x for x in all_items(w) if x["jobId"] == str(jid))
    assert item["retryable"] is False
    assert audits(jid) == []


def test_failed_jobs_transition_rollback_and_audit_failure(failed_jobs_case):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    db = w["client"].app.state.context.db
    with admin_session(db) as session:
        row = session.execute(
            text("SELECT * FROM marathon.admin_retry_failed_job(:a,'upload_cleanup',:j)"),
            dict(a=w["admin"], j=jid),
        ).one()
        assert row.transitioned
        session.rollback()
    assert state(jid)[:2] == ("dead_letter", 5) and audits(jid) == []
    # Inject a real insert failure in the disposable database, then remove it.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
        connection.execute("""CREATE FUNCTION public.reject_p3014_audit() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN IF NEW.action='job.cleanup_retry_scheduled' THEN
          RAISE EXCEPTION 'synthetic audit failure'; END IF; RETURN NEW; END $$;
        CREATE TRIGGER reject_p3014_audit BEFORE INSERT ON marathon.platform_audit_events
        FOR EACH ROW EXECUTE FUNCTION public.reject_p3014_audit()""")
    try:
        assert retry(w, jid).status_code == 503
        assert state(jid)[:2] == ("dead_letter", 5) and audits(jid) == []
    finally:
        sql(
            "DROP TRIGGER reject_p3014_audit ON marathon.platform_audit_events; "
            "DROP FUNCTION public.reject_p3014_audit()"
        )


@pytest.mark.parametrize("race", ["retry", "claim", "complete", "revoke"])
def test_failed_jobs_locked_transition_concurrency(failed_jobs_case, race):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    tag = "p3014_" + uuid4().hex
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as first:
        first.execute("SET LOCAL ROLE marathon_identity_role")
        first.execute(
            "SELECT * FROM marathon.admin_retry_failed_job(%s,'upload_cleanup',%s)",
            (w["admin"], jid),
        ).fetchone()
        blocker = first.info.backend_pid

        def competing():
            # Real restricted roles, with a SQL comment used only to observe lock waits.
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as second:
                role = "marathon_identity_role" if race == "retry" else "marathon_worker_role"
                if race == "revoke":
                    # Operator revocation uses migration credentials; no service has this grant.
                    return second.execute(
                        f"/* {tag} */ UPDATE marathon.platform_admins SET "
                        "status='revoked',revoked_at=now() WHERE user_id=%s",
                        (w["admin"],),
                    ).rowcount
                second.execute(pg_sql.SQL("SET LOCAL ROLE {}").format(pg_sql.Identifier(role)))
                second.execute(
                    "SELECT set_config('marathon.organization_id',%s,true)", (str(w["org"]),)
                )
                if race == "retry":
                    return second.execute(
                        f"/* {tag} */ SELECT transitioned FROM "
                        "marathon.admin_retry_failed_job(%s,'upload_cleanup',%s)",
                        (w["admin"], jid),
                    ).fetchone()[0]
                if race == "claim":
                    return second.execute(
                        f"/* {tag} */ SELECT * FROM marathon.claim_upload_cleanup(%s,%s)",
                        (w["event"], uuid4()),
                    ).fetchall()
                return second.execute(
                    f"/* {tag} */ SELECT marathon.finish_upload_cleanup(%s,%s,%s,'completed')",
                    (w["event"], jid, uuid4()),
                ).fetchone()[0]

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(competing)
            if race in {"retry", "revoke"}:
                database_wait(blocker, tag, future)
                first.commit()
                result = future.result(timeout=10)
                assert result == (False if race == "retry" else 1)
            else:
                # Claim uses SKIP LOCKED; stale completion cannot match the old token.
                assert future.result(timeout=10) == ([] if race == "claim" else False)
                first.commit()
    assert state(jid)[:2] == ("pending", 0) and len(audits(jid)) == 1


def test_failed_jobs_pending_replay_preserves_attempts_and_context(failed_jobs_case):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    assert retry(w, jid).status_code == 200
    sql("UPDATE marathon.upload_cleanup_jobs SET attempt_count=3 WHERE id=%s", (jid,))
    assert retry(w, jid).json()["attemptCount"] == 3
    assert state(jid)[:2] == ("pending", 3) and len(audits(jid)) == 1
    with admin_session(w["client"].app.state.context.db) as session:
        session.execute(
            text("SELECT set_config('marathon.organization_id',:o,true)"), {"o": str(w["foreign"])}
        )
        row = session.execute(
            text("SELECT * FROM marathon.admin_retry_failed_job(:a,'upload_cleanup',:j)"),
            dict(a=w["admin"], j=jid),
        ).one()
        assert row.organization_id == w["org"]
        assert session.scalar(text("SELECT current_setting('marathon.organization_id')")) == str(
            w["foreign"]
        )
    sql("UPDATE marathon.upload_cleanup_jobs SET attempt_count=5 WHERE id=%s", (jid,))
    assert retry(w, jid).status_code == 409
    assert state(jid)[:2] == ("pending", 5) and len(audits(jid)) == 1


@pytest.mark.parametrize(
    "role", ["marathon_app_role", "marathon_public_role", "marathon_worker_role"]
)
def test_failed_jobs_direct_sql_unauthorized_roles(failed_jobs_case, role):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    for function, params in [
        ("admin_list_failed_jobs(%s)", (w["admin"],)),
        ("admin_retry_failed_job(%s,'upload_cleanup',%s)", (w["admin"], jid)),
        ("lock_failed_job_admin(%s)", (w["admin"],)),
        ("admin_recover_upload_cleanup(%s,%s,%s)", (w["admin"], w["event"], jid)),
    ]:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
            connection.execute(pg_sql.SQL("SET LOCAL ROLE {}").format(pg_sql.Identifier(role)))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute("SELECT * FROM marathon." + function, params)
    assert audits(jid) == []


def test_failed_jobs_direct_sql_identity_is_not_admin(failed_jobs_case):
    w = failed_jobs_case
    for actor in [None, uuid4(), w["users"]["owner"], w["users"]["photo"]]:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
            connection.execute("SET LOCAL ROLE marathon_identity_role")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute("SELECT * FROM marathon.admin_list_failed_jobs(%s)", (actor,))


@pytest.mark.parametrize("service", ["app", "identity", "public", "worker"])
def test_failed_jobs_service_login_cannot_assume_resolver(failed_jobs_case, service):
    w = failed_jobs_case
    db = w["client"].app.state.context.db
    engine = w["database"].worker if service == "worker" else getattr(db, service)
    # Use real restricted LOGINs: an administrative session's SET ROLE would not
    # test this boundary because its session_user can still assume any role.
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT current_user=session_user"))
        with pytest.raises(DBAPIError) as denied:
            connection.execute(text("SET LOCAL ROLE marathon_failed_job_resolver"))
        assert denied.value.orig.sqlstate == "42501"


def test_failed_jobs_user_share_lock_requires_update_privilege(failed_jobs_case):
    w = failed_jobs_case
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
        connection.execute(
            "REVOKE UPDATE(id) ON marathon.app_users FROM marathon_failed_job_resolver"
        )
        connection.execute("SET LOCAL ROLE marathon_failed_job_resolver")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                "SELECT id FROM marathon.app_users WHERE id=%s FOR SHARE", (w["admin"],)
            )
        connection.rollback()  # Restore the grant as well as the role.
        connection.execute("SET LOCAL ROLE marathon_failed_job_resolver")
        assert connection.execute(
            "SELECT id FROM marathon.app_users WHERE id=%s FOR SHARE", (w["admin"],)
        ).fetchone() == (w["admin"],)


def test_failed_jobs_user_id_grant_is_actual_write_capability(failed_jobs_case):
    # This is a trusted-definer-code boundary, not a PostgreSQL lock-only ACL.
    # Demonstrate the real capability with an unreferenced synthetic user; both
    # the insert and changed UUID are rolled back, never exposed by a function.
    original, changed = uuid4(), uuid4()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
        with connection.transaction(force_rollback=True):
            connection.execute(
                "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES(%s,%s,%s)",
                (original, str(original), f"{original}@example.invalid"),
            )
            connection.execute("SET LOCAL ROLE marathon_failed_job_resolver")
            assert connection.execute(
                "UPDATE marathon.app_users SET id=%s WHERE id=%s RETURNING id",
                (changed, original),
            ).fetchone() == (changed,)
        assert (
            connection.execute(
                "SELECT id FROM marathon.app_users WHERE id IN (%s,%s)", (original, changed)
            ).fetchall()
            == []
        )


def test_failed_jobs_retry_preserves_original_reference_protection(failed_jobs_case):
    w = failed_jobs_case
    bid, uid = upload(w, finish=False)
    # A legacy reference already exists before the upload becomes a tombstone.
    sql(
        "INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,"
        "original_object_key,original_sha256,byte_size,mime_type,width_px,height_px) "
        "VALUES(%s,%s,%s,%s,%s,1,'image/jpeg',1,1)",
        (w["org"], w["event"], bid, location(uid)["Key"], uuid4().bytes * 2),
    )
    expired(uid)
    with w["database"].tenant(w["org"]) as session:
        session.execute(text("SELECT marathon.prepare_upload_cleanup(:e,100)"), {"e": w["event"]})
    jid = sql("SELECT id FROM marathon.upload_cleanup_jobs WHERE upload_session_id=%s", (uid,))[0][
        0
    ]
    sql(
        "UPDATE marathon.upload_cleanup_jobs SET status='dead_letter',attempt_count=5,"
        "last_error_code='retries_exhausted' WHERE id=%s",
        (jid,),
    )
    before = sql("SELECT to_jsonb(p) FROM marathon.photos p WHERE upload_batch_id=%s", (bid,))
    assert retry(w, jid).status_code == 200
    # Only abort/acknowledgement is permitted. No object head/delete stub is supplied.
    abort(w, uid)
    assert recover(w).protected == 1
    assert state(jid)[0] == "protected"
    assert recover(w).claimed == 0
    assert retry(w, jid).status_code == 409
    assert (
        sql("SELECT to_jsonb(p) FROM marathon.photos p WHERE upload_batch_id=%s", (bid,)) == before
    )
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("expired",)
    ]
    assert len(audits(jid)) == 1


@pytest.mark.parametrize("withdrawal", ["user", "platform_admin"])
def test_failed_jobs_revocation_wins_waiting_retry(failed_jobs_case, withdrawal):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    tag = "p3014_revocation_" + uuid4().hex
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as operator:
        if withdrawal == "user":
            operator.execute(
                "UPDATE marathon.app_users SET status='disabled' WHERE id=%s", (w["admin"],)
            )
        else:
            operator.execute(
                "UPDATE marathon.platform_admins SET status='revoked',revoked_at=now() "
                "WHERE user_id=%s",
                (w["admin"],),
            )

        def competing():
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
                connection.execute("SET LOCAL ROLE marathon_identity_role")
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    connection.execute(
                        f"/* {tag} */ SELECT * FROM "
                        "marathon.admin_retry_failed_job(%s,'upload_cleanup',%s)",
                        (w["admin"], jid),
                    )
                return True

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(competing)
            database_wait(operator.info.backend_pid, tag, future)
            operator.commit()
            assert future.result(timeout=10)
    assert state(jid)[:2] == ("dead_letter", 5)
    assert audits(jid) == []


def test_failed_jobs_identity_has_no_private_table_or_worker_execution(failed_jobs_case):
    w = failed_jobs_case
    jid, _ = exhausted(w)
    operations = [
        ("SELECT id FROM marathon.upload_cleanup_jobs", ()),
        ("SELECT object_key FROM marathon.photo_upload_sessions", ()),
        ("SELECT marathon.retry_upload_cleanup(%s,%s)", (w["event"], jid)),
        ("SELECT marathon.admin_recover_upload_cleanup(%s,%s,%s)", (w["admin"], w["event"], jid)),
    ]
    for statement, params in operations:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
            connection.execute("SET LOCAL ROLE marathon_identity_role")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement, params)


def test_failed_jobs_hundred_row_bound_and_nonexhausted_processing_evaluation(failed_jobs_case):
    w = failed_jobs_case
    _, uid = upload(w)
    stored(w, uid, image_bytes())
    assert w["worker"].process(message(w, uid)).state == "completed"
    photo = sql(
        "SELECT photo_id FROM marathon.photo_validation_jobs WHERE upload_session_id=%s", (uid,)
    )[0][0]
    sql(
        "INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,"
        "processing_version,status,attempt_count) SELECT %s,%s,%s,'preview',v,'failed',"
        "CASE WHEN v%%2=0 THEN 0 ELSE 5 END FROM generate_series(2,130) v",
        (w["org"], w["event"], photo),
    )
    first = page(w, limit=100).json()
    assert len(first["items"]) == 100 and first["nextCursor"] is not None
    own = [x for x in all_items(w) if x["organizationId"] == str(w["org"])]
    assert len(own) == 129 and all(not x["retryable"] for x in own)
    assert {x["attemptCount"] for x in own} == {0, 5}
    before = sql(
        "SELECT to_jsonb(j) FROM marathon.photo_processing_jobs j WHERE photo_id=%s ORDER BY id",
        (photo,),
    )
    for item in (next(x for x in own if x["attemptCount"] == n) for n in (0, 5)):
        assert retry(w, item["jobId"], category="processing").status_code == 409
    assert (
        sql(
            "SELECT to_jsonb(j) FROM marathon.photo_processing_jobs j "
            "WHERE photo_id=%s ORDER BY id",
            (photo,),
        )
        == before
    )
