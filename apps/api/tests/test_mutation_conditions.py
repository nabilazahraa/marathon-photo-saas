"""Remaining review conditions: savepoint semantics and three-tenant admission."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import pytest
from conftest import ORG_A, ORG_B
from db_races import database_wait
from fastapi import HTTPException
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from test_admin import platform_admin  # noqa: F401
from test_event_authorization import workspace  # noqa: F401
from test_events import create, events_client  # noqa: F401
from test_mutation_guard import guarded_case, issue_ticket  # noqa: F401
from test_staff import headers, sql
from test_staff_onboarding import onboarding  # noqa: F401


@pytest.mark.parametrize("withdraw", [False, True])
def test_postgresql_savepoint_rollback_restores_ticket_and_releases_identity(request, withdraw):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    uid = sql("SELECT id FROM marathon.app_users WHERE auth_subject='owner-a'")[0][0]
    tag = f"guard_savepoint_{uuid4().hex}"

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def competitor():
        with db.identity.begin() as connection:
            if withdraw:
                connection.execute(
                    text("UPDATE marathon.app_users SET status='disabled' WHERE id=:id"),
                    {"id": uid},
                )
            else:
                connection.execute(
                    text("SELECT id FROM marathon.app_users WHERE id=:id FOR UPDATE"), {"id": uid}
                )

    for engine in (db.app, db.identity):
        event.listen(engine, "before_cursor_execute", label, retval=True)
    try:
        with db.tenant(ORG_A) as session:
            xid = session.scalar(text("SELECT pg_current_xact_id()::text"))
            ticket = issue_ticket(db, session)
            nested = session.begin_nested()
            assert (
                session.scalar(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
                == uid
            )
            pid = session.scalar(text("SELECT pg_backend_pid()"))
            with ThreadPoolExecutor(max_workers=1) as pool:
                try:
                    other = pool.submit(competitor)
                    database_wait(pid, tag, other)
                finally:
                    nested.rollback()
                other.result(timeout=5)  # The identity lock was released by ROLLBACK TO.
            assert session.scalar(text("SELECT pg_current_xact_id()::text")) == xid
            if withdraw:
                with pytest.raises(DBAPIError) as error:
                    session.execute(
                        text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket}
                    )
                assert error.value.orig.sqlstate == "28000"
                session.rollback()
            else:
                # Consumption is transactional, not an irreversible global one-shot.
                assert (
                    session.scalar(
                        text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket}
                    )
                    == uid
                )
    finally:
        for engine in (db.app, db.identity):
            event.remove(engine, "before_cursor_execute", label)
        sql("UPDATE marathon.app_users SET status='active' WHERE id=%s", (uid,))


@pytest.mark.parametrize("control", ["savepoint", "raw_rollback", "commit", "multi_statement"])
@pytest.mark.usefixtures("guarded_case")
def test_application_cannot_recover_authorization_after_transaction_control(request, control):
    client, mutate, _, snapshot = request.getfixturevalue("guarded_case")
    before = snapshot()
    attempts, blocked_queries = [], []
    db = client.app.state.context.db

    def attempt(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO marathon.audit_events" not in statement or attempts:
            return
        attempts.append(True)
        with pytest.raises(HTTPException) as error:
            if control == "savepoint":
                conn.begin_nested()
            elif control == "commit":
                conn.commit()
            elif control == "multi_statement":
                conn.exec_driver_sql("SELECT 1; SAVEPOINT synthetic_escape")
            else:
                conn.exec_driver_sql(
                    "/* synthetic control */ ROLLBACK TO SAVEPOINT synthetic_escape"
                )
        assert error.value.status_code == 503
        # Even catching the rejection must not permit further database work/commit.
        with pytest.raises((HTTPException, SQLAlchemyError)):
            conn.execute(text("SELECT 1"))
        blocked_queries.append(True)

    event.listen(db.app, "after_cursor_execute", attempt)
    try:
        assert mutate().status_code == 503
    finally:
        event.remove(db.app, "after_cursor_execute", attempt)
    assert attempts == blocked_queries == [True]
    assert snapshot() == before
    assert db._mutations == {}
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
    assert mutate().status_code in {200, 201}  # Fresh root transaction can recover.


def test_session_savepoint_attempt_before_identity_lock_cannot_be_caught_and_ignored(
    request, monkeypatch
):
    import marathon_api.onboarding as service

    client = request.getfixturevalue("events_client")
    before = sql("SELECT id FROM marathon.audit_events ORDER BY id")
    original = service._lock_identity

    def nested_attempt(db, session, actor, org):
        with pytest.raises(HTTPException):
            session.begin_nested()
        original(db, session, actor, org)  # Poisoned connection rejects redemption.

    with monkeypatch.context() as patch:
        patch.setattr(service, "_lock_identity", nested_attempt)
        assert create(client).status_code == 503
    assert sql("SELECT id FROM marathon.audit_events ORDER BY id") == before
    assert create(client).status_code == 201


def test_three_organization_saturation_denies_c_writes_but_recovers_without_pool_exhaustion(
    request,
):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    org_c, membership_c = uuid4(), uuid4()
    uid = sql("SELECT id FROM marathon.app_users WHERE auth_subject='stranger'")[0][0]
    sql(
        "INSERT INTO marathon.organizations(id,name,slug) VALUES (%s,'Synthetic C',%s)",
        (org_c, f"c-{org_c.hex}"),
    )
    sql(
        "INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (membership_c, org_c, uid),
    )
    initial_c = create(client, org=org_c, token="stranger")
    assert initial_c.status_code == 201
    tag, pids = f"guard_three_{uuid4().hex}", []
    ready, release, gate = Event(), Event(), Lock()

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "marathon.lock_mutation_identity(" not in statement:
            return
        with gate:
            if len(pids) >= 4:
                return
            pids.append(conn.connection.driver_connection.info.backend_pid)
            if len(pids) == 4:
                ready.set()
        assert release.wait(timeout=10)

    event.listen(db.app, "before_cursor_execute", label, retval=True)
    event.listen(db.app, "after_cursor_execute", pause)
    try:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as blocker:
            assert blocker.info.dbname.startswith("marathon_photo_test_")
            blocker.execute(
                "SELECT id FROM marathon.organizations WHERE id IN (%s,%s) "
                "ORDER BY id FOR NO KEY UPDATE",
                (ORG_A, ORG_B),
            )
            with ThreadPoolExecutor(max_workers=4) as pool:
                try:
                    futures = [
                        pool.submit(create, client, org=org, token=token)
                        for org, token in [(ORG_A, "owner-a")] * 2 + [(ORG_B, "owner-b")] * 2
                    ]
                    assert ready.wait(timeout=5)
                    assert db._mutations == {ORG_A: 2, ORG_B: 2}
                    release.set()
                    with psycopg.connect(
                        os.environ["MARATHON_TEST_DSN"], autocommit=True
                    ) as observer:
                        deadline = monotonic() + 2
                        while observer.execute(
                            "SELECT count(*) FROM pg_stat_activity WHERE pid=ANY(%s) "
                            "AND wait_event_type='Lock' AND cardinality(pg_blocking_pids(pid))>0",
                            (pids,),
                        ).fetchone() != (4,):
                            assert not any(f.done() for f in futures)
                            assert monotonic() < deadline
                            sleep(0.01)
                        before = sql(
                            "SELECT id FROM marathon.audit_events "
                            "WHERE organization_id=%s ORDER BY id",
                            (org_c,),
                        )
                        response = create(client, org=org_c, token="stranger")
                        assert response.status_code == 503
                        assert response.json()["code"] == "feature_unavailable"
                        assert set(response.json()) == {"status", "code", "title", "requestId"}
                        assert (
                            sql(
                                "SELECT id FROM marathon.audit_events "
                                "WHERE organization_id=%s ORDER BY id",
                                (org_c,),
                            )
                            == before
                        )
                        assert (
                            client.get(
                                f"/v1/organizer/events/{initial_c.json()['id']}",
                                headers=headers("stranger"),
                            ).status_code
                            == 200
                        )
                        assert db.app.pool.checkedout() == 4
                        assert db.identity.pool.checkedout() == 0
                        # Free one genuine waiter, without releasing A/B blockers.
                        assert observer.execute(
                            "SELECT pg_cancel_backend(%s)", (pids[0],)
                        ).fetchone() == (True,)
                        deadline = monotonic() + 2
                        while not any(f.done() for f in futures):
                            assert monotonic() < deadline
                            sleep(0.01)
                        assert create(client, org=org_c, token="stranger").status_code == 201
                    blocker.rollback()
                finally:
                    release.set()
                    blocker.rollback()
                assert sorted(f.result(timeout=5).status_code for f in futures) == [
                    201,
                    201,
                    201,
                    503,
                ]
        assert create(client, org=org_c, token="stranger").status_code == 201
        assert db._mutations == {}
        assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
    finally:
        release.set()
        event.remove(db.app, "before_cursor_execute", label)
        event.remove(db.app, "after_cursor_execute", pause)
        sql("DELETE FROM marathon.audit_events WHERE organization_id=%s", (org_c,))
        sql("DELETE FROM marathon.events WHERE organization_id=%s", (org_c,))
        sql("DELETE FROM marathon.organization_memberships WHERE id=%s", (membership_c,))
        sql("DELETE FROM marathon.organizations WHERE id=%s", (org_c,))
