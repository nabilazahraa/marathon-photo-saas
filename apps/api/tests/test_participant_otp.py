"""P4-001 participant email one-time-code sign-in, on real PostgreSQL.

Email goes to a capturing sender injected through create_app(email_sender=...).
"""

import dataclasses
import hashlib
import logging
import os
import re
import time
from dataclasses import dataclass
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from marathon_api import participant_auth as service
from marathon_api.email_sender import EmailMessage
from marathon_api.main import create_app
from marathon_api.routers import participant as auth_router
from tests.conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, ORG_B, REG_A, TestVerifier

ORIGIN = "http://localhost:3000"
EMAIL = "runner@example.invalid"
REG_B = UUID("14000000-0000-4000-8000-0000000000b1")
REG_OTHER = UUID("14000000-0000-4000-8000-0000000000c1")
REG_A2 = UUID("14000000-0000-4000-8000-0000000000a2")
EVENT_DRAFT = UUID("13000000-0000-4000-8000-0000000000d1")


def owner() -> psycopg.Connection:
    return psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True)


@pytest.fixture
def otp_world(seeded):
    with owner() as conn:
        saved = conn.execute(
            "SELECT id, status, published_at FROM marathon.events WHERE id = ANY(%s)",
            ([EVENT_A, EVENT_B, EVENT_OTHER],),
        ).fetchall()
        conn.execute(
            "UPDATE marathon.events SET status='published', published_at=now() WHERE id = ANY(%s)",
            ([EVENT_A, EVENT_B, EVENT_OTHER],),
        )
        conn.execute(
            """INSERT INTO marathon.events(id, organization_id, name, slug)
               VALUES (%s, %s, 'Draft', 'otp-draft') ON CONFLICT DO NOTHING""",
            (EVENT_DRAFT, ORG_A),
        )
        conn.execute(
            """INSERT INTO marathon.registrations
                 (id, organization_id, event_id, bib_number, email_normalized) VALUES
                 (%s, %s, %s, '0001', %s), (%s, %s, %s, '0001', %s),
                 (%s, %s, %s, '0002', 'second@example.invalid'),
                 (%s, %s, %s, '0001', %s)
               ON CONFLICT DO NOTHING""",
            (
                REG_B,
                ORG_B,
                EVENT_B,
                EMAIL,
                REG_OTHER,
                ORG_A,
                EVENT_OTHER,
                EMAIL,
                REG_A2,
                ORG_A,
                EVENT_A,
                uuid4(),
                ORG_A,
                EVENT_DRAFT,
                EMAIL,
            ),
        )
        conn.execute("DELETE FROM marathon.participant_auth_rate_limits")
        conn.execute("DELETE FROM marathon.participant_sessions")
        conn.execute("DELETE FROM marathon.participant_auth_challenges")
    yield
    with owner() as conn:
        # Remove everything this fixture added so later modules see the shared seed only.
        conn.execute("DELETE FROM marathon.participant_auth_rate_limits")
        conn.execute("DELETE FROM marathon.participant_sessions")
        conn.execute("DELETE FROM marathon.participant_auth_challenges")
        conn.execute(
            "DELETE FROM marathon.registrations WHERE id = ANY(%s) OR event_id = %s",
            ([REG_B, REG_OTHER, REG_A2], EVENT_DRAFT),
        )
        conn.execute("DELETE FROM marathon.events WHERE id = %s", (EVENT_DRAFT,))
        for event_id, status, published_at in saved:
            conn.execute(
                "UPDATE marathon.events SET status=%s, published_at=%s WHERE id=%s",
                (status, published_at, event_id),
            )
        conn.execute("UPDATE marathon.registrations SET status='active'")


@dataclass(frozen=True)
class Sent:
    """One captured email; recipient and code stay out of repr like EmailMessage."""

    message: EmailMessage

    @property
    def to(self) -> str:
        return self.message.to

    @property
    def code(self) -> str:
        found = re.search(r"\b(\d{6})\b", self.message.text_body)
        assert found is not None
        return found.group(1)


class Outbox(list[Sent]):
    """An EmailSender that records what it was asked to send."""

    def send(self, message: EmailMessage) -> None:
        self.append(Sent(message))


class BrokenSender:
    def send(self, message: EmailMessage) -> None:
        raise RuntimeError(f"provider said no to {message.to}")


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


def otp_app(settings, sender=None):
    return create_app(settings, verifier=TestVerifier(), email_sender=sender)


@pytest.fixture
def otp_client(settings, otp_world, outbox, monkeypatch):
    monkeypatch.setattr(auth_router, "RESPONSE_FLOOR_SECONDS", 0.05)
    app = otp_app(settings, outbox)
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as c:
        yield c


def ask(client, event_id=EVENT_A, bib="0001", email=EMAIL):
    return client.post(
        "/v1/participant/auth/challenges",
        json={"eventId": str(event_id), "bibNumber": bib, "registeredEmail": email},
    )


def submit(client, handle, code):
    return client.post("/v1/participant/auth/consume", json={"challenge": handle, "code": code})


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def sign_in(client, outbox, **kwargs):
    response = ask(client, **kwargs)
    assert response.status_code == 202
    return response.json()["challenge"], outbox[-1].code


def test_matched_and_unmatched_requests_look_the_same(otp_client, outbox):
    matched = ask(otp_client, email="  Runner@Example.INVALID ")
    assert matched.status_code == 202 and len(outbox) == 1
    assert outbox[0].to == EMAIL and len(outbox[0].code) == 6 and outbox[0].code.isdigit()
    for kwargs in (
        {"email": "other@example.invalid"},
        {"bib": "9999"},
        {"event_id": uuid4()},
        {"event_id": EVENT_DRAFT},
    ):
        unmatched = ask(otp_client, **kwargs)
        assert unmatched.status_code == 202
        assert unmatched.json().keys() == matched.json().keys()
        assert unmatched.json()["message"] == matched.json()["message"]
        assert len(unmatched.json()["challenge"]) == pytest.approx(
            len(matched.json()["challenge"]), abs=8
        )
    assert len(outbox) == 1


def test_correct_code_creates_bound_session_cookie(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    response = submit(otp_client, handle, code)
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    for part in (
        "participant_session=",
        "HttpOnly",
        "Secure",
        "SameSite=strict",
        "Path=/v1/participant",
        f"Max-Age={int(service.SESSION_TTL.total_seconds())}",
    ):
        assert part.lower() in cookie.lower()
    me = otp_client.get("/v1/participant/me")
    assert me.status_code == 200
    assert me.json()["registrationId"] == str(REG_A) and me.json()["eventId"] == str(EVENT_A)
    with owner() as conn:
        expires, created = conn.execute(
            "SELECT expires_at, created_at FROM marathon.participant_sessions"
        ).fetchone()
    assert expires - created == service.SESSION_TTL


def test_code_works_once_and_logout_revokes(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    assert submit(otp_client, handle, code).status_code == 204
    otp_client.cookies.clear()
    assert submit(otp_client, handle, code).status_code == 401
    handle, code = sign_in(otp_client, outbox)
    assert submit(otp_client, handle, code).status_code == 204
    token = otp_client.cookies.get("participant_session")
    assert otp_client.post("/v1/participant/auth/logout").status_code == 204
    otp_client.cookies.set("participant_session", token, path="/v1/participant")
    assert otp_client.get("/v1/participant/me").status_code == 401


def test_five_wrong_codes_lock_the_challenge(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    for _ in range(service.CODE_ATTEMPTS):
        assert submit(otp_client, handle, wrong(code)).status_code == 401
    assert submit(otp_client, handle, code).status_code == 401
    with owner() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM marathon.audit_events"
                " WHERE action='participant.login_code_locked'"
            ).fetchone()[0]
            >= 1
        )


def test_new_request_invalidates_previous_code(otp_client, outbox):
    first_handle, first_code = sign_in(otp_client, outbox)
    second_handle, second_code = sign_in(otp_client, outbox)
    assert submit(otp_client, first_handle, first_code).status_code == 401
    assert submit(otp_client, second_handle, second_code).status_code == 204


def test_expired_code_is_refused(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    with owner() as conn:
        conn.execute(
            "UPDATE marathon.participant_auth_challenges"
            " SET created_at = now() - interval '11 minutes',"
            " expires_at = now() - interval '1 minute'"
        )
    assert submit(otp_client, handle, code).status_code == 401


def test_failures_add_up_per_registration_across_challenges(otp_client, outbox):
    per_challenge = service.CODE_ATTEMPTS
    rounds = service.REGISTRATION_FAILURE_LIMIT // per_challenge
    for _ in range(rounds):
        handle, code = sign_in(otp_client, outbox)
        for _ in range(per_challenge):
            submit(otp_client, handle, wrong(code))
    handle, code = sign_in(otp_client, outbox)
    assert submit(otp_client, handle, code).status_code == 401
    # The lock is for a fixed period: once the failed challenges age out, sign-in works.
    with owner() as conn:
        conn.execute(
            "UPDATE marathon.participant_auth_challenges"
            " SET created_at = created_at - interval '31 minutes',"
            " expires_at = expires_at - interval '31 minutes' WHERE failed_attempt_count > 0"
        )
    assert submit(otp_client, handle, code).status_code == 204


def test_codes_per_registration_are_capped(otp_client, outbox, monkeypatch):
    monkeypatch.setattr(service, "EMAIL_REQUESTS_PER_HOUR", 100)
    for _ in range(service.REGISTRATION_CODES_PER_HOUR):
        sign_in(otp_client, outbox)
    sent = len(outbox)
    response = ask(otp_client)
    assert response.status_code == 202 and len(outbox) == sent


def test_email_and_source_limits_answer_429(otp_client, outbox, monkeypatch):
    for _ in range(service.EMAIL_REQUESTS_PER_HOUR):
        assert ask(otp_client, email="nobody@example.invalid").status_code == 202
    assert ask(otp_client, email="nobody@example.invalid").status_code == 429
    monkeypatch.setattr(service, "SOURCE_REQUESTS_PER_HOUR", 3)
    with owner() as conn:
        conn.execute("DELETE FROM marathon.participant_auth_rate_limits")
    for n in range(3):
        assert ask(otp_client, email=f"n{n}@example.invalid").status_code == 202
    assert ask(otp_client, email="n9@example.invalid").status_code == 429
    monkeypatch.setattr(service, "SOURCE_ATTEMPTS_PER_WINDOW", 2)
    with owner() as conn:
        conn.execute("DELETE FROM marathon.participant_auth_rate_limits")
    handle, code = sign_in(otp_client, outbox)
    assert submit(otp_client, handle, wrong(code)).status_code == 401
    assert submit(otp_client, handle, wrong(code)).status_code == 401
    assert submit(otp_client, handle, code).status_code == 429


def test_origin_is_required(otp_client, outbox):
    bare = {"Origin": "https://evil.invalid"}
    response = otp_client.post(
        "/v1/participant/auth/challenges",
        json={"eventId": str(EVENT_A), "bibNumber": "0001", "registeredEmail": EMAIL},
        headers=bare,
    )
    assert response.status_code == 403 and outbox == []
    handle, code = sign_in(otp_client, outbox)
    response = otp_client.post(
        "/v1/participant/auth/consume", json={"challenge": handle, "code": code}, headers=bare
    )
    assert response.status_code == 403
    assert submit(otp_client, handle, code).status_code == 204


def test_two_tenants_and_events_stay_separate(otp_client, outbox):
    handle_a, code_a = sign_in(otp_client, outbox, event_id=EVENT_A)
    handle_b, code_b = sign_in(otp_client, outbox, event_id=EVENT_B)
    handle_o, code_o = sign_in(otp_client, outbox, event_id=EVENT_OTHER)
    # A code only works with the handle it was issued with, across tenants and events.
    assert submit(otp_client, handle_b, code_a).status_code == 401
    assert submit(otp_client, handle_o, code_a).status_code == 401
    assert submit(otp_client, handle_a, code_b).status_code == 401
    assert submit(otp_client, handle_b, code_b).status_code == 204
    me = otp_client.get("/v1/participant/me").json()
    assert me["registrationId"] == str(REG_B) and me["eventId"] == str(EVENT_B)
    otp_client.cookies.clear()
    assert submit(otp_client, handle_o, code_o).status_code == 204
    me = otp_client.get("/v1/participant/me").json()
    assert me["registrationId"] == str(REG_OTHER) and me["eventId"] == str(EVENT_OTHER)
    with owner() as conn:
        rows = conn.execute(
            "SELECT organization_id, event_id, registration_id FROM marathon.participant_sessions"
        ).fetchall()
    assert set(rows) == {(ORG_B, EVENT_B, REG_B), (ORG_A, EVENT_OTHER, REG_OTHER)}


def test_a_tampered_handle_is_refused(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    parts = handle.split(".")
    parts[2] = parts[2][:-2] + ("AA" if parts[2][-2:] != "AA" else "BB")
    assert submit(otp_client, ".".join(parts), code).status_code == 401
    unmatched = ask(otp_client, email="other@example.invalid").json()["challenge"]
    assert submit(otp_client, unmatched, code).status_code == 401


def test_withdrawn_registration_gets_no_code_or_session(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    with owner() as conn:
        conn.execute("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (REG_A,))
    assert submit(otp_client, handle, code).status_code == 401
    sent = len(outbox)
    assert ask(otp_client).status_code == 202 and len(outbox) == sent


def test_code_is_stored_only_as_keyed_hash_and_never_logged(otp_client, outbox, caplog):
    caplog.set_level(logging.DEBUG)
    response = ask(otp_client)
    code = outbox[-1].code
    handle = response.json()["challenge"]
    bad = submit(otp_client, handle, wrong(code))
    assert bad.status_code == 401 and code not in bad.text and EMAIL not in bad.text
    with owner() as conn:
        (token_hash,) = conn.execute(
            "SELECT token_hash FROM marathon.participant_auth_challenges"
        ).fetchone()
    assert bytes(token_hash) != hashlib.sha256(code.encode()).digest()
    assert code.encode() not in bytes(token_hash)
    text = caplog.text
    for secret in (code, EMAIL, handle, "0001"):
        assert secret not in text
    assert code not in repr(outbox[-1]) and EMAIL not in repr(outbox[-1])
    with owner() as conn:
        metadata = conn.execute(
            "SELECT safe_metadata::text FROM marathon.audit_events"
            " WHERE action LIKE 'participant.%'"
        ).fetchall()
    assert metadata and all(EMAIL not in m and code not in m for (m,) in metadata)


def test_delivery_failure_keeps_the_generic_answer(settings, otp_world, caplog):
    app = otp_app(settings, BrokenSender())
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as client:
        response = ask(client)
    assert response.status_code == 202
    assert EMAIL not in caplog.text and "provider said no" not in caplog.text


def test_no_sender_means_unavailable(settings, otp_world):
    app = otp_app(settings)
    app.state.context = dataclasses.replace(app.state.context, email_sender=None)
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as client:
        assert ask(client).status_code == 503


def test_every_challenge_response_takes_the_floor(otp_client, outbox, monkeypatch):
    monkeypatch.setattr(auth_router, "RESPONSE_FLOOR_SECONDS", 0.3)
    for kwargs in ({}, {"email": "other@example.invalid"}, {"event_id": uuid4()}):
        started = time.monotonic()
        assert ask(otp_client, **kwargs).status_code == 202
        assert time.monotonic() - started >= 0.3


def test_rate_store_and_resolver_are_reachable_only_through_functions(otp_world):
    # SQLAlchemy URLs carry a driver suffix that libpq does not accept.
    app_dsn = os.environ["MARATHON_APP_DSN"].replace("+psycopg", "")
    public_dsn = os.environ["MARATHON_PUBLIC_DSN"].replace("+psycopg", "")
    with psycopg.connect(app_dsn, autocommit=True) as conn:
        for statement in (
            "SELECT * FROM marathon.participant_auth_rate_limits",
            "INSERT INTO marathon.participant_auth_rate_limits"
            " VALUES (decode(repeat('00',32),'hex'), now(), 1)",
            "DELETE FROM marathon.participant_auth_rate_limits",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            conn.execute("SELECT marathon.participant_auth_rate_hit('\\x00'::bytea, 60, 1)")
        bucket = os.urandom(32)
        hits = [
            conn.execute(
                "SELECT marathon.participant_auth_rate_hit(%s, 60, 2)", (bucket,)
            ).fetchone()[0]
            for _ in range(3)
        ]
        assert hits == [True, True, False]
        assert (
            conn.execute(
                "SELECT marathon.participant_event_organization(%s)", (EVENT_DRAFT,)
            ).fetchone()[0]
            is None
        )
    with psycopg.connect(public_dsn, autocommit=True) as conn:
        for statement in (
            "SELECT marathon.participant_event_organization(gen_random_uuid())",
            "SELECT marathon.participant_auth_rate_hit(decode(repeat('00',32),'hex'), 60, 1)",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
