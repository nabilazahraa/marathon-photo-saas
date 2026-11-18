"""Signed Cognito tokens through real subject resolution and database authorization."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from marathon_api.auth import CognitoVerifier
from marathon_api.main import create_app


@pytest.fixture
def bootstrap_module():
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[3] / "scripts/bootstrap_platform_admin.py"
    spec = importlib.util.spec_from_file_location("bootstrap_platform_admin", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "dsn,subject,email",
    [
        ("postgresql://localhost/marathon_photo_dev", "not-a-subject", None),
        (
            "postgresql://localhost/marathon_photo_dev",
            str(uuid4()),
            "NotNormalized@example.invalid",
        ),
        ("postgresql://localhost/marathon_photo_dev", str(uuid4()), "invalid"),
        ("postgresql://remote.invalid/marathon_photo_dev", str(uuid4()), None),
        ("postgresql://localhost/production", str(uuid4()), None),
        ("dbname=marathon_photo_dev", str(uuid4()), None),
        ("host=localhost hostaddr=192.0.2.1 dbname=marathon_photo_dev", str(uuid4()), None),
    ],
)
def test_initial_admin_guards_refuse_before_connecting(bootstrap_module, dsn, subject, email):
    with pytest.raises(ValueError):
        bootstrap_module.grant_initial_admin(dsn, subject, email)


def test_signed_login_requires_exact_active_database_identity(settings, seeded, monkeypatch):
    import os

    issuer = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = CognitoVerifier(issuer, "syntheticclient")
    # Exercise PyJWKClient parsing/key selection, JWT signature verification, then real DB.
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update(kid="synthetic", use="sig", alg="RS256")
    monkeypatch.setattr(verifier.jwks, "fetch_data", lambda: {"keys": [jwk]})

    def token(subject, **overrides):
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "iss": issuer,
                "client_id": "syntheticclient",
                "token_use": "access",
                "iat": now,
                "exp": now + timedelta(minutes=5),
                "sub": subject,
                **overrides,
            },
            key,
            algorithm="RS256",
            headers={"kid": "synthetic"},
        )

    def headers(value):
        return {"Authorization": f"Bearer {value}"}

    with TestClient(create_app(settings, verifier=verifier), base_url="https://testserver") as c:
        orgs = "/v1/organizer/organizations"
        assert c.get(orgs, headers=headers(token("owner-a"))).status_code == 200
        assert (
            c.get("/v1/admin/organizations", headers=headers(token("owner-a"))).status_code == 403
        )
        assert c.get(orgs, headers=headers(token("unknown-sub"))).status_code == 401
        assert c.get(orgs, headers=headers(token("owner-a", exp=1))).status_code == 401
        assert c.get(orgs, headers=headers(token("owner-a", client_id="other"))).status_code == 401
        assert c.get(orgs, headers=headers(token("owner-a", token_use="id"))).status_code == 401
        assert c.get(orgs, headers=headers("malformed")).status_code == 401
        for value in [
            token("unknown-sub"),
            token("owner-a", exp=1),
            token("owner-a", client_id="other"),
            token("owner-a", token_use="id"),
            "malformed",
        ]:
            assert c.get("/v1/staff/invitations", headers=headers(value)).status_code == 401
            assert (
                c.post(
                    f"/v1/staff/invitations/{uuid4()}/accept",
                    headers=headers(value),
                    json={"invitationRevision": 1},
                ).status_code
                == 401
            )

        subject = str(uuid4())
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            user = conn.execute(
                "INSERT INTO marathon.app_users(auth_subject,email_normalized) "
                "VALUES (%s, 'a@example.invalid') RETURNING id",
                (subject,),
            ).fetchone()[0]
        try:
            # Same email as an owner confers neither tenant nor platform rights.
            response = c.get(orgs, headers=headers(token(subject)))
            assert response.status_code == 200 and response.json()["items"] == []
            assert (
                c.get("/v1/admin/organizations", headers=headers(token(subject))).status_code == 403
            )
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
                conn.execute("UPDATE marathon.app_users SET status='disabled' WHERE id=%s", (user,))
            assert c.get(orgs, headers=headers(token(subject))).status_code == 401
        finally:
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
                conn.execute("DELETE FROM marathon.app_users WHERE id=%s", (user,))


def test_access_token_expiry_rechecked_on_staff_and_admin_requests(settings, seeded, monkeypatch):
    """Freeze PyJWT's clock only; use real signatures, resolver and admin DB functions."""
    import os

    start = datetime(2030, 1, 1, tzinfo=UTC)

    class Clock(datetime):
        instant = start

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

    monkeypatch.setattr(jwt.api_jwt, "datetime", Clock)
    issuer = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = CognitoVerifier(issuer, "syntheticclient")
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update(kid="synthetic", use="sig", alg="RS256")
    monkeypatch.setattr(verifier.jwks, "fetch_data", lambda: {"keys": [jwk]})
    subject = str(uuid4())
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        user = conn.execute(
            "INSERT INTO marathon.app_users(auth_subject,email_normalized) "
            "VALUES (%s, 'expiry-admin@example.invalid') RETURNING id",
            (subject,),
        ).fetchone()[0]
        conn.execute("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (user,))
    try:
        token = jwt.encode(
            {
                "iss": issuer,
                "client_id": "syntheticclient",
                "token_use": "access",
                "sub": subject,
                "iat": int(start.timestamp()),
                "exp": int(start.timestamp()) + 60,
            },
            key,
            algorithm="RS256",
            headers={"kid": "synthetic"},
        )
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(
            create_app(settings, verifier=verifier), base_url="https://testserver"
        ) as c:
            for delta, status in [(0, 200), (59_999, 200), (60_000, 401), (60_001, 401)]:
                Clock.instant = start + timedelta(milliseconds=delta)
                for path in [
                    "/v1/organizer/organizations",
                    "/v1/admin/organizations",
                    "/v1/staff/invitations",
                ]:
                    assert c.get(path, headers=headers).status_code == status
                if status == 401:
                    assert (
                        c.post(
                            f"/v1/staff/invitations/{uuid4()}/accept",
                            headers=headers,
                            json={"invitationRevision": 1},
                        ).status_code
                        == 401
                    )
            # A still-valid token cannot revive a revoked database admin grant.
            Clock.instant = start
            with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
                conn.execute(
                    "UPDATE marathon.platform_admins SET status='revoked', revoked_at=now() "
                    "WHERE user_id=%s",
                    (user,),
                )
            assert c.get("/v1/admin/organizations", headers=headers).status_code == 403
    finally:
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            conn.execute("DELETE FROM marathon.platform_admins WHERE user_id=%s", (user,))
            conn.execute("DELETE FROM marathon.app_users WHERE id=%s", (user,))


def test_initial_admin_grant_is_exact_local_atomic_and_one_time(
    seeded, monkeypatch, bootstrap_module
):
    import os
    from contextlib import contextmanager

    module = bootstrap_module
    dsn = os.environ["MARATHON_TEST_DSN"]
    for invalid_dsn in [
        "postgresql://localhost/production",
        "postgresql://remote.invalid/marathon_photo_dev",
    ]:
        with pytest.raises(ValueError):
            module.grant_initial_admin(invalid_dsn, str(uuid4()))
    # Use real SQL in the harness's disposable database, rolling back all setup/results.
    # The wrapper supplies savepoints, not mocked query results or an alternative DB.
    with psycopg.connect(dsn) as conn, conn.transaction(force_rollback=True):
        assert conn.info.dbname.startswith("marathon_photo_test_")
        conn.execute("DELETE FROM marathon.platform_admins")

        @contextmanager
        def connection(*args, **kwargs):
            with conn.transaction():
                yield conn

        monkeypatch.setattr(module.psycopg, "connect", connection)
        subject, disabled = str(uuid4()), str(uuid4())
        user = conn.execute(
            "INSERT INTO marathon.app_users(auth_subject,email_normalized) "
            "VALUES (%s, 'bootstrap@example.invalid') RETURNING id",
            (subject,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO marathon.app_users(auth_subject,email_normalized,status) "
            "VALUES (%s, 'bootstrap@example.invalid', 'disabled')",
            (disabled,),
        )
        for invalid in [str(uuid4()), disabled, "not-a-subject"]:
            with pytest.raises(ValueError):
                module.grant_initial_admin(dsn, invalid)
            assert conn.execute("SELECT count(*) FROM marathon.platform_admins").fetchone()[0] == 0
        module.grant_initial_admin(dsn, subject)
        assert conn.execute("SELECT user_id FROM marathon.platform_admins").fetchall() == [(user,)]
        assert (
            conn.execute(
                "SELECT count(*) FROM marathon.platform_audit_events "
                "WHERE actor_user_id=%s AND action='platform_admin.initial_grant'",
                (user,),
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(ValueError):
            module.grant_initial_admin(dsn, subject)
        conn.execute("DELETE FROM marathon.platform_admins")
        new_subject = str(uuid4())
        module.grant_initial_admin(dsn, new_subject, "bootstrap@example.invalid")
        # Even duplicate email metadata never links or upgrades the previous identity.
        assert conn.execute(
            "SELECT u.auth_subject FROM marathon.platform_admins p "
            "JOIN marathon.app_users u ON u.id=p.user_id"
        ).fetchall() == [(new_subject,)]
        conn.execute("DELETE FROM marathon.platform_admins")
        with pytest.raises(ValueError):
            module.grant_initial_admin(dsn, disabled, "bootstrap@example.invalid")
