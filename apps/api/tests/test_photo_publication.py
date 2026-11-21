"""P3-012: real PostgreSQL, restricted LOGINs, persisted worker output and no live AWS."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException
from sqlalchemy import event as sa_event
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_rematching import drain
from test_bib_rematching import rematch_case as _rematch_case  # noqa: F401
from test_match_review import match_review_case as _match_review_case  # noqa: F401
from test_match_review import review
from test_match_review import snapshot as match_snapshot
from test_previews import preview_case as _preview_case  # noqa: F401
from test_previews import process
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.auth import resolve_staff
from marathon_api.routers import publication
from marathon_api.schemas import MAX_PUBLICATION_PHOTOS
from marathon_api.storage import Namespace, generate_key


@pytest.fixture
def publication_case(request):
    w = request.getfixturevalue("_preview_case")
    yield w
    # Forged-scope regressions also create real foreign resources.
    for table in ("photo_variants", "photo_processing_jobs", "photos", "photo_upload_batches"):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["foreign"],))


def mutate(w, status="published", *, ids=None, actor="owner", event=None, **extra):
    return call(
        w,
        "PATCH",
        "photos/publication" if ids is not None else f"photos/{w['photo']}",
        actor=actor,
        event=event,
        body={
            "publicationStatus": status,
            **({"photoIds": [str(i) for i in ids]} if ids is not None else {}),
            **extra,
        },
    )


def state(w):
    return sql(
        "SELECT publication_status,published_at,xmin::text FROM marathon.photos WHERE id=%s",
        (w["photo"],),
    )[0]


def snapshot(w):
    return (
        sql(
            "SELECT id,publication_status,published_at,xmin::text FROM marathon.photos "
            "WHERE organization_id=%s ORDER BY id",
            (w["org"],),
        ),
        sql(
            "SELECT * FROM marathon.audit_events WHERE organization_id=%s ORDER BY id", (w["org"],)
        ),
    )


def clone(w, *, scope="same", ready=True):
    identifier, batch = uuid4(), uuid4()
    org = w["foreign"] if scope == "foreign" else w["org"]
    event = (
        w["foreign_event"] if scope == "foreign" else w["other"] if scope == "other" else w["event"]
    )
    member = w["members"]["foreign" if scope == "foreign" else "photo"]
    sql(
        "INSERT INTO "
        "marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id) "
        "VALUES (%s,%s,%s,%s)",
        (batch, org, event, member),
    )
    sql(
        """INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,
        original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
        VALUES (%s,%s,%s,%s,%s,%s,10,'image/jpeg',1200,800)""",
        (
            identifier,
            org,
            event,
            batch,
            generate_key(org, event, Namespace.ORIGINALS),
            uuid4().bytes + uuid4().bytes,
        ),
    )
    if ready:
        for kind, edge, namespace in [
            ("thumbnail", 500, Namespace.THUMBNAILS),
            ("watermarked_preview", 960, Namespace.PREVIEWS),
        ]:
            sql(
                """INSERT INTO
                marathon.photo_variants(organization_id,event_id,photo_id,variant_kind,
                private_object_key,width_px,height_px,watermark_version) VALUES
                (%s,%s,%s,%s,%s,%s,300,1)""",
                (org, event, identifier, kind, generate_key(org, event, namespace), edge),
            )
        sql(
            """INSERT INTO
                marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,
            status,started_at,finished_at) VALUES (%s,%s,%s,'preview','completed',now(),now())""",
            (org, event, identifier),
        )
    return identifier


@pytest.mark.parametrize(
    "start,target",
    [
        ("hidden", "review"),
        ("hidden", "published"),
        ("review", "published"),
        ("published", "hidden"),
        ("published", "review"),
        ("review", "hidden"),
    ],
)
def test_photo_publication_every_transition_and_noop(publication_case, start, target):
    w = publication_case
    assert process(w).state == "completed"
    if start != "hidden":
        assert mutate(w, start).status_code == 204
    before = state(w)
    result = mutate(w, target, actor="admin")
    assert result.status_code == 204 and result.content == b""
    after = state(w)
    assert after[0] == target and (after[1] is not None) == (target == "published")
    assert after[2] != before[2]
    audit = sql(
        "SELECT actor_user_id,event_id,resource_type,safe_metadata FROM "
        "marathon.audit_events WHERE resource_id=%s ORDER BY occurred_at DESC LIMIT 1",
        (w["photo"],),
    )[0]
    assert audit == (w["users"]["admin"], w["event"], "photo", {"from": start, "to": target})
    unchanged = snapshot(w)
    assert mutate(w, target).status_code == 204 and snapshot(w) == unchanged


@pytest.mark.parametrize("unpublish", ["hidden", "review"])
def test_photo_publication_first_unpublication_republication_timestamp(publication_case, unpublish):
    w = publication_case
    assert state(w)[:2] == ("hidden", None)
    assert process(w).state == "completed"
    before = sql("SELECT clock_timestamp()")[0][0]
    assert mutate(w).status_code == 204
    first = state(w)[1]
    assert before <= first <= sql("SELECT clock_timestamp()")[0][0]
    assert mutate(w, unpublish).status_code == 204 and state(w)[1] is None
    assert mutate(w).status_code == 204 and state(w)[1] > first
    after = snapshot(w)
    assert mutate(w).status_code == 204 and snapshot(w) == after
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s", (w["photo"],)
    ) == [(3,)]


@pytest.mark.parametrize("target", ["hidden", "review"])
def test_photo_publication_nonpublication_needs_no_previews(publication_case, target):
    w = publication_case
    assert mutate(w, target).status_code == 204
    assert state(w)[:2] == (target, None)


@pytest.mark.parametrize("status", [None, "queued", "running", "failed", "dead_letter"])
def test_photo_publication_requires_successful_preview_job(publication_case, status):
    w = publication_case
    assert process(w).state == "completed"
    if status is None:
        sql("DELETE FROM marathon.photo_processing_jobs WHERE id=%s", (w["message"].job_id,))
    else:
        sql(
            """UPDATE marathon.photo_processing_jobs SET status=%s,
            lease_owner=CASE WHEN %s='running' THEN 'synthetic' ELSE NULL END,
            lease_expires_at=CASE WHEN %s='running' THEN now()+interval '1 minute' ELSE NULL END
            WHERE id=%s""",
            (status, status, status, w["message"].job_id),
        )
    before = snapshot(w)
    assert mutate(w).status_code == 409 and snapshot(w) == before


@pytest.mark.parametrize(
    "defect",
    [
        "thumbnail",
        "watermarked_preview",
        "all",
        "wrong_kind",
        "version",
        "width",
        "height",
        "original_key",
        "foreign_key",
        "event_key",
        "invalid_key",
        "partial",
    ],
)
def test_photo_publication_invalid_or_missing_derivatives_rollback(
    publication_case, defect, caplog
):
    w = publication_case
    assert process(w).state == "completed"
    if defect in {"thumbnail", "watermarked_preview", "all", "partial"}:
        if defect == "all":
            sql("DELETE FROM marathon.photo_variants WHERE photo_id=%s", (w["photo"],))
        else:
            sql(
                "DELETE FROM marathon.photo_variants WHERE photo_id=%s AND variant_kind=%s",
                (w["photo"], "thumbnail" if defect == "partial" else defect),
            )
    else:
        column, value = {
            "wrong_kind": (
                "private_object_key",
                generate_key(w["org"], w["event"], Namespace.THUMBNAILS),
            ),
            "version": ("watermark_version", 2),
            "width": ("width_px", 961),
            "height": ("height_px", 961),
            "original_key": ("private_object_key", w["key"]),
            "foreign_key": (
                "private_object_key",
                generate_key(w["foreign"], w["event"], Namespace.PREVIEWS),
            ),
            "event_key": (
                "private_object_key",
                generate_key(w["org"], w["other"], Namespace.PREVIEWS),
            ),
            "invalid_key": ("private_object_key", "invalid"),
        }[defect]
        sql(
            f"UPDATE marathon.photo_variants SET {column}=%s WHERE photo_id=%s AND "
            f"variant_kind='watermarked_preview'",
            (value, w["photo"]),
        )
    before = snapshot(w)
    response = mutate(w)
    assert response.status_code == 409 and snapshot(w) == before
    assert w["key"] not in response.text + caplog.text


@pytest.mark.parametrize("scope", ["other", "foreign"])
def test_photo_publication_wrong_variant_association_is_not_readiness(publication_case, scope):
    w = publication_case
    assert process(w).state == "completed"
    other = clone(w, scope=scope, ready=False)
    org, event = (
        (w["foreign"], w["foreign_event"]) if scope == "foreign" else (w["org"], w["other"])
    )
    sql(
        "UPDATE marathon.photo_variants SET organization_id=%s,event_id=%s,photo_id=%s "
        "WHERE photo_id=%s",
        (org, event, other, w["photo"]),
    )
    before = snapshot(w)
    assert mutate(w).status_code == 409 and snapshot(w) == before


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"publicationStatus": "invalid"},
        {"publicationStatus": None},
        {"publicationStatus": 5},
        *[
            {"publicationStatus": "review", key: "forged"}
            for key in (
                "publishedAt",
                "published_at",
                "organizationId",
                "eventId",
                "actorUserId",
                "objectKey",
            )
        ],
    ],
)
def test_photo_publication_rejects_untrusted_input(publication_case, body):
    w = publication_case
    before = snapshot(w)
    response = call(w, "PATCH", f"photos/{w['photo']}", actor="owner", body=body)
    assert response.status_code == 422 and snapshot(w) == before
    assert "forged" not in response.text


@pytest.mark.parametrize(
    "ids",
    [[], ["bad"], [str(uuid4())] * 2, [str(uuid4()) for _ in range(MAX_PUBLICATION_PHOTOS + 1)]],
)
def test_photo_publication_bulk_validation(publication_case, ids):
    w = publication_case
    before = snapshot(w)
    assert mutate(w, "review", ids=ids).status_code == 422 and snapshot(w) == before


def test_photo_publication_bulk_duplicate_uuid_spellings(publication_case):
    w = publication_case
    assert mutate(w, "review", ids=[w["photo"], str(w["photo"]).upper()]).status_code == 422


def test_photo_publication_bulk_mixed_transitions_audits_and_retries(publication_case):
    w = publication_case
    assert process(w).state == "completed"
    second, third = clone(w), clone(w)
    assert mutate(w, "review").status_code == 204
    for status in ("published", "hidden", "review"):
        result = mutate(w, status, ids=[third, w["photo"], second])
        assert result.status_code == 204 and result.content == b""
        assert sql(
            "SELECT count(*) FROM marathon.photos WHERE organization_id=%s AND "
            "publication_status=%s",
            (w["org"], status),
        ) == [(3,)]
        before = snapshot(w)
        assert (
            mutate(w, status, ids=[second, third, w["photo"]]).status_code == 204
            and snapshot(w) == before
        )
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE organization_id=%s AND "
        "action='photo.publication_changed'",
        (w["org"],),
    ) == [(10,)]


def test_photo_publication_bulk_maximum_bound(publication_case):
    w = publication_case
    ids = [w["photo"], *[clone(w, ready=False) for _ in range(MAX_PUBLICATION_PHOTOS - 1)]]
    assert mutate(w, "review", ids=ids).status_code == 204
    assert sql(
        "SELECT count(*) FROM marathon.photos WHERE organization_id=%s AND "
        "publication_status='review'",
        (w["org"],),
    ) == [(MAX_PUBLICATION_PHOTOS,)]


@pytest.mark.parametrize("failure", ["missing", "other", "foreign", "unready"])
def test_photo_publication_bulk_atomic_refusal(publication_case, failure):
    w = publication_case
    assert process(w).state == "completed"
    second = (
        uuid4()
        if failure == "missing"
        else clone(
            w,
            scope=failure if failure in {"other", "foreign"} else "same",
            ready=failure != "unready",
        )
    )
    before = snapshot(w)
    assert mutate(w, ids=[w["photo"], second]).status_code == (409 if failure == "unready" else 404)
    assert snapshot(w) == before


@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize("actor", ["photo", "second", "viewer", "billing", "foreign"])
def test_photo_publication_roles_denied(publication_case, bulk, actor):
    w = publication_case
    before = snapshot(w)
    assert mutate(w, "review", ids=[w["photo"]] if bulk else None, actor=actor).status_code in {
        403,
        404,
    }
    assert snapshot(w) == before


@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize(
    "table,status",
    [
        ("app_users", "disabled"),
        ("organization_memberships", "revoked"),
        ("organizations", "suspended"),
    ],
)
def test_photo_publication_withdrawn_authority(publication_case, bulk, table, status):
    w = publication_case
    identifier = (
        w["users"]["owner"]
        if table == "app_users"
        else w["members"]["owner"]
        if table == "organization_memberships"
        else w["org"]
    )
    sql(f"UPDATE marathon.{table} SET status=%s WHERE id=%s", (status, identifier))
    before = snapshot(w)
    assert mutate(w, "review", ids=[w["photo"]] if bulk else None).status_code in {401, 403, 404}
    assert snapshot(w) == before


@pytest.mark.parametrize("event_key", ["other", "foreign_event"])
def test_photo_publication_cross_event_individual_and_authentication(publication_case, event_key):
    w = publication_case
    before = snapshot(w)
    assert mutate(w, "review", event=w[event_key]).status_code == 404
    for identifier in (str(uuid4()), "malformed"):
        assert call(
            w, "PATCH", f"photos/{identifier}", actor="owner", body={"publicationStatus": "review"}
        ).status_code == (422 if identifier == "malformed" else 404)
    assert (
        w["client"]
        .patch(
            f"/v1/organizer/events/{w['event']}/photos/{w['photo']}",
            json={"publicationStatus": "review"},
        )
        .status_code
        == 401
    )
    assert snapshot(w) == before


@pytest.mark.parametrize("bulk", [False, True])
def test_photo_publication_audit_failure_rolls_back_all(publication_case, monkeypatch, bulk):
    w = publication_case
    second = clone(w, ready=False)
    real = publication.record_audit
    count = 0

    def fail(*args, **kwargs):
        nonlocal count
        count += 1
        real(*args, **kwargs)
        if count == (2 if bulk else 1):
            raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(publication, "record_audit", fail)
    before = snapshot(w)
    assert mutate(w, "review", ids=[w["photo"], second] if bulk else None).status_code == 500
    assert snapshot(w) == before


def test_photo_publication_rls_and_database_timestamp_constraint(publication_case):
    w = publication_case
    db = w["client"].app.state.context.db
    with db.app.connect() as conn, conn.begin():
        conn.execute(text("SELECT set_config('marathon.organization_id','',true)"))
        assert conn.scalar(text("SELECT count(*) FROM marathon.photos")) == 0
        assert (
            conn.execute(
                text("UPDATE marathon.photos SET publication_status='review' WHERE id=:id"),
                {"id": w["photo"]},
            ).rowcount
            == 0
        )
    with db.tenant(w["foreign"]) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photos WHERE id=:id"), {"id": w["photo"]}
            )
            == 0
        )
    with pytest.raises(DBAPIError), db.tenant(w["org"]) as session:
        session.execute(
            text(
                "UPDATE marathon.photos SET "
                "publication_status='published',published_at=NULL WHERE id=:id"
            ),
            {"id": w["photo"]},
        )
    assert state(w)[:2] == ("hidden", None)


def wait_for_lock(predicate, params=()):
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        if sql(predicate, params):
            return
        time.sleep(0.01)
    pytest.fail("Expected real PostgreSQL lock wait was not observed")


@pytest.mark.parametrize("bulk", [False, True])
def test_photo_publication_worker_completion_and_readiness_serialize(publication_case, bulk):
    w = publication_case
    job = w["worker"].claim(w["message"])
    apply = w["processor"].prepare(job)
    reached, release = Event(), Event()

    def pause(session):
        apply(session)
        reached.set()
        assert release.wait(10)

    with ThreadPoolExecutor(2) as pool:
        worker = pool.submit(w["worker"].complete, job, pause)
        assert reached.wait(10)
        result = pool.submit(mutate, w, ids=[w["photo"]] if bulk else None)
        try:
            wait_for_lock(
                "SELECT 1 FROM pg_stat_activity WHERE wait_event_type='Lock' AND query "
                "LIKE 'SELECT id,publication_status FROM marathon.photos%%'"
            )
            assert not result.done()
        finally:
            release.set()
        assert worker.result().state == "completed"
        assert result.result().status_code == 204
    assert state(w)[0] == "published"


def test_photo_publication_inflight_uncommitted_objects_are_not_ready(publication_case):
    w = publication_case
    job = w["worker"].claim(w["message"])
    apply = w["processor"].prepare(job)
    assert len(w["sdk"].puts) == 2
    before = snapshot(w)
    assert mutate(w).status_code == 409 and snapshot(w) == before
    assert w["worker"].complete(job, apply).state == "completed"
    assert mutate(w).status_code == 204


def test_photo_publication_overlapping_bulk_order_and_atomic_timestamps(publication_case):
    w = publication_case
    assert process(w).state == "completed"
    ids = [w["photo"], clone(w)]
    seen = []
    engine = w["client"].app.state.context.db.app

    def observe(conn, cursor, statement, params, context, many):
        if "ORDER BY id FOR UPDATE" in statement:
            seen.append(list(params["photos"]))

    sa_event.listen(engine, "before_cursor_execute", observe)
    try:
        with ThreadPoolExecutor(2) as pool:
            results = [
                pool.submit(mutate, w, "published", ids=ids[::-1]),
                pool.submit(mutate, w, "review", ids=ids),
            ]
            assert [r.result().status_code for r in results] == [204, 204]
    finally:
        sa_event.remove(engine, "before_cursor_execute", observe)
    assert len(seen) == 2 and all(row == sorted(ids) for row in seen)
    values = sql(
        "SELECT publication_status,published_at FROM marathon.photos WHERE id=ANY(%s) ORDER BY id",
        (ids,),
    )
    assert len({r[0] for r in values}) == 1
    assert all((r[1] is not None) == (r[0] == "published") for r in values)
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE organization_id=%s", (w["org"],)
    ) == [(4,)]


@pytest.mark.parametrize("revocation", ["membership", "user", "organization"])
def test_photo_publication_authority_locked_through_commit(
    publication_case, monkeypatch, revocation
):
    w = publication_case
    reached, release = Event(), Event()
    pid = []
    real = publication.record_audit

    def pause(*args, **kwargs):
        real(*args, **kwargs)
        reached.set()
        assert release.wait(10)

    def revoke():
        table, identifier, status = {
            "membership": ("organization_memberships", w["members"]["owner"], "revoked"),
            "user": ("app_users", w["users"]["owner"], "disabled"),
            "organization": ("organizations", w["org"], "suspended"),
        }[revocation]
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            pid.append(conn.execute("SELECT pg_backend_pid()").fetchone()[0])
            conn.execute(f"UPDATE marathon.{table} SET status=%s WHERE id=%s", (status, identifier))

    monkeypatch.setattr(publication, "record_audit", pause)
    with ThreadPoolExecutor(2) as pool:
        mutation = pool.submit(mutate, w, "review")
        assert reached.wait(10)
        revoked = pool.submit(revoke)
        try:
            deadline = time.monotonic() + 2
            while not pid and time.monotonic() < deadline:
                time.sleep(0.01)
            assert pid
            wait_for_lock(
                "SELECT 1 FROM pg_stat_activity WHERE pid=%s AND wait_event_type='Lock'", (pid[0],)
            )
            assert not revoked.done()
        finally:
            release.set()
        assert mutation.result().status_code == 204
        revoked.result()
    assert mutate(w, "hidden").status_code in {401, 403, 404}


def test_photo_publication_rechecks_authority_after_discovery(publication_case, monkeypatch):
    w = publication_case
    context = w["client"].app.state.context
    actor = resolve_staff(context.db, str(w["users"]["owner"]))
    real = publication.event_scope

    def revoke(*args):
        result = real(*args)
        sql(
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            (w["members"]["owner"],),
        )
        return result

    monkeypatch.setattr(publication, "event_scope", revoke)
    before = snapshot(w)
    with pytest.raises(HTTPException) as caught:
        publication._change(w["event"], [w["photo"]], "review", actor, context)
    assert caught.value.status_code == 403 and snapshot(w) == before


@pytest.mark.parametrize("case", ["approved", "rejected", "stale", "inactive", "candidate"])
def test_photo_publication_preserves_match_controls(request, case):
    w = request.getfixturevalue("_match_review_case")
    assert process(w).state == "completed"
    if case != "candidate":
        assert review(w).status_code == 200
    if case == "rejected":
        assert review(w, "reject", "approved").status_code == 200
    if case == "stale":
        sql("UPDATE marathon.registrations SET bib_number='0099' WHERE id=%s", (w["runner"],))
    if case == "inactive":
        sql("UPDATE marathon.registrations SET bib_number='0099' WHERE id=%s", (w["runner"],))
        drain(w)
        sql("UPDATE marathon.registrations SET bib_number='0001' WHERE id=%s", (w["runner"],))
        drain(w)
    before = match_snapshot(w)[:2] + match_snapshot(w)[3:]  # publication audit is expected
    for status in ("published", "hidden", "review", "published"):
        assert mutate(w, status).status_code == 204
        item = call(w, "GET", "matches", actor="owner").json()["items"][0]
        assert item["currentEligibility"] == (case == "approved" and status == "published")
        assert match_snapshot(w)[:2] + match_snapshot(w)[3:] == before
    for table in ("participant_sessions", "download_entitlements"):
        assert sql(
            f"SELECT count(*) FROM marathon.{table} WHERE organization_id=%s", (w["org"],)
        ) == [(0,)]


@pytest.mark.parametrize("scope", ["other", "foreign", "job_kind"])
def test_photo_publication_wrong_job_association_cannot_authorize(publication_case, scope):
    w = publication_case
    assert process(w).state == "completed"
    if scope == "job_kind":
        sql(
            "UPDATE marathon.photo_processing_jobs SET job_kind='bib_ocr',processing_version=2 "
            "WHERE id=%s",
            (w["message"].job_id,),
        )
    else:
        identifier = clone(w, scope=scope, ready=False)
        org, event = (
            (w["foreign"], w["foreign_event"]) if scope == "foreign" else (w["org"], w["other"])
        )
        sql(
            "UPDATE marathon.photo_processing_jobs SET organization_id=%s,event_id=%s,photo_id=%s "
            "WHERE id=%s",
            (org, event, identifier, w["message"].job_id),
        )
    assert mutate(w, "review").status_code == 204
    before = snapshot(w)
    assert mutate(w).status_code == 409 and snapshot(w) == before


def test_photo_publication_concurrent_individual_timestamp_consistency(publication_case):
    w = publication_case
    assert process(w).state == "completed"
    assert mutate(w).status_code == 204
    first = state(w)[1]
    with ThreadPoolExecutor(2) as pool:
        hidden = pool.submit(mutate, w, "hidden")
        published = pool.submit(mutate, w, "published")
        assert hidden.result().status_code == published.result().status_code == 204
    status, timestamp, _ = state(w)
    assert (timestamp is not None) == (status == "published")
    if status == "published":
        assert timestamp > first
    else:
        assert mutate(w).status_code == 204 and state(w)[1] > first
    before = snapshot(w)
    assert mutate(w).status_code == 204 and snapshot(w) == before


def test_photo_publication_bulk_unchanged_rows_keep_original_timestamp(publication_case):
    w = publication_case
    assert process(w).state == "completed"
    second = clone(w)
    assert mutate(w).status_code == 204
    before = state(w)
    assert mutate(w, ids=[second, w["photo"]]).status_code == 204
    assert state(w) == before
    assert sql("SELECT published_at FROM marathon.photos WHERE id=%s", (second,))[0][0] > before[1]
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s", (w["photo"],)
    ) == [(1,)]
