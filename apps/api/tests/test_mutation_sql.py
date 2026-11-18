"""Statement envelope regressions; database tests use real scoped PostgreSQL roles."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from conftest import ORG_A
from db_races import database_wait
from fastapi import HTTPException
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_admin import platform_admin  # noqa: F401
from test_event_authorization import workspace  # noqa: F401
from test_events import create, events_client  # noqa: F401
from test_mutation_guard import guarded_case  # noqa: F401
from test_staff import sql
from test_staff_onboarding import onboarding  # noqa: F401

from marathon_api.auth import resolve_staff
from marathon_api.mutation_sql import permitted_mutation_statement
from marathon_api.onboarding import staff_transaction

NESTED_CONTROLS = [
    "/* outer /* inner */ ignored */ COMMIT",
    "/* outer /* inner */ ignored */ ROLLBACK",
    "/* outer /* inner */ ignored */ SAVEPOINT s",
]
TRANSACTION_OPERATIONS = [
    "COMMIT",
    "COMMIT WORK",
    "COMMIT AND CHAIN",
    "COMMIT PREPARED 'synthetic'",
    "ROLLBACK",
    "ROLLBACK WORK",
    "ROLLBACK AND CHAIN",
    "ROLLBACK TO SAVEPOINT s",
    "ROLLBACK PREPARED 'synthetic'",
    "SAVEPOINT s",
    "RELEASE SAVEPOINT s",
    "RELEASE s",
    "BEGIN",
    "BEGIN TRANSACTION",
    "START TRANSACTION",
    "END",
    "ABORT",
    "PREPARE TRANSACTION 'synthetic'",
    "SET TRANSACTION READ ONLY",
    "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
]
LEGITIMATE_SELECTS = [
    ("SELECT 1", 1),
    ("/* outer /* inner /* deep */ */ end */ sElEcT\t1 ; -- tail", 1),
    ("-- COMMIT\r\nSELECT 1 /* SAVEPOINT s; */", 1),
    ("SELECT 'COMMIT; /* ignored */ -- text'", "COMMIT; /* ignored */ -- text"),
    ("SELECT 'it''s; ROLLBACK'", "it's; ROLLBACK"),
    ('SELECT 1 AS "COMMIT; /* -- ""quoted"""', 1),
    ("SELECT $$; COMMIT; /* outer /* inner */$$", "; COMMIT; /* outer /* inner */"),
    ("SELECT $a_12$ROLLBACK; $other$ -- ' \"$a_12$", "ROLLBACK; $other$ -- ' \""),
    (r"SELECT E'it\'s; COMMIT'", "it's; COMMIT"),
    (r"SELECT E'\\'; -- trailing", "\\"),
    ("SELECT ('synthetic;')::text", "synthetic;"),
    ("SELECT 'synthetic'\n'; COMMIT'", "synthetic; COMMIT"),
    ("SELECT 'اردو; COMMIT'", "اردو; COMMIT"),
]


@pytest.mark.parametrize("statement,expected", LEGITIMATE_SELECTS)
def test_permitted_single_select_envelope(statement, expected):
    assert permitted_mutation_statement(statement)


@pytest.mark.parametrize("command", TRANSACTION_OPERATIONS)
@pytest.mark.parametrize("prefix", ["", "-- synthetic\r\n/* outer /* inner */ ignored */\n"])
def test_all_transaction_operations_fail_closed(command, prefix):
    assert not permitted_mutation_statement(prefix + command.swapcase())


@pytest.mark.parametrize(
    "statement",
    [
        "",
        " \t\r\n",
        "-- comment",
        "/* outer /* inner */",
        "/* comment */",
        "SELECT",
        "SELECT;",
        "SELECT 1;;",
        "SELECT 1; SELECT 2",
        "SELECT 1; COMMIT",
        "SELECT $$; safe$$; /* outer /* inner */ ignored */ ROLLBACK",
        "SELECT 'safe;'; -- comment\r\nSAVEPOINT s",
        'SELECT 1 AS "safe;"; BEGIN',
        "SELECT E'it\\'s; safe'; END",
        "SELECT 1; /* outer /* inner */ ignored */ COMMIT",
        "SELECT 1 /* unterminated",
        "SELECT 1 /* /* */",
        "SELECT 'unterminated",
        'SELECT "unterminated',
        "SELECT $$unterminated",
        "SELECT $tag$wrong$TAG$",
        "SELECT E'escape\\'",
        "SELECT (1",
        "SELECT 1)",
        "SELECT (1; COMMIT)",
        "SELECT 1\x00; COMMIT",
        "SELECT '\ud800'",
        "SELECT 1\u00a0; COMMIT",
        r"SELECT 'ambiguous\'; COMMIT -- '",
        r"SELECT U&'d\0061t'",
        r'SELECT U&"d\0061t"',
        "SELECT $1",
        "SELECT $é$unsupported$é$",
        "SELECT 1$$ambiguous$$",
        "WITH t AS (SELECT 1) SELECT * FROM t",
        "DO $$BEGIN COMMIT; END$$",
        "CALL synthetic()",
        "COPY synthetic FROM STDIN",
        "DELETE FROM synthetic",
        "CREATE TABLE synthetic(id int)",
        "EXPLAIN SELECT 1",
        '"SELECT" 1',
        "SEL/**/ECT 1",
        "SELECT_1",
        "SELECT$tag$; COMMIT",
    ],
)
def test_unsupported_or_ambiguous_envelopes_fail_closed(statement):
    assert not permitted_mutation_statement(statement)


@pytest.mark.parametrize("statement,expected", LEGITIMATE_SELECTS)
def test_legitimate_quoted_sql_in_authorized_postgresql_transaction(request, statement, expected):
    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    actor = resolve_staff(db, "owner-a")
    with staff_transaction(db, actor, ORG_A) as (session, _):
        assert session.connection().exec_driver_sql(statement).scalar_one() == expected
    assert create(client).status_code == 201


@pytest.mark.parametrize("statement", NESTED_CONTROLS)
def test_nested_comment_control_before_identity_poisoning_and_request_recovery(
    request, monkeypatch, statement
):
    import marathon_api.onboarding as service

    client = request.getfixturevalue("events_client")
    db = client.app.state.context.db
    before = (
        sql("SELECT to_jsonb(t) FROM marathon.events t ORDER BY id"),
        sql("SELECT to_jsonb(t) FROM marathon.audit_events t ORDER BY id"),
    )
    original = service._lock_identity
    attempted = []

    def attempt(db, session, actor, org):
        with pytest.raises(HTTPException) as error:
            session.connection().exec_driver_sql(statement)
        assert error.value.status_code == 503
        attempted.append(True)
        original(db, session, actor, org)  # Caught rejection cannot redeem a ticket.

    tickets = sql("SELECT id FROM marathon.mutation_identity_tickets ORDER BY id")
    with monkeypatch.context() as patch:
        patch.setattr(service, "_lock_identity", attempt)
        assert create(client).status_code == 503
    assert attempted == [True]
    assert (
        sql("SELECT to_jsonb(t) FROM marathon.events t ORDER BY id"),
        sql("SELECT to_jsonb(t) FROM marathon.audit_events t ORDER BY id"),
    ) == before
    assert sql("SELECT id FROM marathon.mutation_identity_tickets ORDER BY id") == tickets
    assert db._mutations == {}
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
    assert create(client).status_code == 201
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0


@pytest.mark.parametrize("statement", NESTED_CONTROLS)
@pytest.mark.usefixtures("guarded_case")
def test_nested_control_after_audit_retains_locks_until_complete_rollback(request, statement):
    client, mutate, disable, snapshot = request.getfixturevalue("guarded_case")
    db = client.app.state.context.db
    before = snapshot()
    held, release = Event(), Event()
    tag, target = f"guard_nested_{uuid4().hex}", {}

    def label(conn, cursor, statement, parameters, context, executemany):
        return f"/* {tag} */ {statement}", parameters

    def attempt(conn, cursor, query, parameters, context, executemany):
        if "INSERT INTO marathon.audit_events" not in query or target:
            return
        pid, xid = conn.execute(text("SELECT pg_backend_pid(),pg_current_xact_id()::text")).one()
        target.update(pid=pid, xid=xid)
        with pytest.raises(HTTPException) as error:
            conn.exec_driver_sql(statement)
        assert error.value.status_code == 503
        with pytest.raises(HTTPException):
            conn.execute(text("SELECT 1"))
        held.set()  # Rejection caught, tenant transaction still owns its locks.
        assert release.wait(timeout=20)

    for engine in (db.app, db.identity):
        event.listen(engine, "before_cursor_execute", label, retval=True)
    event.listen(db.app, "after_cursor_execute", attempt)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                write = pool.submit(mutate)
                assert held.wait(timeout=10)
                assert snapshot() == before
                ticket, uid = sql(
                    "SELECT id,user_id FROM marathon.mutation_identity_tickets "
                    "WHERE backend_pid=%s AND transaction_id=%s::xid8",
                    (target["pid"], target["xid"]),
                )[0]
                removed = pool.submit(disable)
                database_wait(target["pid"], tag, removed)
            finally:
                release.set()
            assert write.result(timeout=10).status_code == 503
            assert removed.result(timeout=10) == 200
    finally:
        release.set()
        event.remove(db.app, "after_cursor_execute", attempt)
        for engine in (db.app, db.identity):
            event.remove(engine, "before_cursor_execute", label)
    assert snapshot() == before
    assert mutate().status_code == 401  # Withdrawal is authoritative on the next request.
    sql("UPDATE marathon.app_users SET status='active' WHERE id=%s", (uid,))
    # Root rollback restores the consumed row, but cannot restore its transaction ID.
    # Even after identity recovery the abandoned ticket cannot authorize another root.
    assert sql(
        "SELECT id FROM marathon.mutation_identity_tickets "
        "WHERE id=%s AND expires_at>clock_timestamp()",
        (ticket,),
    )
    with db.tenant(ORG_A) as session:
        assert session.scalar(text("SELECT pg_current_xact_id()::text")) != target["xid"]
        with pytest.raises(DBAPIError) as error:
            session.execute(text("SELECT marathon.lock_mutation_identity(:t)"), {"t": ticket})
        assert error.value.orig.sqlstate == "28000"
        session.rollback()
    assert db._mutations == {}
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
    assert mutate().status_code in {200, 201}
    assert db.app.pool.checkedout() == db.identity.pool.checkedout() == 0
