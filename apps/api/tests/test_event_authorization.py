"""P2-020: real lock waits, both authority orders, and transactional event audits."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event as Signal
from uuid import uuid4

import psycopg
import pytest
from conftest import ORG_A
from db_races import database_wait, event_staff_race, locked_race
from sqlalchemy import event, text
from test_admin import platform_admin  # noqa: F401 -- real suspension API fixture
from test_events import PNG, create, events_client, headers, sql  # noqa: F401
from test_staff_onboarding import SubjectVerifier

from marathon_api.audit import record_audit
from marathon_api.auth import resolve_staff
from marathon_api.onboarding import staff_transaction

OPERATIONS = (
    "create",
    "edit",
    "status",
    "logo",
    "cover",
    "create_race",
    "edit_race",
    "create_checkpoint",
    "edit_checkpoint",
)
WITHDRAWALS = ("revoke", "demote", "disable", "suspend")


@pytest.fixture
def workspace(request):
    request.getfixturevalue("platform_admin")
    client = request.getfixturevalue("events_client")
    uid, mid, subject = uuid4(), uuid4(), uuid4().hex
    sql(
        "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES (%s,%s,%s)",
        (uid, subject, f"event-{subject}@example.invalid"),
    )
    sql(
        "INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'admin','active')",
        (mid, ORG_A, uid),
    )
    client.app.state.context = replace(
        client.app.state.context, staff_verifier=SubjectVerifier({subject})
    )
    eid = create(client, startsAt="2026-12-01T05:00:00Z").json()["id"]
    base = f"/v1/organizer/events/{eid}"
    race = client.post(
        f"{base}/races", headers=headers(), json={"code": "synthetic", "name": "Original"}
    )
    assert race.status_code == 201
    rid = race.json()["id"]
    checkpoint = client.post(
        f"{base}/races/{rid}/checkpoints", headers=headers(), json={"name": "Original"}
    )
    assert checkpoint.status_code == 201
    cid, new_id = checkpoint.json()["id"], uuid4()

    def mutate(operation, token=subject):
        auth = headers(token)
        if operation == "create":
            return create(client, token=token, id=str(new_id))
        if operation == "edit":
            return client.patch(
                base, headers=auth, json={"name": "Changed", "brandPrimaryColor": "#123abc"}
            )
        if operation == "status":
            return client.post(f"{base}/status", headers=auth, json={"status": "published"})
        if operation in {"logo", "cover"}:
            return client.put(
                f"{base}/branding/{operation}",
                headers={**auth, "Content-Type": "image/png"},
                content=PNG,
            )
        if operation == "create_race":
            return client.post(
                f"{base}/races", headers=auth, json={"code": "new-race", "name": "Changed"}
            )
        if operation == "edit_race":
            return client.patch(f"{base}/races/{rid}", headers=auth, json={"name": "Changed"})
        if operation == "create_checkpoint":
            return client.post(
                f"{base}/races/{rid}/checkpoints", headers=auth, json={"name": "Changed"}
            )
        return client.patch(f"{base}/checkpoints/{cid}", headers=auth, json={"name": "Changed"})

    def withdraw(kind):
        if kind == "disable":
            with client.app.state.context.db.identity.begin() as connection:
                connection.execute(
                    text("UPDATE marathon.app_users SET status='disabled' WHERE id=:id"),
                    {"id": uid},
                )
            return 200
        if kind == "suspend":
            return client.post(
                f"/v1/admin/organizations/{ORG_A}/status",
                headers=headers("platform-admin"),
                json={"status": "suspended"},
            ).status_code
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            headers=headers(),
            json={"status": "revoked"} if kind == "revoke" else {"role": "viewer"},
        ).status_code

    def snapshot():
        # Exact rows, including publication/branding fields and audit IDs, not response mocks.
        return tuple(
            sql(f"SELECT to_jsonb(t) FROM marathon.{table} t WHERE {where} ORDER BY id", params)
            for table, where, params in (
                ("events", "id IN (%s,%s)", (eid, new_id)),
                ("event_races", "event_id=%s", (eid,)),
                ("event_checkpoints", "event_id=%s", (eid,)),
                ("audit_events", "event_id IN (%s,%s)", (eid, new_id)),
            )
        )

    def audits():
        return sql("SELECT id FROM marathon.audit_events WHERE actor_user_id=%s", (uid,))

    try:
        yield client, mutate, withdraw, snapshot, audits, (eid, rid, cid)
    finally:
        sql("UPDATE marathon.organizations SET status='active' WHERE id=%s", (ORG_A,))
        sql(
            "DELETE FROM marathon.audit_events WHERE actor_user_id=%s OR resource_id=%s", (uid, mid)
        )
        sql("DELETE FROM marathon.organization_memberships WHERE id=%s", (mid,))
        sql("DELETE FROM marathon.app_users WHERE id=%s", (uid,))


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("withdrawal", WITHDRAWALS)
@pytest.mark.parametrize("authority_first", [True, False])
def test_event_authority_serializes_through_commit(
    workspace, operation, withdrawal, authority_first
):
    client, mutate, withdraw, snapshot, audits, _ = workspace
    before = snapshot()

    def write():
        return mutate(operation).status_code

    def remove():
        return withdraw(withdrawal)

    first_kind = "organization"
    if withdrawal == "disable":
        first_kind = "identity_disable" if authority_first else "identity_share"
    elif withdrawal == "suspend" and authority_first:
        first_kind = "status"
    results = locked_race(
        client, *((remove, write) if authority_first else (write, remove)), first_kind=first_kind
    )
    success = 201 if operation.startswith("create") else 200
    denial = 401 if withdrawal == "disable" else 403
    assert results == ((200, denial) if authority_first else (success, 200))
    assert len(audits()) == int(not authority_first)
    if authority_first:
        assert snapshot() == before
    else:
        assert snapshot()[:3] != before[:3]
    after = snapshot()
    assert mutate(operation).status_code in {denial, 404}
    assert snapshot() == after


@pytest.mark.parametrize("operation", OPERATIONS)
def test_event_failure_after_audit_insert_rolls_back(workspace, monkeypatch, operation):
    import marathon_api.routers.events as router

    _, mutate, _, snapshot, audits, _ = workspace
    before = snapshot()
    original = router.record_audit

    def insert_then_fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("Synthetic failure after event audit INSERT")

    with monkeypatch.context() as patch:
        patch.setattr(router, "record_audit", insert_then_fail)
        assert mutate(operation).status_code == 500
    assert snapshot() == before
    assert audits() == []
    assert mutate(operation).status_code == (201 if operation.startswith("create") else 200)
    assert len(audits()) == 1


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("withdrawal", WITHDRAWALS)
def test_authority_and_audit_remain_uncommitted_together(workspace, operation, withdrawal):
    client, mutate, withdraw, _, audits, _ = workspace
    tag, pids = f"p2_020_{uuid4().hex}", {}
    acquired, release = Signal(), Signal()
    engines = (client.app.state.context.db.app, client.app.state.context.db.identity)

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "marathon.lock_mutation_identity(" in statement:
            pids["identity"] = conn.connection.driver_connection.info.backend_pid
        if "INSERT INTO marathon.audit_events" in statement and not acquired.is_set():
            pids["tenant"] = conn.connection.driver_connection.info.backend_pid
            acquired.set()
            assert release.wait(timeout=20)

    for engine in engines:
        event.listen(engine, "before_cursor_execute", label, retval=True)
        event.listen(engine, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                write = pool.submit(mutate, operation)
                assert acquired.wait(timeout=10)
                # INSERT has executed, but neither audit nor mutation has committed.
                assert audits() == []
                remove = pool.submit(withdraw, withdrawal)
                database_wait(
                    pids["identity" if withdrawal == "disable" else "tenant"], tag, remove
                )
            finally:
                release.set()
            assert write.result(timeout=20).status_code == (
                201 if operation.startswith("create") else 200
            )
            assert remove.result(timeout=20) == 200
    finally:
        release.set()
        for engine in engines:
            event.remove(engine, "before_cursor_execute", label)
            event.remove(engine, "after_cursor_execute", pause)
    assert len(audits()) == 1
    assert mutate(operation).status_code in {401, 403, 404}


@pytest.mark.parametrize("operation", [op for op in OPERATIONS if op != "create"])
@pytest.mark.parametrize("withdrawal", WITHDRAWALS)
def test_authority_retained_while_waiting_for_resource(workspace, operation, withdrawal):
    client, mutate, withdraw, _, audits, (eid, rid, cid) = workspace
    tag, pids = f"p2_020_{uuid4().hex}", {}
    engines = (client.app.state.context.db.app, client.app.state.context.db.identity)

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def remember(conn, cursor, statement, parameters, context, executemany):
        if "marathon.lock_mutation_identity(" in statement:
            pids["identity"] = conn.connection.driver_connection.info.backend_pid
        if "FROM marathon.organizations" in statement and "FOR NO KEY UPDATE" in statement:
            pids["organization"] = conn.connection.driver_connection.info.backend_pid

    # Simulate an earlier resource writer, including the event FK wait on race creation.
    table, resource = (
        ("event_races", rid)
        if operation in {"edit_race", "create_checkpoint"}
        else ("event_checkpoints", cid)
        if operation == "edit_checkpoint"
        else ("events", eid)
    )
    for engine in engines:
        event.listen(engine, "before_cursor_execute", label, retval=True)
        event.listen(engine, "after_cursor_execute", remember)
    try:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as blocker:
            assert blocker.info.dbname.startswith("marathon_photo_test_")
            blocker.execute(f"SELECT id FROM marathon.{table} WHERE id=%s FOR UPDATE", (resource,))
            with ThreadPoolExecutor(max_workers=2) as pool:
                try:
                    write = pool.submit(mutate, operation)
                    database_wait(blocker.info.backend_pid, tag, write)
                    remove = pool.submit(withdraw, withdrawal)
                    database_wait(
                        pids["identity" if withdrawal == "disable" else "organization"], tag, remove
                    )
                finally:
                    blocker.rollback()
                assert write.result(timeout=20).status_code == (
                    201 if operation.startswith("create") else 200
                )
                assert remove.result(timeout=20) == 200
    finally:
        for engine in engines:
            event.remove(engine, "before_cursor_execute", label)
            event.remove(engine, "after_cursor_execute", remember)
    assert len(audits()) == 1
    assert mutate(operation).status_code in {401, 403, 404}


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("token", ["photographer-a", "owner-b"])
def test_event_mutation_capabilities_and_tenant_isolation(workspace, operation, token):
    _, mutate, _, snapshot, audits, _ = workspace
    before = snapshot()
    assert mutate(operation, token).status_code in {403, 404}
    assert snapshot() == before
    assert audits() == []


@pytest.mark.parametrize("event_first", [True, False])
def test_organization_guard_still_permits_earlier_resource_writer_fk(workspace, event_first):
    """Retain P2-019's adversarial event/org cycle probe for other resource writers.

    Hardened event APIs now serialize before resource locks. This deliberately models
    an earlier event holder without that guard, proving NO KEY UPDATE is still needed
    for FK compatibility rather than relying only on the new early serialization.
    """
    client, _, _, _, _, (eid, _, _) = workspace
    db = client.app.state.context.db
    actor = resolve_staff(db, "owner-a")

    def audit(session):
        record_audit(
            session,
            organization_id=ORG_A,
            actor_user_id=actor.user_id,
            event_id=eid,
            action="event.updated",
            resource_type="event",
            resource_id=eid,
        )

    def earlier_resource_writer():
        with db.tenant(ORG_A) as session:
            session.execute(
                text("SELECT id FROM marathon.events WHERE id=:id FOR UPDATE"), {"id": eid}
            )
            # Audit INSERT obtains both organization and event FK KEY SHARE locks.
            audit(session)
        return True

    def guarded_writer():
        with staff_transaction(db, actor, ORG_A) as (session, _):
            audit(session)
        return True

    assert event_staff_race(
        client, earlier_resource_writer, guarded_writer, event_first=event_first
    ) == (True, True)
