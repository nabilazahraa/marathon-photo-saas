"""P3-006: real PostgreSQL/RLS/identity tickets and credential-free S3 Stubber."""

import base64
import hashlib
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event as ThreadEvent
from uuid import uuid4

import boto3
import psycopg
import pytest
from botocore.config import Config
from botocore.stub import ANY, Stubber
from fastapi.testclient import TestClient

from marathon_api.errors import denied
from marathon_api.main import create_app
from marathon_api.routers import uploads
from marathon_api.storage import Namespace, S3Storage, generate_key


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def workflow(settings, monkeypatch, tmp_path):
    org, foreign = uuid4(), uuid4()
    event, other, foreign_event = uuid4(), uuid4(), uuid4()
    users, members = {}, {}
    for name, _role in [
        ("owner", "owner"),
        ("admin", "admin"),
        ("photo", "photographer"),
        ("second", "photographer"),
        ("billing", "billing"),
        ("viewer", "viewer"),
        ("foreign", "photographer"),
    ]:
        users[name], members[name] = uuid4(), uuid4()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        for tenant in [org, foreign]:
            conn.execute(
                "INSERT INTO marathon.organizations(id,name,slug) VALUES (%s,'Upload test',%s)",
                (tenant, uuid4().hex),
            )
        for name, role in [
            ("owner", "owner"),
            ("admin", "admin"),
            ("photo", "photographer"),
            ("second", "photographer"),
            ("billing", "billing"),
            ("viewer", "viewer"),
            ("foreign", "photographer"),
        ]:
            conn.execute(
                "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) "
                "VALUES (%s,%s,%s)",
                (users[name], str(users[name]), uuid4().hex + "@example.invalid"),
            )
            conn.execute(
                "INSERT INTO marathon.organization_memberships"
                "(id,organization_id,user_id,role,status) "
                "VALUES (%s,%s,%s,%s,'active')",
                (members[name], foreign if name == "foreign" else org, users[name], role),
            )
        for tenant, ev in [(org, event), (org, other), (foreign, foreign_event)]:
            conn.execute(
                "INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at) "
                "VALUES (%s,%s,'Upload event',%s,'published',now())",
                (ev, tenant, uuid4().hex),
            )
        for name, tenant, ev in [
            ("photo", org, event),
            ("second", org, event),
            ("foreign", foreign, foreign_event),
        ]:
            conn.execute(
                "INSERT INTO marathon.event_staff_assignments "
                "(organization_id,event_id,membership_id,event_role) "
                "VALUES (%s,%s,%s,'photographer')",
                (tenant, ev, members[name]),
            )

    class Verifier:
        def verify(self, token):
            if token not in users:
                raise denied(401)
            return str(users[token])

    def no_http(*args, **kwargs):
        raise AssertionError("Live AWS transport forbidden")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", no_http)
    sdk = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id=secrets.token_hex(10),
        aws_secret_access_key=secrets.token_hex(20),
        config=Config(signature_version="s3v4", ignore_configured_endpoint_urls=True),
    )
    stub = Stubber(sdk)
    stub.activate()
    monkeypatch.setattr(
        uploads,
        "create_storage",
        lambda config, org, ev: S3Storage(
            "synthetic-originals", "synthetic-previews", org, ev, client=sdk
        ),
    )
    config = settings.model_copy(update={"branding_storage_dir": str(tmp_path)})
    app = create_app(config, verifier=Verifier())
    with TestClient(app, base_url="https://testserver") as client:
        data = dict(
            client=client,
            stub=stub,
            org=org,
            foreign=foreign,
            event=event,
            other=other,
            foreign_event=foreign_event,
            users=users,
            members=members,
        )
        yield data
    stub.assert_no_pending_responses()
    stub.deactivate()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        for table in [
            "photo_upload_sessions",
            "photo_upload_batches",
            "audit_events",
            "event_staff_assignments",
            "events",
            "organization_memberships",
        ]:
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])",
                ([org, foreign],),
            )
        conn.execute(
            "DELETE FROM marathon.app_users WHERE id = ANY(%s::uuid[])", (list(users.values()),)
        )
        conn.execute(
            "DELETE FROM marathon.organizations WHERE id = ANY(%s::uuid[])", ([org, foreign],)
        )


def call(w, method, suffix, *, actor="photo", event=None, body=None):
    return w["client"].request(
        method,
        f"/v1/organizer/events/{event or w['event']}/{suffix}",
        headers={"Authorization": f"Bearer {actor}"},
        json=body,
    )


def window(w, state=True, actor="owner"):
    result = call(w, "PUT", "upload-window", actor=actor, body={"isOpen": state})
    assert result.status_code == 200
    return result.json()


def batch(w, actor="photo"):
    bid = str(uuid4())
    result = call(w, "POST", "upload-batches", actor=actor, body={"batchId": bid})
    assert result.status_code == 201
    return bid


def session(w, bid=None):
    bid = bid or batch(w)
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
    response = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid})
    assert response.status_code == 201
    return bid, uid, response.json()


def location(uid, multipart=False):
    key, handle = sql(
        "SELECT object_key,provider_multipart_upload_id FROM marathon.photo_upload_sessions "
        "WHERE id=%s",
        (uid,),
    )[0]
    return {
        "Bucket": "synthetic-originals",
        "Key": key,
        **({"UploadId": handle} if multipart else {}),
    }


# Synthetic P3-004 part checksum: canonical base64 SHA-256 of b"synthetic".
SHA = base64.b64encode(hashlib.sha256(b"synthetic").digest()).decode()
PART = {"contentLength": 9, "checksumSha256": SHA}
PARTS = {"parts": [{"partNumber": 1, "etag": "a" * 32, "checksumSha256": SHA}]}


def metadata(w, uid, *, size=10, etag="", missing=False):
    loc = location(uid)
    w["stub"].add_response(
        "list_objects_v2",
        {"Contents": [] if missing else [{"Key": loc["Key"], "Size": size, "ETag": etag}]},
        {"Bucket": loc["Bucket"], "Prefix": loc["Key"], "MaxKeys": 1},
    )


def completion(w, uid, *, size=10, recovered=False, actor="photo"):
    if not recovered:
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
    metadata(w, uid, size=size)
    return call(w, "POST", f"uploads/{uid}/complete", actor=actor, body=PARTS)


def test_window_changes_audited_idempotent_and_public_event_unchanged(workflow):
    w = workflow
    assert not call(w, "GET", "upload-window").json()["isOpen"]
    before = sql("SELECT status,published_at FROM marathon.events WHERE id=%s", (w["event"],))[0]
    opened = window(w)
    assert opened["changedByMembershipId"] == str(w["members"]["owner"])
    assert window(w) == opened
    window(w, False, "admin")
    audits = sql(
        "SELECT safe_metadata,actor_user_id FROM marathon.audit_events "
        "WHERE event_id=%s AND action='event.upload_window_changed' ORDER BY occurred_at",
        (w["event"],),
    )
    assert audits == [
        ({"is_open": True}, w["users"]["owner"]),
        ({"is_open": False}, w["users"]["admin"]),
    ]
    assert (
        sql("SELECT status,published_at FROM marathon.events WHERE id=%s", (w["event"],))[0]
        == before
    )
    assert call(w, "GET", "", actor="owner").status_code in {200, 307}
    public = w["client"].get(f"/v1/events/{w['event']}")
    assert public.status_code == 200


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_only_owners_admins_change_windows(workflow, actor):
    response = call(workflow, "PUT", "upload-window", actor=actor, body={"isOpen": True})
    assert response.status_code in {403, 404}
    assert sql(
        "SELECT is_open FROM marathon.event_upload_windows WHERE event_id=%s", (workflow["event"],)
    ) == [(False,)]


@pytest.mark.parametrize("actor", ["billing", "viewer", "foreign"])
def test_only_uploaders_create(workflow, actor):
    window(workflow)
    response = call(workflow, "POST", "upload-batches", actor=actor, body={"batchId": str(uuid4())})
    assert response.status_code in {403, 404}


@pytest.mark.parametrize("actor", ["owner", "admin"])
def test_owner_admin_upload_without_assignment(workflow, actor):
    # P4-009 (owner decision, 12 Dec 2026): owners and admins upload to any event of their
    # organization with no event assignment, under the same window and batch ownership.
    w = workflow
    assert not sql(
        "SELECT 1 FROM marathon.event_staff_assignments WHERE membership_id=%s",
        (w["members"][actor],),
    )
    bid = str(uuid4())
    assert call(w, "POST", "upload-batches", actor=actor, body={"batchId": bid}).status_code == 409
    window(w)
    opened = call(w, "PUT", "upload-window", actor="owner", event=w["other"], body={"isOpen": True})
    assert opened.status_code == 200
    for event in (w["event"], w["other"]):
        bid = str(uuid4())
        created = call(w, "POST", "upload-batches", actor=actor, event=event, body={"batchId": bid})
        assert created.status_code == 201, created.text
    assert sql(
        "SELECT uploader_membership_id FROM marathon.photo_upload_batches WHERE id=%s", (bid,)
    ) == [(w["members"][actor],)]
    # Another uploader's batch stays private to its owner.
    theirs = batch(w)
    assert call(w, "GET", f"upload-batches/{theirs}", actor=actor).status_code == 404
    mine = batch(w, actor)
    assert call(w, "GET", f"upload-batches/{mine}").status_code == 404
    # The other organization's event is never reachable.
    foreign = call(
        w,
        "POST",
        "upload-batches",
        actor=actor,
        event=w["foreign_event"],
        body={"batchId": str(uuid4())},
    )
    assert foreign.status_code in {403, 404}


@pytest.mark.parametrize("role", ["billing", "viewer", "photographer"])
def test_owner_demoted_loses_unassigned_upload(workflow, role):
    w = workflow
    window(w)
    sql(
        "UPDATE marathon.organization_memberships SET role=%s WHERE id=%s",
        (role, w["members"]["admin"]),
    )
    response = call(w, "POST", "upload-batches", actor="admin", body={"batchId": str(uuid4())})
    assert response.status_code in {403, 404}


@pytest.mark.parametrize("role", ["manager", "editor", "viewer"])
def test_manager_editor_assignments_cannot_create_or_complete(workflow, role):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    sql(
        "UPDATE marathon.event_staff_assignments SET event_role=%s WHERE membership_id=%s",
        (role, w["members"]["photo"]),
    )
    assert call(w, "POST", "upload-batches", body={"batchId": str(uuid4())}).status_code == 403
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 403


def test_closed_window_blocks_creation_signing_completion_but_allows_abort(workflow):
    w = workflow
    assert call(w, "POST", "upload-batches", body={"batchId": str(uuid4())}).status_code == 409
    window(w)
    bid, uid, _ = session(w)
    window(w, False)
    assert (
        call(
            w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": str(uuid4())}
        ).status_code
        == 409
    )
    assert (
        call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": 1, **PART}).status_code == 409
    )
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 409
    assert call(w, "GET", f"uploads/{uid}").status_code == 200
    w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
    w["stub"].add_client_error(
        "list_parts",
        "NoSuchUpload",
        expected_params={**location(uid, True), "MaxParts": 1},
    )
    assert call(w, "POST", f"uploads/{uid}/abort").json()["status"] == "aborted"
    assert call(w, "POST", f"uploads/{uid}/abort").json()["status"] == "aborted"


def test_idempotency_resume_signed_parts_completion_and_no_billing(workflow, caplog):
    w = workflow
    window(w)
    bid, uid, original = session(w)
    replay = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid})
    assert replay.status_code == 200 and replay.json() == original
    assert call(w, "POST", "upload-batches", body={"batchId": bid}).status_code == 200
    created = sql(
        "SELECT created_at,expires_at FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)
    )[0]
    assert (created[1] - created[0]).total_seconds() == 24 * 3600
    # Simulate an interruption just under 24 hours: same server handle, fresh signed URL.
    sql(
        "UPDATE marathon.photo_upload_sessions SET created_at=now()-interval '23 hours', "
        "expires_at=now()+interval '1 hour' WHERE id=%s",
        (uid,),
    )
    for part in [1, 2, 1]:
        response = call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": part, **PART})
        assert response.status_code == 200
        assert response.json()["expiresIn"] <= 900
        assert "X-Amz-Signature=" in response.json()["url"]
    assert call(w, "GET", f"upload-batches/{bid}").json()["sessions"][0]["id"] == uid
    response = completion(w, uid)
    assert response.status_code == 200 and response.json()["status"] == "completed"
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).json() == response.json()
    assert call(w, "POST", f"uploads/{uid}/abort").status_code == 409
    assert sql("SELECT original_count FROM marathon.photo_upload_batches WHERE id=%s", (bid,)) == [
        (0,)
    ]
    assert sql("SELECT count(*) FROM marathon.photos WHERE event_id=%s", (w["event"],)) == [(0,)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_usage_events WHERE event_id=%s", (w["event"],)
    ) == [(0,)]
    key = location(uid)["Key"]
    assert key not in caplog.text
    assert "X-Amz-Signature" not in caplog.text
    assert key not in str(response.json())


@pytest.mark.parametrize("state", ["assignment", "membership", "user", "organization"])
def test_revoked_authority_cannot_complete_or_resume(workflow, state):
    w = workflow
    window(w)
    bid, uid, _ = session(w)
    statements = {
        "assignment": (
            "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
            w["members"]["photo"],
        ),
        "membership": (
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            w["members"]["photo"],
        ),
        "user": (
            "UPDATE marathon.app_users SET status='disabled' WHERE id=%s",
            w["users"]["photo"],
        ),
        "organization": (
            "UPDATE marathon.organizations SET status='suspended' WHERE id=%s",
            w["org"],
        ),
    }
    statement, value = statements[state]
    sql(statement, (value,))
    for method, path, body in [
        ("POST", f"uploads/{uid}/complete", PARTS),
        ("POST", f"uploads/{uid}/parts", {"partNumber": 1, **PART}),
        ("GET", f"upload-batches/{bid}", None),
        ("POST", f"uploads/{uid}/abort", None),
    ]:
        assert call(w, method, path, body=body).status_code in {401, 403, 404}
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("initiated",)
    ]


@pytest.mark.parametrize("entry", ["get", "batch", "complete", "part", "create"])
def test_expiry_persists_and_cannot_be_extended(workflow, entry):
    w = workflow
    window(w)
    bid, uid, _ = session(w)
    sql(
        "UPDATE marathon.photo_upload_sessions SET created_at=now()-interval '25 hours', "
        "expires_at=now()-interval '1 hour' WHERE id=%s",
        (uid,),
    )
    w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
    w["stub"].add_client_error(
        "list_parts",
        "NoSuchUpload",
        expected_params={**location(uid, True), "MaxParts": 1},
    )
    method, path, body = {
        "get": ("GET", f"uploads/{uid}", None),
        "batch": ("GET", f"upload-batches/{bid}", None),
        "complete": ("POST", f"uploads/{uid}/complete", PARTS),
        "part": ("POST", f"uploads/{uid}/parts", {"partNumber": 1, **PART}),
        "create": ("POST", f"upload-batches/{bid}/sessions", {"uploadId": uid}),
    }[entry]
    result = call(w, method, path, body=body)
    assert result.status_code == (409 if entry in {"complete", "part"} else 200)
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("expired",)
    ]


def test_expiry_provider_failure_still_denies_and_persists(workflow):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    sql(
        "UPDATE marathon.photo_upload_sessions SET created_at=now()-interval '25 hours', "
        "expires_at=now()-interval '1 hour' WHERE id=%s",
        (uid,),
    )
    w["stub"].add_client_error(
        "abort_multipart_upload", "ServiceUnavailable", expected_params=location(uid, True)
    )
    assert (
        call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": 1, **PART}).status_code == 409
    )
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("expired",)
    ]


@pytest.mark.parametrize(
    "actor,event_key",
    [("second", "event"), ("foreign", "foreign_event"), ("photo", "other"), ("foreign", "event")],
)
def test_two_tenant_cross_event_and_other_uploader_denied(workflow, actor, event_key):
    w = workflow
    window(w)
    bid, uid, _ = session(w)
    # Even an assignment in the second same-tenant event cannot address first-event rows.
    sql(
        "INSERT INTO marathon.event_staff_assignments"
        "(organization_id,event_id,membership_id,event_role) "
        "VALUES (%s,%s,%s,'photographer')",
        (w["org"], w["other"], w["members"]["photo"]),
    )
    for method, path, body in [
        ("GET", f"upload-batches/{bid}", None),
        ("GET", f"uploads/{uid}", None),
        ("POST", f"uploads/{uid}/complete", PARTS),
        ("POST", f"uploads/{uid}/parts", {"partNumber": 1, **PART}),
        ("POST", f"uploads/{uid}/abort", None),
        ("POST", f"upload-batches/{bid}/sessions", {"uploadId": str(uuid4())}),
    ]:
        result = call(w, method, path, body=body, actor=actor, event=w[event_key])
        assert result.status_code in {403, 404, 409}
        assert location(uid)["Key"] not in result.text


def test_2000_session_capacity_counts_aborted_expired_and_prevents_2001(workflow):
    w = workflow
    window(w)
    bid = batch(w)
    # Populate 1999 independent server-generated handles in the real database,
    # then exercise the exact boundary through the API/S3 adapter.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO marathon.photo_upload_sessions "
                "(id,organization_id,event_id,upload_batch_id,object_key,status,expires_at) "
                "VALUES (%s,%s,%s,%s,%s,'aborted',now()+interval '24 hours')",
                [
                    (
                        uuid4(),
                        w["org"],
                        w["event"],
                        bid,
                        generate_key(w["org"], w["event"], Namespace.ORIGINALS),
                    )
                    for _ in range(1999)
                ],
            )
    session(w, bid)
    result = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": str(uuid4())})
    assert result.status_code == 409
    read = call(w, "GET", f"upload-batches/{bid}")
    assert read.status_code == 200 and len(read.json()["sessions"]) == 2000
    assert read.json()["originalCount"] == 0


def test_concurrent_duplicate_batch_creation(workflow):
    w = workflow
    window(w)
    bid = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: call(w, "POST", "upload-batches", body={"batchId": bid}), range(2))
        )
    assert sorted(r.status_code for r in results) == [200, 201]
    assert results[0].json() == results[1].json()


def test_completion_recovers_s3_success_after_database_rollback(workflow):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    assert completion(w, uid, recovered=True).status_code == 200


@pytest.mark.parametrize("size", [0, uploads.MAX_ORIGINAL_BYTES + 1])
def test_empty_oversized_receipts_not_completed_or_billed(workflow, size):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    assert completion(w, uid, size=size).status_code == 409
    assert sql("SELECT completed_at FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        (None,)
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"parts": []},
        {"parts": [{"partNumber": 0, "etag": "a" * 32, "checksumSha256": SHA}]},
        {"parts": [{"partNumber": 1, "etag": "secret", "checksumSha256": SHA}]},
        {"parts": PARTS["parts"] * 2},
        {"parts": [{"partNumber": n, "etag": "a" * 32, "checksumSha256": SHA} for n in [2, 1]]},
        {**PARTS, "objectKey": "forged"},
    ],
)
def test_invalid_completion_payloads_do_not_contact_provider(workflow, body):
    window(workflow)
    assert call(workflow, "POST", f"uploads/{uuid4()}/complete", body=body).status_code == 422


def test_local_storage_fails_closed_without_session_or_direct_upload(workflow, monkeypatch):
    w = workflow
    from marathon_api.storage import create_storage

    monkeypatch.setattr(uploads, "create_storage", create_storage)
    window(w)
    bid = batch(w)
    assert (
        call(
            w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": str(uuid4())}
        ).status_code
        == 503
    )
    assert sql(
        "SELECT count(*) FROM marathon.photo_upload_sessions WHERE upload_batch_id=%s", (bid,)
    ) == [(0,)]


def test_provider_creation_failure_is_safe_and_retryable(workflow, caplog):
    w = workflow
    window(w)
    bid = batch(w)
    uid = str(uuid4())
    w["stub"].add_client_error(
        "create_multipart_upload", "ServiceUnavailable", "private diagnostics"
    )
    response = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid})
    assert response.status_code == 503
    assert "private diagnostics" not in response.text + caplog.text
    assert sql("SELECT count(*) FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [(0,)]


def test_aborted_session_is_terminal_and_session_uuid_cannot_move_batches(workflow):
    w = workflow
    window(w)
    bid, uid, _ = session(w)
    w["stub"].add_response("abort_multipart_upload", {}, location(uid, True))
    w["stub"].add_client_error(
        "list_parts",
        "NoSuchUpload",
        expected_params={**location(uid, True), "MaxParts": 1},
    )
    assert call(w, "POST", f"uploads/{uid}/abort").json()["status"] == "aborted"
    assert (
        call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": 1, **PART}).status_code == 409
    )
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 409
    replay = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid})
    assert replay.status_code == 200 and replay.json()["status"] == "aborted"
    other = batch(w)
    assert (
        call(w, "POST", f"upload-batches/{other}/sessions", body={"uploadId": uid}).status_code
        == 409
    )


def test_invisible_uuid_conflicts_have_no_provider_side_effects(workflow):
    w = workflow
    window(w)
    bid, uid, _ = session(w)
    sql(
        "UPDATE marathon.event_upload_windows SET is_open=true, changed_at=now(), "
        "changed_by_membership_id=%s WHERE event_id=%s",
        (w["members"]["foreign"], w["foreign_event"]),
    )
    response = call(
        w,
        "POST",
        "upload-batches",
        event=w["foreign_event"],
        actor="foreign",
        body={"batchId": bid},
    )
    assert response.status_code == 409
    foreign_batch = str(uuid4())
    assert (
        call(
            w,
            "POST",
            "upload-batches",
            event=w["foreign_event"],
            actor="foreign",
            body={"batchId": foreign_batch},
        ).status_code
        == 201
    )
    response = call(
        w,
        "POST",
        f"upload-batches/{foreign_batch}/sessions",
        event=w["foreign_event"],
        actor="foreign",
        body={"uploadId": uid},
    )
    assert response.status_code == 409
    assert sql("SELECT count(*) FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [(1,)]


def test_concurrent_duplicate_session_creation_contacts_provider_once(workflow):
    w = workflow
    window(w)
    bid, uid = batch(w), str(uuid4())
    w["stub"].add_response("create_multipart_upload", {"UploadId": uuid4().hex})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid}),
                range(2),
            )
        )
    assert sorted(r.status_code for r in results) == [200, 201]
    assert results[0].json() == results[1].json()


def test_2000_file_batch_has_independent_persistent_multipart_sessions(workflow):
    w = workflow
    window(w)
    bid = batch(w)
    ids = [str(uuid4()) for _ in range(2000)]
    for uid in ids:
        w["stub"].add_response("create_multipart_upload", {"UploadId": uuid4().hex})
        result = call(w, "POST", f"upload-batches/{bid}/sessions", body={"uploadId": uid})
        assert result.status_code == 201
    result = call(w, "GET", f"upload-batches/{bid}")
    assert {item["id"] for item in result.json()["sessions"]} == set(ids)
    assert sql(
        "SELECT count(DISTINCT object_key), count(DISTINCT provider_multipart_upload_id) "
        "FROM marathon.photo_upload_sessions WHERE upload_batch_id=%s",
        (bid,),
    ) == [(2000, 2000)]
    assert result.json()["originalCount"] == 0


def test_resume_uses_persistent_state_in_a_new_application_instance(workflow):
    w = workflow
    window(w)
    _, uid, original = session(w)
    context = w["client"].app.state.context
    app = create_app(context.config, verifier=context.staff_verifier)
    with TestClient(app, base_url="https://testserver") as restarted:
        response = restarted.get(
            f"/v1/organizer/events/{w['event']}/uploads/{uid}",
            headers={"Authorization": "Bearer photo"},
        )
        assert response.status_code == 200 and response.json() == original
        signed = restarted.post(
            f"/v1/organizer/events/{w['event']}/uploads/{uid}/parts",
            headers={"Authorization": "Bearer photo"},
            json={"partNumber": 1, **PART},
        )
        assert signed.status_code == 200 and "X-Amz-Signature=" in signed.json()["url"]


def test_provider_completion_failure_can_retry_without_billable_state(workflow):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    metadata(w, uid, missing=True)
    w["stub"].add_client_error("complete_multipart_upload", "ServiceUnavailable")
    assert call(w, "POST", f"uploads/{uid}/complete", body=PARTS).status_code == 503
    assert sql("SELECT status FROM marathon.photo_upload_sessions WHERE id=%s", (uid,)) == [
        ("initiated",)
    ]
    assert completion(w, uid).status_code == 200


@pytest.mark.parametrize(
    "resource", ["identity", "organization", "membership", "assignment", "event"]
)
def test_completion_holds_authorization_locks_through_provider_call(
    workflow, monkeypatch, resource
):
    w = workflow
    window(w)
    _, uid, _ = session(w)
    entered, release = ThreadEvent(), ThreadEvent()
    original = S3Storage.complete_multipart

    def pause(storage, handle, parts):
        entered.set()
        assert release.wait(5)
        return original(storage, handle, parts)

    monkeypatch.setattr(S3Storage, "complete_multipart", pause)
    statements = {
        "identity": (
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
        "event": ("SELECT id FROM marathon.events WHERE id=%s FOR NO KEY UPDATE", w["event"]),
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(completion, w, uid)
        try:
            assert entered.wait(5)
            statement, value = statements[resource]
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
                conn.execute("SET LOCAL lock_timeout='100ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    conn.execute(statement, (value,))
                conn.rollback()
        finally:
            release.set()
        assert future.result(timeout=10).status_code == 200


@pytest.mark.parametrize("part", [0, 6, True, "1"])
def test_invalid_part_numbers_do_not_contact_storage(workflow, part):
    window(workflow)
    assert (
        call(
            workflow, "POST", f"uploads/{uuid4()}/parts", body={"partNumber": part, **PART}
        ).status_code
        == 422
    )


def test_client_identity_keys_and_non_uuid4_ids_are_rejected(workflow):
    w = workflow
    window(w)
    for extra in [
        "objectKey",
        "providerMultipartUploadId",
        "organizationId",
        "uploaderMembershipId",
    ]:
        assert (
            call(
                w, "POST", "upload-batches", body={"batchId": str(uuid4()), extra: "forged"}
            ).status_code
            == 422
        )
    assert (
        call(
            w, "POST", "upload-batches", body={"batchId": "10000000-0000-1000-8000-000000000001"}
        ).status_code
        == 422
    )


def owner_session(w, actor, bid):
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
        w, "POST", f"upload-batches/{bid}/sessions", actor=actor, body={"uploadId": uid}
    )
    assert response.status_code == 201, response.text
    return uid


@pytest.mark.parametrize("actor", ["owner", "admin"])
def test_owner_admin_sign_parts_and_obey_closed_window(workflow, actor):
    # P4-009 QA: part signing and the closed window apply to owners and admins after
    # batch creation exactly as to photographers.
    w = workflow
    window(w)
    bid = batch(w, actor)
    uid = owner_session(w, actor, bid)
    signed = call(w, "POST", f"uploads/{uid}/parts", actor=actor, body={"partNumber": 1, **PART})
    assert signed.status_code == 200 and "X-Amz-Signature=" in signed.json()["url"]
    photographer = call(w, "POST", f"uploads/{uid}/parts", body={"partNumber": 1, **PART})
    assert photographer.status_code in {403, 404}
    window(w, False)
    new = call(
        w, "POST", f"upload-batches/{bid}/sessions", actor=actor, body={"uploadId": str(uuid4())}
    )
    assert new.status_code == 409
    part = call(w, "POST", f"uploads/{uid}/parts", actor=actor, body={"partNumber": 1, **PART})
    assert part.status_code == 409
    assert call(w, "POST", f"uploads/{uid}/complete", actor=actor, body=PARTS).status_code == 409
    window(w)
    assert completion(w, uid, actor=actor).status_code == 200


@pytest.mark.parametrize("actor", ["billing", "viewer"])
def test_billing_viewer_cannot_touch_owner_upload(workflow, actor):
    w = workflow
    window(w)
    bid = batch(w, "owner")
    uid = owner_session(w, "owner", bid)
    part = call(w, "POST", f"uploads/{uid}/parts", actor=actor, body={"partNumber": 1, **PART})
    assert part.status_code in {403, 404}
    new = call(
        w, "POST", f"upload-batches/{bid}/sessions", actor=actor, body={"uploadId": str(uuid4())}
    )
    assert new.status_code in {403, 404}


def test_demoted_admin_cannot_sign_parts(workflow):
    w = workflow
    window(w)
    uid = owner_session(w, "admin", batch(w, "admin"))
    sql(
        "UPDATE marathon.organization_memberships SET role='viewer' WHERE id=%s",
        (w["members"]["admin"],),
    )
    part = call(w, "POST", f"uploads/{uid}/parts", actor="admin", body={"partNumber": 1, **PART})
    assert part.status_code in {403, 404}
