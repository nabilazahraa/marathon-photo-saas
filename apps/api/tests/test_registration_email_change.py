"""P4-004: staff correct a roster email (FR-AUT-06) on real PostgreSQL with RLS.

The change is limited to owners and admins with roster rights for the event, voids open
sign-in codes and revokes live sessions in the same transaction, keeps where each old
code was sent as history, and is audited without the email values.
"""

import os
import threading
import time
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, REG_A
from fastapi import HTTPException
from sqlalchemy.engine import make_url

from marathon_api.participant import SyntheticChallengeAdapter

ORIGINAL = "runner@example.invalid"
CORRECTED = "corrected.runner@example.invalid"


def url(event=EVENT_A, registration=REG_A):
    return f"/v1/organizer/events/{event}/registrations/{registration}/email"


def bearer(user="owner-a"):
    return {"Authorization": f"Bearer {user}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def roster_case(client, settings):
    # Published, so the sessions below are live whichever P4 session rules are on main.
    saved = sql("SELECT status, published_at FROM marathon.events WHERE id=%s", (EVENT_A,))[0]
    sql("UPDATE marathon.events SET status='published', published_at=now() WHERE id=%s", (EVENT_A,))
    # Start from no sessions or codes for REG_A: other files sharing the database (for example
    # test_foundation.py, in the same CI shard when the file split changes) leave some behind,
    # and the audit counts below must count only this test's.
    for table in ("participant_sessions", "participant_auth_challenges"):
        sql(f"DELETE FROM marathon.{table} WHERE registration_id=%s", (REG_A,))
    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    yield client, adapter
    client.cookies.clear()
    sql("UPDATE marathon.events SET status=%s, published_at=%s WHERE id=%s", (*saved, EVENT_A))
    sql("UPDATE marathon.registrations SET email_normalized=%s WHERE id=%s", (ORIGINAL, REG_A))
    sql(
        "DELETE FROM marathon.audit_events WHERE organization_id=%s AND "
        "action='registration.email_changed'",
        (ORG_A,),
    )
    for table in ("participant_sessions", "participant_auth_challenges"):
        sql(f"DELETE FROM marathon.{table} WHERE registration_id=%s", (REG_A,))


def test_owner_corrects_email_voids_codes_and_revokes_sessions(roster_case):
    client, adapter = roster_case
    session_token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    open_code = adapter.issue(ORG_A, EVENT_A, REG_A)
    client.cookies.set("participant_session", session_token, path="/v1/participant")
    assert client.get("/v1/participant/me").status_code == 200

    response = client.put(
        url(), json={"email": "  Corrected.Runner@Example.INVALID "}, headers=bearer()
    )
    assert response.status_code == 200, response.text
    assert response.json()["email"] == CORRECTED

    assert client.get("/v1/participant/me").status_code == 401
    with pytest.raises(HTTPException) as refused:
        adapter.consume(open_code)
    assert refused.value.status_code == 401
    # History stays true: every old code still records the address it was sent to.
    assert {
        row[0]
        for row in sql(
            "SELECT sent_to_email_normalized FROM marathon.participant_auth_challenges "
            "WHERE registration_id=%s",
            (REG_A,),
        )
    } == {ORIGINAL}
    # New codes go to the corrected address and work.
    fresh = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    client.cookies.set("participant_session", fresh, path="/v1/participant")
    assert client.get("/v1/participant/me").status_code == 200

    ((action, metadata, resource),) = sql(
        "SELECT action, safe_metadata, resource_id FROM marathon.audit_events "
        "WHERE organization_id=%s AND action='registration.email_changed'",
        (ORG_A,),
    )
    assert resource == REG_A
    assert metadata == {
        "sessions_revoked": 1,
        "codes_voided": 1,
        "face_consents_withdrawn": 0,
        "face_searches_stopped": 0,
        "faces_revoked": 0,
        "faces_cleared": 0,
    }
    assert "example.invalid" not in str(metadata)


def test_unchanged_email_is_a_no_op(roster_case):
    client, adapter = roster_case
    token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    client.cookies.set("participant_session", token, path="/v1/participant")
    assert client.put(url(), json={"email": ORIGINAL.upper()}, headers=bearer()).status_code == 200
    assert client.get("/v1/participant/me").status_code == 200
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE action='registration.email_changed'"
    ) == [(0,)]


@pytest.mark.parametrize(
    "email", ["", "no-at-sign", "two@@example.invalid", "a b@example.invalid", "x" * 321]
)
def test_invalid_email_is_refused(roster_case, email):
    client, _ = roster_case
    assert client.put(url(), json={"email": email}, headers=bearer()).status_code == 422
    assert sql("SELECT email_normalized FROM marathon.registrations WHERE id=%s", (REG_A,)) == [
        (ORIGINAL,)
    ]


@pytest.mark.parametrize(
    ("user", "event", "registration", "status"),
    [
        ("photographer-a", EVENT_A, REG_A, 403),  # assigned photographer: no roster rights
        ("owner-b", EVENT_A, REG_A, 404),  # another tenant cannot see the event
        ("stranger", EVENT_A, REG_A, 404),  # no membership: the event is not found
        ("owner-a", EVENT_OTHER, REG_A, 404),  # registration belongs to another event
        ("owner-a", EVENT_A, uuid4(), 404),  # unknown registration
        ("owner-b", EVENT_B, REG_A, 404),  # own event, another tenant's registration
    ],
)
def test_only_roster_editors_of_the_event_may_change_it(
    roster_case, user, event, registration, status
):
    client, adapter = roster_case
    token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    response = client.put(url(event, registration), json={"email": CORRECTED}, headers=bearer(user))
    assert response.status_code == status
    assert "example.invalid" not in response.text
    assert sql("SELECT email_normalized FROM marathon.registrations WHERE id=%s", (REG_A,)) == [
        (ORIGINAL,)
    ]
    client.cookies.set("participant_session", token, path="/v1/participant")
    assert client.get("/v1/participant/me").status_code == 200


def test_a_new_code_must_go_to_the_current_email(roster_case):
    # The insert guard replaces v0.2's email foreign key for new rows.
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        sql(
            "INSERT INTO marathon.participant_auth_challenges(organization_id,event_id,"
            "registration_id,purpose,token_hash,sent_to_email_normalized,expires_at) "
            "VALUES (%s,%s,%s,'login',%s,%s,now()+interval '10 minutes')",
            (ORG_A, EVENT_A, REG_A, os.urandom(32), "someone.else@example.invalid"),
        )


def test_an_existing_code_cannot_be_moved_to_another_email(roster_case):
    _, adapter = roster_case
    adapter.issue(ORG_A, EVENT_A, REG_A)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        sql(
            "UPDATE marathon.participant_auth_challenges SET sent_to_email_normalized=%s "
            "WHERE registration_id=%s",
            ("someone.else@example.invalid", REG_A),
        )


def test_a_deleted_registration_is_not_given_an_email_again(roster_case):
    client, _ = roster_case
    sql("UPDATE marathon.registrations SET status='deleted' WHERE id=%s", (REG_A,))
    try:
        response = client.put(url(), json={"email": CORRECTED}, headers=bearer())
        assert response.status_code == 409
        assert "example.invalid" not in response.text
    finally:
        sql("UPDATE marathon.registrations SET status='active' WHERE id=%s", (REG_A,))
    assert sql("SELECT email_normalized FROM marathon.registrations WHERE id=%s", (REG_A,)) == [
        (ORIGINAL,)
    ]


def test_an_email_another_runner_has_is_refused(roster_case):
    # P4-010: one email, one runner; runners sign in with their email alone.
    client, _ = roster_case
    other = uuid4()
    sql(
        "INSERT INTO marathon.registrations(id, organization_id, event_id, bib_number, "
        "email_normalized) VALUES (%s, %s, %s, 'P4010', %s)",
        (other, ORG_A, EVENT_A, CORRECTED),
    )
    try:
        response = client.put(url(), json={"email": CORRECTED.upper()}, headers=bearer())
        assert response.status_code == 409
        assert "example.invalid" not in response.text
        # A privacy-deleted runner does not hold its email.
        sql("UPDATE marathon.registrations SET status='deleted' WHERE id=%s", (other,))
        assert client.put(url(), json={"email": CORRECTED}, headers=bearer()).status_code == 200
    finally:
        sql("DELETE FROM marathon.registrations WHERE id=%s", (other,))


def test_malformed_requests_change_nothing(roster_case):
    client, _ = roster_case
    owner = bearer()
    assert client.put(url(), json={"email": CORRECTED, "x": 1}, headers=owner).status_code == 422
    assert client.put(url(), headers=owner).status_code == 422
    assert (
        client.put(
            url(registration="not-a-uuid"), json={"email": CORRECTED}, headers=owner
        ).status_code
        == 422
    )
    assert client.put(url(), json={"email": CORRECTED}).status_code == 401
    assert sql("SELECT email_normalized FROM marathon.registrations WHERE id=%s", (REG_A,)) == [
        (ORIGINAL,)
    ]


def app_conninfo():
    u = make_url(os.environ["MARATHON_APP_DSN"])
    return psycopg.conninfo.make_conninfo(
        host=u.host, port=u.port, dbname=u.database, user=u.username, password=u.password
    )


def test_a_code_inserted_during_a_change_waits_and_is_refused(roster_case):
    # Like v0.2's foreign key, the guard locks the registration: an insert naming the old
    # email while a change is uncommitted waits for it, then fails on the committed email.
    result: dict[str, object] = {}
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as change:
        change.execute("SELECT 1 FROM marathon.registrations WHERE id=%s FOR UPDATE", (REG_A,))
        change.execute(
            "UPDATE marathon.registrations SET email_normalized=%s WHERE id=%s", (CORRECTED, REG_A)
        )

        def insert() -> None:
            try:
                with psycopg.connect(app_conninfo()) as app, app.transaction():
                    app.execute(
                        "SELECT set_config('marathon.organization_id', %s, true)", (str(ORG_A),)
                    )
                    app.execute(
                        "INSERT INTO marathon.participant_auth_challenges(organization_id,"
                        "event_id,registration_id,purpose,token_hash,sent_to_email_normalized,"
                        "expires_at) VALUES (%s,%s,%s,'login',%s,%s,now()+interval '5 minutes')",
                        (ORG_A, EVENT_A, REG_A, os.urandom(32), ORIGINAL),
                    )
                result["outcome"] = "inserted"
            except psycopg.Error as error:
                result["outcome"] = error.sqlstate

        worker = threading.Thread(target=insert)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive(), "the guard did not wait for the uncommitted change"
        change.commit()
        worker.join(10)
    assert result["outcome"] == "23503"
    assert sql(
        "SELECT count(*) FROM marathon.participant_auth_challenges WHERE registration_id=%s",
        (REG_A,),
    ) == [(0,)]
