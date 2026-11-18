"""Independent-review regressions: backend loss, ticket isolation and bounded admission."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import monotonic
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_OTHER, ORG_A, ORG_B
from db_races import database_wait
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_admin import platform_admin  # noqa: F401
from test_event_authorization import OPERATIONS, workspace  # noqa: F401
from test_events import create, events_client  # noqa: F401
from test_staff import headers, invite, sql
from test_staff_onboarding import accept, onboarding  # noqa: F401


@pytest.fixture(params=[*OPERATIONS, "membership", "invitation", "assignment", "acceptance"])
def guarded_case(request):
    operation = request.param
    if operation in OPERATIONS:
        client, mutate_event, _, snapshot, _, _ = request.getfixturevalue("workspace")
        subject = next(iter(client.app.state.context.staff_verifier.subjects))

        def mutate():
            return mutate_event(operation)

    else:
        client, invitation, _, _ = request.getfixturevalue("onboarding")
        mid, subject, _ = invitation("viewer" if operation == "acceptance" else "admin")
        target, target_subject, email = invitation()
        assert accept(client, target, target_subject).status_code == 200
        if operation != "acceptance":
            assert accept(client, mid, subject).status_code == 200
        if operation == "invitation":
            assert (
                client.patch(
                    f"/v1/organizer/organizations/{ORG_A}/members/{target}",
                    headers=headers(),
                    json={"status": "revoked"},
                ).status_code
                == 200
            )

        def mutate():
            if operation == "acceptance":
                return accept(client, mid, subject)
            if operation == "invitation":
                return invite(client, email, "viewer", subject)
            if operation == "assignment":
                return client.put(
                    f"/v1/organizer/events/{EVENT_OTHER}/staff/{target}",
                    headers=headers(subject),
                    json={"eventRole": "photographer"},
                )
            return client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/{target}",
                headers=headers(subject),
                json={"role": "viewer"},
            )

        def snapshot():
            return tuple(
                sql(
                    f"SELECT to_jsonb(t) FROM marathon.{table} t WHERE {where} ORDER BY id",
                    ([UUID(mid), UUID(target)],),
                )
                for table, where in (
                    ("organization_memberships", "id=ANY(%s)"),
                    ("event_staff_assignments", "membership_id=ANY(%s)"),
                    ("audit_events", "resource_id=ANY(%s)"),
                )
            )

    uid = sql("SELECT id FROM marathon.app_users WHERE auth_subject=%s", (subject,))[0][0]

    def disable():
        with client.app.state.context.db.identity.begin() as connection:
            connection.execute(
                text("UPDATE marathon.app_users SET status='disabled' WHERE id=:id"), {"id": uid}
            )
        return 200

    return client, mutate, disable, snapshot


@pytest.mark.parametrize("terminated", ["issuer", "tenant"])
def test_backend_loss_after_audit_cannot_release_authority_only(guarded_case, terminated):
    client, mutate, disable, snapshot = guarded_case
    before = snapshot()
    held, release = Event(), Event()
    tag, pids = f"guard_loss_{uuid4().hex}", {}
    engines = (client.app.state.context.db.app, client.app.state.context.db.identity)

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "marathon.issue_mutation_identity_ticket(" in statement:
            pids["issuer"] = conn.connection.driver_connection.info.backend_pid
        if "INSERT INTO marathon.audit_events" in statement and not held.is_set():
            pids["tenant"] = conn.connection.driver_connection.info.backend_pid
            held.set()
            assert release.wait(timeout=20)

    for engine in engines:
        event.listen(engine, "before_cursor_execute", label, retval=True)
        event.listen(engine, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                write = pool.submit(mutate)
                assert held.wait(timeout=10)
                assert snapshot() == before  # Neither state nor audit is visible yet.
                assert pids["issuer"] != pids["tenant"]
                with psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True) as observer:
                    assert observer.info.dbname.startswith("marathon_photo_test_")
                    assert observer.execute(
                        "SELECT pg_terminate_backend(%s)", (pids[terminated],)
                    ).fetchone() == (True,)
                removed = pool.submit(disable)
                if terminated == "issuer":
                    # Former two-transaction guard let disabling commit here. The
                    # identity lock is now owned by the tenant backend and survives.
                    database_wait(pids["tenant"], tag, removed)
                else:
                    # Losing the lock-owning backend also destroys the mutation/audit.
                    assert removed.result(timeout=5) == 200
                    assert not write.done()
            finally:
                release.set()
            response = write.result(timeout=20)
            assert removed.result(timeout=10) == 200
    finally:
        release.set()
        for engine in engines:
            event.remove(engine, "before_cursor_execute", label)
            event.remove(engine, "after_cursor_execute", pause)
    if terminated == "issuer":
        assert response.status_code in {200, 201}
        assert snapshot() != before
    else:
        assert response.status_code == 503
        assert snapshot() == before
    assert mutate().status_code == 401


def issue_ticket(db, session, subject="owner-a", org=ORG_A, **changes):
    target = session.execute(
        text("SELECT pg_backend_pid(), pg_current_xact_id()::text, session_user")
    ).one()
    values = {
        "subject": subject,
        "org": org,
        "pid": target[0],
        "xid": target[1],
        "login": target[2],
    }
    values.update(changes)
    with db.identity.begin() as connection:
        return connection.scalar(
            text(
                "SELECT marathon.issue_mutation_identity_ticket("
                ":subject,:org,:pid,CAST(:xid AS xid8),CAST(:login AS name))"
            ),
            values,
        )


@pytest.mark.parametrize(
    "mismatch", ["random", "organization", "backend", "transaction", "expired", "subject", "login"]
)
def test_identity_tickets_cannot_be_forged_rebound_or_replayed(request, mismatch):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    uid = sql("SELECT id FROM marathon.app_users WHERE auth_subject='owner-a'")[0][0]
    try:
        with db.tenant(ORG_A) as session:
            ticket = issue_ticket(db, session)
            if mismatch == "random":
                ticket = uuid4()
            elif mismatch in {"organization", "backend", "transaction", "expired", "login"}:
                column, value = {
                    "organization": ("organization_id", ORG_B),
                    "backend": ("backend_pid", -1),
                    "transaction": ("transaction_id", "1"),
                    "expired": ("expires_at", "2000-01-01T00:00:00Z"),
                    "login": ("app_login", "marathon_identity_role"),
                }[mismatch]
                # Test admin corrupts an otherwise valid ticket; no API role can.
                sql(
                    f"UPDATE marathon.mutation_identity_tickets SET {column}=%s WHERE id=%s",
                    (value, ticket),
                )
            else:
                sql(
                    "UPDATE marathon.app_users SET auth_subject='synthetic-rebound' WHERE id=%s",
                    (uid,),
                )
            # Client-set identity GUCs and known actor UUIDs confer no authority.
            session.execute(
                text("SELECT set_config('marathon.actor_user_id',:id,true)"), {"id": str(uid)}
            )
            with pytest.raises(DBAPIError) as error:
                session.execute(
                    text("SELECT marathon.lock_mutation_identity(:ticket)"), {"ticket": ticket}
                )
            assert error.value.orig.sqlstate == "28000"
            session.rollback()
    finally:
        sql("UPDATE marathon.app_users SET auth_subject='owner-a' WHERE id=%s", (uid,))


def test_ticket_single_use_and_transaction_binding(request):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    with db.tenant(ORG_A) as session:
        ticket = issue_ticket(db, session)
        assert session.scalar(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
        with pytest.raises(DBAPIError) as error:
            session.execute(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
        assert error.value.orig.sqlstate == "28000"
        session.rollback()  # Restores the ticket, but the original xid cannot return.
    with db.tenant(ORG_A) as session:
        with pytest.raises(DBAPIError) as error:
            session.execute(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
        assert error.value.orig.sqlstate == "28000"
        session.rollback()


@pytest.mark.parametrize("principal", ["app", "identity"])
def test_function_callers_and_private_tables_are_restricted(request, principal):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    engine = getattr(db, principal)
    statements = [
        "SELECT * FROM marathon.mutation_identity_tickets",
        "SET ROLE marathon_mutation_guard",
        "SELECT marathon.issue_mutation_identity_ticket('owner-a',"
        "'10000000-0000-4000-8000-000000000001',pg_backend_pid(),pg_current_xact_id(),session_user)"
        if principal == "app"
        else "SELECT marathon.lock_mutation_identity(gen_random_uuid())",
    ]
    if principal == "app":
        statements += [
            "SELECT * FROM marathon.app_users",
            "UPDATE marathon.app_users SET status='active'",
        ]
    for statement in statements:
        with engine.connect() as connection:
            with pytest.raises(DBAPIError) as error:
                connection.execute(text(statement))
            assert error.value.orig.sqlstate == "42501"
    # SET ROLE by a privileged harness session cannot impersonate a permitted LOGIN.
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as connection:
        connection.execute("SET LOCAL ROLE marathon_app_role")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT marathon.lock_mutation_identity(gen_random_uuid())")


def test_temp_objects_and_fake_actor_context_do_not_replace_identity(request):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    uid = sql("SELECT id FROM marathon.app_users WHERE auth_subject='owner-a'")[0][0]
    try:
        with db.tenant(ORG_A) as session:
            ticket = issue_ticket(db, session)
            session.execute(
                text(
                    "CREATE TEMP TABLE app_users(id uuid,status text,auth_subject text) "
                    "ON COMMIT DROP"
                )
            )
            session.execute(
                text("INSERT INTO pg_temp.app_users VALUES (:id,'active','owner-a')"), {"id": uid}
            )
            session.execute(text("SET LOCAL search_path = pg_temp, marathon, pg_catalog"))
            sql("UPDATE marathon.app_users SET status='disabled' WHERE id=%s", (uid,))
            with pytest.raises(DBAPIError) as error:
                session.execute(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
            assert error.value.orig.sqlstate == "28000"
            session.rollback()
    finally:
        sql("UPDATE marathon.app_users SET status='active' WHERE id=%s", (uid,))


@pytest.mark.parametrize("role", ["photographer", "viewer", "billing"])
@pytest.mark.parametrize("operation", ["create", "membership", "assignment"])
def test_low_privilege_capability_denied_before_any_blocking_guard(request, role, operation):
    client, invitation, _, _ = request.getfixturevalue("onboarding")
    mid, subject, _ = invitation(role)
    assert accept(client, mid, subject).status_code == 200
    locks = []
    db = client.app.state.context.db

    def observe(conn, cursor, statement, parameters, context, executemany):
        if "FOR NO KEY UPDATE" in statement or "marathon.lock_mutation_identity(" in statement:
            locks.append(True)

    def call():
        if operation == "create":
            return create(client, token=subject)
        if operation == "membership":
            return client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/12000000-0000-4000-8000-000000000003",
                headers=headers(subject),
                json={"role": "viewer"},
            )
        return client.put(
            f"/v1/organizer/events/{EVENT_OTHER}/staff/{mid}",
            headers=headers(subject),
            json={"eventRole": "viewer"},
        )

    event.listen(db.app, "before_cursor_execute", observe)
    try:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as blocker:
            blocker.execute(
                "SELECT id FROM marathon.organizations WHERE id=%s FOR NO KEY UPDATE", (ORG_A,)
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                assert pool.submit(call).result(timeout=1.5).status_code == 403
            assert not locks
    finally:
        event.remove(db.app, "before_cursor_execute", observe)


@pytest.mark.parametrize("operation", ["create", "membership", "acceptance"])
def test_bounded_wait_rolls_back_and_returns_safe_problem(request, operation):
    if operation == "acceptance":
        client, invitation, _, _ = request.getfixturevalue("onboarding")
        mid, subject, _ = invitation("viewer")

        def call():
            return accept(client, mid, subject)
    else:
        client = request.getfixturevalue("events_client")
        call = (
            (lambda: create(client))
            if operation == "create"
            else lambda: client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/12000000-0000-4000-8000-000000000003",
                headers=headers(),
                json={"role": "viewer"},
            )
        )
    tag = f"guard_timeout_{uuid4().hex}"
    engine = client.app.state.context.db.app

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    baseline = sql("SELECT id FROM marathon.audit_events ORDER BY id")
    event.listen(engine, "before_cursor_execute", label, retval=True)
    try:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as blocker:
            blocker.execute(
                "SELECT id FROM marathon.organizations WHERE id=%s FOR NO KEY UPDATE", (ORG_A,)
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                started = monotonic()
                waiting = pool.submit(call)
                database_wait(blocker.info.backend_pid, tag, waiting)
                response = waiting.result(timeout=5)
                assert monotonic() - started < 5
            assert response.status_code == 503
            assert response.json()["code"] == "feature_unavailable"
            assert set(response.json()) == {"status", "code", "title", "requestId"}
    finally:
        event.remove(engine, "before_cursor_execute", label)
    assert sql("SELECT id FROM marathon.audit_events ORDER BY id") == baseline
    assert client.app.state.context.db.app.pool.checkedout() == 0
    assert client.app.state.context.db.identity.pool.checkedout() == 0


def test_busy_organization_cannot_exhaust_pools_or_queue_low_privilege(request):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    tag = f"guard_pool_{uuid4().hex}"
    reached, release, gate = Event(), Event(), Lock()
    count = []

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "marathon.lock_mutation_identity(" not in statement:
            return
        with gate:
            count.append(conn.connection.driver_connection.info.backend_pid)
            if len(count) == 2:
                reached.set()
        assert release.wait(timeout=10)

    event.listen(db.app, "before_cursor_execute", label, retval=True)
    event.listen(db.app, "after_cursor_execute", pause)
    try:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as blocker:
            blocker.execute(
                "SELECT id FROM marathon.organizations WHERE id=%s FOR NO KEY UPDATE", (ORG_A,)
            )
            with ThreadPoolExecutor(max_workers=16) as pool:
                try:
                    waits = [pool.submit(create, client) for _ in range(2)]
                    assert reached.wait(timeout=5)
                    release.set()
                    for future in waits:
                        database_wait(blocker.info.backend_pid, tag, future)
                    started = monotonic()
                    denied = [
                        pool.submit(create, client, token="photographer-a") for _ in range(12)
                    ]
                    assert [f.result(timeout=2).status_code for f in denied] == [403] * 12
                    assert monotonic() - started < 2
                    assert (
                        create(client).status_code == 503
                    )  # Admission rejects excess same-org work.
                    # Both A requests still wait, yet a different tenant can write normally.
                    assert create(client, org=ORG_B, token="owner-b").status_code == 201
                    assert db.app.pool.checkedout() <= 2
                    blocker.rollback()
                finally:
                    release.set()
                    blocker.rollback()
                assert [f.result(timeout=5).status_code for f in waits] == [201, 201]
    finally:
        event.remove(db.app, "before_cursor_execute", label)
        event.remove(db.app, "after_cursor_execute", pause)
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
