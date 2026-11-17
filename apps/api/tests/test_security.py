from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from pydantic import ValidationError

from marathon_api.auth import CognitoVerifier
from marathon_api.main import create_app
from marathon_api.participant import Credentials, SyntheticChallengeAdapter
from marathon_api.settings import Settings


def config(**changes):
    values = dict(
        environment="test",
        app_dsn="postgresql://scoped_app@localhost/marathon_photo_test_unit",
        identity_dsn="postgresql://scoped_identity@localhost/marathon_photo_test_unit",
        locator_keys={"current": "x" * 48, "previous": "y" * 48},
        locator_active_kid="current",
    )
    return Settings(_env_file=None, **(values | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"app_dsn": "postgresql://postgres@localhost/test"},
        {"app_dsn": "sqlite:///test.db"},
        {"locator_keys": {"current": "short"}},
        {"locator_active_kid": "absent"},
        {"environment": "production", "cognito_issuer": "", "cognito_client_id": ""},
    ],
)
def test_settings_fail_closed(changes):
    with pytest.raises(ValidationError):
        config(**changes)


def test_no_synthetic_identity_or_challenge_adapter_outside_tests():
    settings = config(environment="development")
    with pytest.raises(RuntimeError):
        create_app(settings, verifier=SimpleNamespace(verify=lambda value: "forged"))
    with pytest.raises(RuntimeError):
        SyntheticChallengeAdapter(None, settings)


def test_locator_rotation_and_tampering():
    keys = Credentials(config())
    org, event, record = uuid4(), uuid4(), uuid4()
    token, digest = keys.issue(org, event, record)
    verified = keys.verify(token)
    assert (verified.organization_id, verified.event_id, verified.record_id) == (org, event, record)
    assert len(digest) == 32
    rotated = Credentials(config(locator_active_kid="previous"))
    assert rotated.verify(token) == verified
    fields = token.split(".")
    variants = [
        "bad",
        ".".join(["v2", *fields[1:]]),
        ".".join([fields[0], "unknown", *fields[2:]]),
        ".".join([*fields[:2], "altered", *fields[3:]]),
        ".".join([*fields[:3], "badsecret", fields[4]]),
        ".".join([*fields[:4], "invalidsignature"]),
    ]
    for value in variants:
        with pytest.raises(HTTPException) as exc:
            keys.verify(value)
        assert exc.value.status_code == 401


@pytest.fixture
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"iss": "https://other.invalid"},
        {"client_id": "other"},
        {"token_use": "id"},
        {"exp": 1},
        {"sub": ""},
        {"iat": 9999999999},
        {"exp": None},
    ],
)
def test_cognito_verification_checks_real_signatures(monkeypatch, signing_key, change):
    issuer = "https://cognito-idp.us-east-1.amazonaws.com/synthetic"
    verifier = CognitoVerifier(issuer, "synthetic-client")
    monkeypatch.setattr(
        verifier.jwks,
        "get_signing_key_from_jwt",
        lambda token: SimpleNamespace(key=signing_key.public_key()),
    )
    now = datetime.now(UTC)
    claims = {
        "iss": issuer,
        "client_id": "synthetic-client",
        "token_use": "access",
        "sub": "synthetic-sub",
        "exp": now + timedelta(minutes=5),
        "iat": now,
    } | change
    token = jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "synthetic"})
    if not change:
        assert verifier.verify(token) == "synthetic-sub"
    else:
        with pytest.raises(HTTPException) as exc:
            verifier.verify(token)
        assert exc.value.status_code == 401


def test_wrong_signing_key_and_algorithm(monkeypatch, signing_key):
    verifier = CognitoVerifier("https://cognito-idp.us-east-1.amazonaws.com/test", "test")
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        verifier.jwks,
        "get_signing_key_from_jwt",
        lambda token: SimpleNamespace(key=other.public_key()),
    )
    for token in [
        jwt.encode({"sub": "fake"}, signing_key, algorithm="RS256"),
        jwt.encode({"sub": "fake"}, "x" * 48, algorithm="HS256"),
    ]:
        with pytest.raises(HTTPException):
            verifier.verify(token)


def test_settings_errors_hide_credentials():
    with pytest.raises(ValidationError) as exc:
        config(app_dsn="postgresql://postgres:synthetic-private-password@localhost/db")
    assert "synthetic-private-password" not in str(exc.value)
