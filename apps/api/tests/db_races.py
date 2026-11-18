"""Observe real PostgreSQL lock waits between API transactions, without mocking SQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from sqlalchemy import event


def database_wait(blocker, tag, future, *, statement_fragment=None):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True) as observer:
        assert (
            observer.execute("SELECT current_database()")
            .fetchone()[0]
            .startswith("marathon_photo_test_")
        )
        deadline = monotonic() + 10
        while True:
            blocked = observer.execute(
                "SELECT pid,query FROM pg_stat_activity "
                "WHERE datname=current_database() AND wait_event_type='Lock' AND query LIKE %s "
                "AND %s=ANY(pg_blocking_pids(pid))",
                (f"/* {tag} */%", blocker),
            ).fetchall()
            if blocked:
                if statement_fragment:
                    assert statement_fragment in blocked[0][1]
                assert not future.done()
                return
            assert not future.done(), "Competing request bypassed the held lock"
            assert monotonic() < deadline, "Competing request never waited on first"
            sleep(0.01)


def locked_race(client, first, second, *, first_kind="organization"):
    """Pause first after its lock is acquired; prove second waits on that transaction.

    A SQL comment identifies these synthetic requests in pg_stat_activity. No query
    parameters, identities or tokens are recorded. The observer is the disposable test
    database's privileged harness connection; both HTTP calls use normal scoped roles.
    """
    tag = f"p2_019_{uuid4().hex}"
    acquired, release = Event(), Event()
    gate = Lock()
    winner = []
    engines = (client.app.state.context.db.app, client.app.state.context.db.identity)

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        matches = {
            "organization": "FROM marathon.organizations" in statement
            and "FOR NO KEY UPDATE" in statement,
            "status": "marathon.admin_set_organization_status(" in statement,
            "identity_insert": "INSERT INTO marathon.app_users" in statement,
            "identity_disable": "UPDATE marathon.app_users SET status" in statement,
            "identity_share": "FROM marathon.app_users" in statement and "FOR SHARE" in statement,
        }[first_kind]
        if not matches:
            return
        with gate:
            if winner:
                return
            winner.append(conn.connection.driver_connection.info.backend_pid)
        acquired.set()
        assert release.wait(timeout=20), "Test did not release the acquired database lock"

    for engine in engines:
        event.listen(engine, "before_cursor_execute", label, retval=True)
        event.listen(engine, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                first_result = pool.submit(first)
                assert acquired.wait(timeout=10), "First request did not acquire its database lock"
                second_result = pool.submit(second)
                database_wait(
                    winner[0],
                    tag,
                    second_result,
                    statement_fragment="INSERT INTO marathon.app_users"
                    if first_kind == "identity_insert"
                    else None,
                )
            finally:
                release.set()
            return first_result.result(timeout=20), second_result.result(timeout=20)
    finally:
        release.set()
        for engine in engines:
            event.remove(engine, "before_cursor_execute", label)
            event.remove(engine, "after_cursor_execute", pause)


def event_staff_race(client, edit, staff, *, event_first):
    """Force event UPDATE + staff organization lock before either emits FK/audit writes.

    Prove staff waits on the event row, then allow the event's FK KEY SHARE to run
    while staff retains its organization lock. UPDATE on the organization would form
    a deadlock; NO KEY UPDATE lets the event commit and releases the staff request.
    Both orders of initial lock acquisition are exercised by callers.
    """
    tag = f"p2_019_{uuid4().hex}"
    engine = client.app.state.context.db.app
    held = {"event": Event(), "organization": Event()}
    release = {kind: Event() for kind in held}
    pids = {}
    gate = Lock()

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def pause(conn, cursor, statement, parameters, context, executemany):
        kind = None
        if "FROM marathon.events" in statement and "FOR UPDATE" in statement:
            kind = "event"
        if "FROM marathon.organizations" in statement and "FOR NO KEY UPDATE" in statement:
            kind = "organization"
        if kind is None:
            return
        with gate:
            if kind in pids:
                return
            pids[kind] = conn.connection.driver_connection.info.backend_pid
        held[kind].set()
        assert release[kind].wait(timeout=20), "Test did not release cross-module lock"

    event.listen(engine, "before_cursor_execute", label, retval=True)
    event.listen(engine, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                if event_first:
                    edited = pool.submit(edit)
                    assert held["event"].wait(timeout=10)
                    staffed = pool.submit(staff)
                    assert held["organization"].wait(timeout=10)
                else:
                    staffed = pool.submit(staff)
                    assert held["organization"].wait(timeout=10)
                    edited = pool.submit(edit)
                    assert held["event"].wait(timeout=10)
                release["organization"].set()
                database_wait(pids["event"], tag, staffed)
                release["event"].set()
                # Event must commit even though the waiting staff transaction holds
                # the organization lock. Timeouts/500s/deadlock victims fail the test.
                result = edited.result(timeout=10), staffed.result(timeout=10)
            finally:
                for signal in release.values():
                    signal.set()
            return result
    finally:
        event.remove(engine, "before_cursor_execute", label)
        event.remove(engine, "after_cursor_execute", pause)
