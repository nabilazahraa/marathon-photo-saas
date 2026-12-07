import os
from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, ORG_B, REG_A
from fastapi import HTTPException
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from marathon_api.database import check_role, make_engine
from marathon_api.models import Base, Event
from marathon_api.participant import SyntheticChallengeAdapter


def headers(user="owner-a"):
    return {"Authorization": f"Bearer {user}"}


def mutate(sql):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(sql)


def test_health_and_readiness(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}


def test_organizations_resolve_from_identity(client):
    response = client.get("/v1/organizer/organizations", headers=headers())
    assert response.status_code == 200
    assert response.json()["items"] == [
        {"organizationId": str(ORG_A), "organizationName": "Synthetic A", "role": "owner"}
    ]


@pytest.mark.parametrize("auth", [{}, headers("bad"), {"Authorization": "Basic owner-a"}])
def test_identity_required(client, auth):
    assert client.get("/v1/organizer/organizations", headers=auth).status_code == 401


def test_jwt_alone_grants_no_membership(client):
    assert client.get("/v1/organizer/organizations", headers=headers("stranger")).json() == {
        "items": []
    }
    assert (
        client.get(
            f"/v1/organizer/events?organizationId={ORG_A}", headers=headers("stranger")
        ).status_code
        == 403
    )


def test_tenant_selection_and_cross_tenant_event(client):
    assert (
        client.get(f"/v1/organizer/events?organizationId={ORG_B}", headers=headers()).status_code
        == 403
    )
    assert client.get(f"/v1/organizer/events/{EVENT_B}", headers=headers()).status_code == 404
    response = client.get(f"/v1/organizer/events?organizationId={ORG_A}", headers=headers())
    assert {row["id"] for row in response.json()["items"]} == {str(EVENT_A), str(EVENT_OTHER)}


def test_photographer_sees_only_assigned_event(client):
    response = client.get(
        f"/v1/organizer/events?organizationId={ORG_A}", headers=headers("photographer-a")
    )
    assert [row["id"] for row in response.json()["items"]] == [str(EVENT_A)]
    assert (
        client.get(
            f"/v1/organizer/events/{EVENT_OTHER}", headers=headers("photographer-a")
        ).status_code
        == 403
    )


@pytest.mark.parametrize("method,path", [("post", "registrations/imports"), ("get", "orders")])
def test_photographer_has_no_roster_or_billing(client, method, path):
    assert (
        client.request(
            method, f"/v1/organizer/events/{EVENT_A}/{path}", headers=headers("photographer-a")
        ).status_code
        == 403
    )


def test_upload_batch_requires_body_and_assignment(client):
    assert (
        client.post(
            f"/v1/organizer/events/{EVENT_A}/upload-batches", headers=headers("photographer-a")
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/v1/organizer/events/{EVENT_OTHER}/upload-batches", headers=headers("photographer-a")
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE role='owner'",
        "UPDATE marathon.organizations SET status='suspended'",
        "UPDATE marathon.app_users SET status='disabled'",
    ],
)
def test_revocation_takes_effect(client, statement):
    mutate(statement)
    assert client.get(
        f"/v1/organizer/events?organizationId={ORG_A}", headers=headers()
    ).status_code in {401, 403}


def test_assignment_revocation(client):
    mutate("UPDATE marathon.event_staff_assignments SET status='revoked'")
    assert (
        client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers("photographer-a")).status_code
        == 403
    )


def test_missing_context_and_pool_reuse(client):
    db = client.app.state.db
    for org in [ORG_A, ORG_B, ORG_A]:
        with db.tenant(org) as session:
            assert {e.organization_id for e in session.scalars(select(Event))} == {org}
        with Session(db.app) as session, session.begin():
            assert (
                session.scalar(
                    text("SELECT nullif(current_setting('marathon.organization_id', true), '')")
                )
                is None
            )
            assert list(session.scalars(select(Event))) == []
    with pytest.raises(DBAPIError), Session(db.app) as session, session.begin():
        session.execute(
            text(
                "INSERT INTO marathon.events(organization_id,name,slug) "
                "VALUES (:org,'Denied','denied')"
            ),
            {"org": ORG_A},
        )


def test_cross_tenant_writes_and_reads_use_real_login(client):
    db = client.app.state.db
    with db.tenant(ORG_A) as session:
        assert session.get(Event, EVENT_B) is None
        assert (
            session.execute(
                text("UPDATE marathon.events SET name='bad' WHERE id=:id"), {"id": EVENT_B}
            ).rowcount
            == 0
        )
    with pytest.raises(DBAPIError), db.tenant(ORG_A) as session:
        session.execute(
            text(
                "INSERT INTO marathon.events(organization_id,name,slug) "
                "VALUES (:org,'Denied','denied')"
            ),
            {"org": ORG_B},
        )
    with db.tenant(ORG_A) as session:
        assert (
            session.scalar(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
            )
            is False
        )


def test_rollback_clears_context(client):
    db = client.app.state.db
    with pytest.raises(RuntimeError), db.tenant(ORG_A):
        raise RuntimeError("synthetic rollback")
    with db.app.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT nullif(current_setting('marathon.organization_id', true), '')")
            )
            is None
        )


def test_core_mappings_match_database(client):
    inspector = inspect(client.app.state.db.app)
    for table in Base.metadata.tables.values():
        actual = {c["name"]: c for c in inspector.get_columns(table.name, schema="marathon")}
        assert set(table.columns.keys()) == set(actual)
        for column in table.columns:
            assert column.nullable == actual[column.name]["nullable"]


def test_unsafe_principal_rejected(client):
    from psycopg.conninfo import conninfo_to_dict
    from sqlalchemy import URL

    p = conninfo_to_dict(os.environ["MARATHON_TEST_DSN"])
    engine = make_engine(
        URL.create(
            "postgresql+psycopg",
            username=p["user"],
            password=p.get("password"),
            host=p["host"],
            port=int(p["port"]),
            database=p["dbname"],
        ).render_as_string(hide_password=False)
    )
    try:
        with pytest.raises(RuntimeError):
            check_role(engine, "marathon_app_role")
    finally:
        engine.dispose()


@contextmanager
def event_published(event_id=EVENT_A):
    """Publish a seeded event for the test and restore its status after (P4-002: sessions
    work only while their event is published)."""
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        saved = conn.execute(
            "SELECT status, published_at FROM marathon.events WHERE id=%s", (event_id,)
        ).fetchone()
        conn.execute(
            "UPDATE marathon.events SET status='published', published_at=now() WHERE id=%s",
            (event_id,),
        )
    try:
        yield
    finally:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            conn.execute(
                "UPDATE marathon.events SET status=%s, published_at=%s WHERE id=%s",
                (*saved, event_id),
            )


@pytest.fixture
def published_a(seeded):
    with event_published(EVENT_A):
        yield


def stub_sign_in(client, settings) -> None:
    """Test-only session through the synthetic adapter, which has no HTTP route (P4-001).
    The emailed-code sign-in and its cookie are covered in test_participant_otp.py. The
    session works only while EVENT_A is published: use the published_a fixture."""
    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    session_token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    client.cookies.set("participant_session", session_token, path="/v1/participant")


def test_participant_single_use_secure_cookie_and_identity(client, settings, published_a):
    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    token = adapter.issue(ORG_A, EVENT_A, REG_A)
    session_token = adapter.consume(token)
    with pytest.raises(HTTPException) as again:
        adapter.consume(token)
    assert again.value.status_code == 401
    # The old token-consuming route is gone: a stub token is not a challenge handle.
    assert (
        client.post(
            "/v1/participant/auth/consume",
            json={"challenge": token, "code": "123456"},
            headers={"Origin": settings.allowed_origin},
        ).status_code
        == 401
    )
    client.cookies.set("participant_session", session_token, path="/v1/participant")
    assert client.get("/v1/participant/me").json() == {
        "eventId": str(EVENT_A),
        "registrationId": str(REG_A),
        "bibNumber": "0001",
        "hasFaceEnrollment": False,
    }
    assert client.post("/v1/participant/auth/logout").status_code == 403
    assert (
        client.post(
            "/v1/participant/auth/logout", headers={"Origin": settings.allowed_origin}
        ).status_code
        == 204
    )
    assert client.get("/v1/participant/me").status_code == 401


@pytest.mark.parametrize("mode", ["expired", "consumed", "attempts", "withdrawn", "wrong-purpose"])
def test_invalid_challenge_states(client, settings, mode):
    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    token = adapter.issue(ORG_A, EVENT_A, REG_A)
    locator = adapter.credentials.verify(token)
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        if mode == "expired":
            conn.execute(
                "UPDATE marathon.participant_auth_challenges SET "
                "created_at=now()-interval '2 hour', "
                "expires_at=now()-interval '1 hour' WHERE id=%s",
                (locator.record_id,),
            )
        elif mode == "consumed":
            conn.execute(
                "UPDATE marathon.participant_auth_challenges SET consumed_at=now() WHERE id=%s",
                (locator.record_id,),
            )
        elif mode == "attempts":
            conn.execute(
                "UPDATE marathon.participant_auth_challenges SET "
                "failed_attempt_count=5 WHERE id=%s",
                (locator.record_id,),
            )
        elif mode == "wrong-purpose":
            conn.execute(
                "UPDATE marathon.participant_auth_challenges SET purpose='download' WHERE id=%s",
                (locator.record_id,),
            )
        else:
            conn.execute("UPDATE marathon.registrations SET status='withdrawn'")
    with pytest.raises(HTTPException) as refused:
        adapter.consume(token)
    assert refused.value.status_code == 401


@pytest.mark.parametrize(
    "mode",
    [
        "expired",
        "revoked",
        "withdrawn",
        "wrong-event",
        "wrong-org",
        "wrong-secret",
        "unpublished",
        "archived",
        "org-suspended",
    ],
)
def test_session_validation(client, settings, mode, published_a):
    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
    locator = adapter.credentials.verify(token)
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        if mode == "expired":
            conn.execute(
                "UPDATE marathon.participant_sessions SET "
                "created_at=now()-interval '2 hour', "
                "expires_at=now()-interval '1 hour' WHERE id=%s",
                (locator.record_id,),
            )
        elif mode == "revoked":
            conn.execute(
                "UPDATE marathon.participant_sessions SET revoked_at=now() WHERE id=%s",
                (locator.record_id,),
            )
        elif mode == "withdrawn":
            conn.execute("UPDATE marathon.registrations SET status='withdrawn'")
        elif mode in {"unpublished", "archived"}:
            # P4-002: a session ends when its event stops being published.
            conn.execute(
                "UPDATE marathon.events SET status=%s WHERE id=%s",
                ("review" if mode == "unpublished" else "archived", EVENT_A),
            )
        elif mode == "org-suspended":
            conn.execute(
                "UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_A,)
            )
        else:
            token, _ = adapter.credentials.issue(
                ORG_B if mode == "wrong-org" else ORG_A,
                EVENT_OTHER if mode == "wrong-event" else EVENT_A,
                locator.record_id,
            )
    client.cookies.set("participant_session", token, path="/v1/participant")
    assert client.get("/v1/participant/me").status_code == 401


def test_generic_challenge_and_reject_client_identity(client, settings):
    payload = {"eventId": str(EVENT_A), "bibNumber": "0001", "registeredEmail": "a@example.invalid"}
    origin = {"Origin": settings.allowed_origin}
    first = client.post("/v1/participant/auth/challenges", json=payload, headers=origin)
    second = client.post(
        "/v1/participant/auth/challenges",
        json={**payload, "eventId": str(uuid4())},
        headers=origin,
    )
    assert first.status_code == second.status_code == 202
    # Each answer carries its own handle; nothing else tells the two apart.
    assert first.json().keys() == second.json().keys() == {"challenge", "message"}
    assert first.json()["message"] == second.json()["message"]
    assert (
        client.post(
            "/v1/participant/auth/challenges", json={**payload, "registrationId": str(REG_A)}
        ).status_code
        == 422
    )


def test_errors_and_logs_do_not_leak_inputs(client, caplog):
    secret = "synthetic-sensitive-token"
    with caplog.at_level("INFO", logger="marathon.requests"):
        response = client.get(
            f"/v1/organizer/events?organizationId={secret}", headers=headers(secret)
        )
    assert secret not in response.text
    assert secret not in caplog.text
    assert response.headers["x-request-id"] == response.json()["requestId"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("application/problem+json")


def test_concurrent_challenge_consumption_is_atomic(client, settings):
    from concurrent.futures import ThreadPoolExecutor

    adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
    token = adapter.issue(ORG_A, EVENT_A, REG_A)

    def consume():
        try:
            return adapter.consume(token)
        except HTTPException as exc:
            assert exc.status_code == 401
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: consume(), range(2)))
    assert sum(value is not None for value in results) == 1


def test_identity_role_cannot_read_tenant_tables(client):
    with pytest.raises(DBAPIError), client.app.state.db.identity.connect() as conn:
        conn.execute(text("SELECT * FROM marathon.registrations"))


def test_runtime_payloads_validate_against_product_contract(client, settings, published_a):
    from pathlib import Path

    import yaml
    from openapi_schema_validator import OAS30Validator

    contract = yaml.safe_load(
        (
            Path(__file__).resolve().parents[3] / "docs/api/marathon_photo_openapi_v0_3.yaml"
        ).read_text()
    )
    schemas = contract["components"]["schemas"]

    def resolve(schema):
        if isinstance(schema, dict):
            if "$ref" in schema:
                return resolve(schemas[schema["$ref"].split("/")[-1]])
            return {key: resolve(value) for key, value in schema.items()}
        if isinstance(schema, list):
            return [resolve(value) for value in schema]
        return schema

    organization = client.get("/v1/organizer/organizations", headers=headers()).json()["items"][0]
    event = client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers()).json()
    stub_sign_in(client, settings)
    participant = client.get("/v1/participant/me").json()
    for name, payload in [
        ("OrganizationMembership", organization),
        ("OrganizerEvent", event),
        ("ParticipantContext", participant),
    ]:
        OAS30Validator(resolve(schemas[name])).validate(payload)


def test_local_start_without_cognito_has_health_but_no_auth_bypass(settings, seeded):
    from fastapi.testclient import TestClient

    from marathon_api.main import create_app

    local_settings = settings.model_copy(
        update={"environment": "development", "cognito_issuer": "", "cognito_client_id": ""}
    )
    with TestClient(create_app(local_settings)) as local:
        assert local.get("/health/ready").status_code == 200
        assert local.get("/v1/organizer/organizations", headers=headers()).status_code == 503
        # Outside test there is no sender unless one is configured, so no code can be sent.
        assert (
            local.post(
                "/v1/participant/auth/challenges",
                json={
                    "eventId": str(EVENT_A),
                    "bibNumber": "0001",
                    "registeredEmail": "a@example.invalid",
                },
                headers={"Origin": local_settings.allowed_origin},
            ).status_code
            == 503
        )
