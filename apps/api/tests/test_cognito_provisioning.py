"""AWS SDK Stubber only: static fake credentials; no network or outbound messages."""

from uuid import uuid4

import boto3
import pytest
from botocore.stub import Stubber
from fastapi import HTTPException
from pydantic import ValidationError
from test_security import config

from marathon_api.cognito_provisioner import CognitoProvisioner, configured_provisioner

POOL = "us-east-1_Synthetic"
EMAIL = "provisioning@example.invalid"
LOOKUP = {"UserPoolId": POOL, "Username": EMAIL}


def provider_user(**changes):
    return {
        "Username": "synthetic-provider-username",
        "Enabled": True,
        "UserStatus": "CONFIRMED",
        "UserAttributes": [
            {"Name": "sub", "Value": str(uuid4())},
            {"Name": "email", "Value": EMAIL},
        ],
        **changes,
    }


@pytest.fixture
def sdk():
    client = boto3.client(
        "cognito-idp",
        region_name="us-east-1",
        aws_access_key_id="synthetic",
        aws_secret_access_key="synthetic",
    )
    with Stubber(client) as stub:
        yield CognitoProvisioner(client, POOL), stub
        stub.assert_no_pending_responses()


def test_existing_user_uses_provider_subject(sdk):
    adapter, stub = sdk
    user = provider_user()
    stub.add_response("admin_get_user", user, LOOKUP)
    assert adapter.ensure_user(EMAIL) == user["UserAttributes"][0]["Value"]


@pytest.mark.parametrize("race", [False, True])
def test_create_suppresses_delivery_and_duplicate_race_resolves_subject(sdk, race):
    adapter, stub = sdk
    user = provider_user(UserStatus="FORCE_CHANGE_PASSWORD")
    stub.add_client_error("admin_get_user", "UserNotFoundException", expected_params=LOOKUP)
    create = {
        **LOOKUP,
        "UserAttributes": [{"Name": "email", "Value": EMAIL}],
        "MessageAction": "SUPPRESS",
        "ForceAliasCreation": False,
    }
    if race:
        stub.add_client_error(
            "admin_create_user", "UsernameExistsException", expected_params=create
        )
    else:
        stub.add_response("admin_create_user", {"User": {"Username": user["Username"]}}, create)
    stub.add_response(
        "admin_get_user",
        user,
        {"UserPoolId": POOL, "Username": EMAIL if race else user["Username"]},
    )
    assert adapter.ensure_user(EMAIL) == user["UserAttributes"][0]["Value"]


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"Enabled": False}, 409),
        ({"UserStatus": "UNCONFIRMED"}, 409),
        ({"UserAttributes": [{"Name": "email", "Value": "other@example.invalid"}]}, 409),
        ({"UserAttributes": [{"Name": "email", "Value": EMAIL}]}, 503),
        (
            {
                "UserAttributes": [
                    {"Name": "email", "Value": EMAIL},
                    {"Name": "sub", "Value": "bad"},
                ]
            },
            503,
        ),
        (
            {
                "UserAttributes": [
                    {"Name": "email", "Value": EMAIL},
                    {"Name": "email", "Value": EMAIL},
                ]
            },
            409,
        ),
    ],
)
def test_unusable_or_malformed_identity_fails_closed(sdk, changes, status):
    adapter, stub = sdk
    stub.add_response("admin_get_user", provider_user(**changes), LOOKUP)
    with pytest.raises(HTTPException) as failure:
        adapter.ensure_user(EMAIL)
    assert failure.value.status_code == status
    assert EMAIL not in str(failure.value.detail)


@pytest.mark.parametrize(
    "code", ["TooManyRequestsException", "NotAuthorizedException", "InternalErrorException"]
)
def test_provider_failures_are_safe_unavailable(sdk, code):
    adapter, stub = sdk
    stub.add_client_error(
        "admin_get_user", code, "synthetic private detail", expected_params=LOOKUP
    )
    with pytest.raises(HTTPException) as failure:
        adapter.ensure_user(EMAIL)
    assert failure.value.status_code == 503
    assert "private" not in str(failure.value.detail)


def test_creation_failure_never_retries_with_email_or_alias_takeover(sdk):
    adapter, stub = sdk
    stub.add_client_error("admin_get_user", "UserNotFoundException", expected_params=LOOKUP)
    stub.add_client_error(
        "admin_create_user",
        "AliasExistsException",
        expected_params={
            **LOOKUP,
            "UserAttributes": [{"Name": "email", "Value": EMAIL}],
            "MessageAction": "SUPPRESS",
            "ForceAliasCreation": False,
        },
    )
    with pytest.raises(HTTPException) as failure:
        adapter.ensure_user(EMAIL)
    assert failure.value.status_code == 409


def test_disabled_guard_precedes_sdk_construction_and_dev_cannot_enable(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Disabled provisioning must not create an AWS SDK client")

    monkeypatch.setattr(boto3, "client", forbidden)
    assert configured_provisioner(config()) is None
    for environment in ["test", "development"]:
        with pytest.raises(ValidationError):
            config(environment=environment, staff_provisioning="cognito")


ISSUER = f"https://cognito-idp.us-east-1.amazonaws.com/{POOL}"


def test_hosted_dev_stack_may_enable_but_test_never(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Settings validation must not create an AWS SDK client")

    monkeypatch.setattr(boto3, "client", forbidden)
    enabled = dict(staff_provisioning="cognito", cognito_issuer=ISSUER)
    settings = config(environment="development", staff_provisioning_dev_stack=True, **enabled)
    assert settings.staff_invite_email == "suppress"
    with pytest.raises(ValidationError):
        config(environment="test", staff_provisioning_dev_stack=True, **enabled)
    with pytest.raises(ValidationError):
        config(
            environment="development",
            staff_provisioning_dev_stack=True,
            staff_provisioning="cognito",
            cognito_issuer="https://example.invalid/pool",
        )


def test_invitation_email_requires_cognito_provisioning():
    with pytest.raises(ValidationError):
        config(staff_invite_email="cognito")


def test_configured_invitation_email_reaches_the_adapter(monkeypatch):
    created = []
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: created.append(args) or object())
    for mode, sends in [("suppress", False), ("cognito", True)]:
        adapter = configured_provisioner(
            config(
                environment="development",
                staff_provisioning_dev_stack=True,
                staff_provisioning="cognito",
                cognito_issuer=ISSUER,
                staff_invite_email=mode,
            )
        )
        assert isinstance(adapter, CognitoProvisioner)
        assert adapter.send_invitation is sends
        assert adapter.pool_id == POOL
    assert created == [("cognito-idp",), ("cognito-idp",)]


def test_invitation_mode_lets_cognito_email_a_temporary_password():
    client = boto3.client(
        "cognito-idp",
        region_name="us-east-1",
        aws_access_key_id="synthetic",
        aws_secret_access_key="synthetic",
    )
    user = provider_user(UserStatus="FORCE_CHANGE_PASSWORD")
    with Stubber(client) as stub:
        stub.add_client_error("admin_get_user", "UserNotFoundException", expected_params=LOOKUP)
        stub.add_response(
            "admin_create_user",
            {"User": {"Username": user["Username"]}},
            {
                **LOOKUP,
                "UserAttributes": [
                    {"Name": "email", "Value": EMAIL},
                    {"Name": "email_verified", "Value": "true"},
                ],
                "DesiredDeliveryMediums": ["EMAIL"],
                "ForceAliasCreation": False,
            },
        )
        stub.add_response(
            "admin_get_user", user, {"UserPoolId": POOL, "Username": user["Username"]}
        )
        adapter = CognitoProvisioner(client, POOL, send_invitation=True)
        assert adapter.ensure_user(EMAIL) == user["UserAttributes"][0]["Value"]
        stub.assert_no_pending_responses()


@pytest.mark.parametrize(
    "environ,expected",
    [
        ({}, {"staff_provisioning": "disabled", "staff_invite_email": "suppress"}),
        (
            {"MARATHON_STAFF_PROVISIONING": "COGNITO", "MARATHON_STAFF_INVITE_EMAIL": "cognito"},
            {"staff_provisioning": "disabled", "staff_invite_email": "suppress"},
        ),
        (
            {"MARATHON_STAFF_PROVISIONING": "cognito"},
            {
                "staff_provisioning": "cognito",
                "staff_provisioning_dev_stack": True,
                "staff_invite_email": "suppress",
            },
        ),
        (
            {"MARATHON_STAFF_PROVISIONING": "cognito", "MARATHON_STAFF_INVITE_EMAIL": "cognito"},
            {
                "staff_provisioning": "cognito",
                "staff_provisioning_dev_stack": True,
                "staff_invite_email": "cognito",
            },
        ),
    ],
)
def test_hosted_runtime_reads_staff_provisioning_switches(environ, expected):
    from marathon_api.hosted_runtime import staff_provisioning_parameters

    assert staff_provisioning_parameters(environ) == expected


def test_dev_stack_flag_is_never_read_from_the_environment_or_dotenv(monkeypatch, tmp_path):
    from marathon_api.settings import Settings

    for name, value in {
        "MARATHON_STAFF_PROVISIONING": "cognito",
        "MARATHON_STAFF_PROVISIONING_DEV_STACK": "true",
        "MARATHON_STAFF_INVITE_EMAIL": "cognito",
        "MARATHON_COGNITO_ISSUER": ISSUER,
    }.items():
        monkeypatch.setenv(name, value)
    values = dict(
        environment="development",
        app_dsn="postgresql://scoped_app@localhost/marathon_photo_test_unit",
        identity_dsn="postgresql://scoped_identity@localhost/marathon_photo_test_unit",
        locator_keys={"current": "x" * 48},
        locator_active_kid="current",
    )
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
    dotenv = tmp_path / ".env"
    dotenv.write_text("MARATHON_STAFF_PROVISIONING_DEV_STACK=true\n")
    monkeypatch.delenv("MARATHON_STAFF_PROVISIONING_DEV_STACK")
    with pytest.raises(ValidationError):
        Settings(_env_file=dotenv, **values)
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "marathon_staff_provisioning_dev_stack").write_text("true")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, _secrets_dir=secrets, **values)
    # Only code (the hosted runtime) can set it; the environment still supplies the rest.
    hosted = Settings(_env_file=None, staff_provisioning_dev_stack=True, **values)
    assert (hosted.staff_provisioning, hosted.staff_invite_email) == ("cognito", "cognito")
    monkeypatch.delenv("MARATHON_STAFF_PROVISIONING")
    monkeypatch.delenv("MARATHON_STAFF_INVITE_EMAIL")
    assert Settings(_env_file=None, **values).staff_provisioning_dev_stack is False


def test_development_needs_the_dev_stack_flag_even_with_a_valid_issuer():
    with pytest.raises(ValidationError):
        config(environment="development", staff_provisioning="cognito", cognito_issuer=ISSUER)


def test_hosted_app_wires_the_staff_switches_from_its_environment(monkeypatch):
    import marathon_api.hosted_runtime as hosted
    import marathon_api.main as main

    captured = []
    monkeypatch.setattr(hosted, "aws_client", lambda service: object())
    monkeypatch.setattr(hosted, "login_secret", lambda client, arn, component: {"c": component})
    monkeypatch.setattr(hosted, "secret_value", lambda client, arn: {"key": "k" * 48})
    monkeypatch.setattr(
        hosted,
        "database_url",
        lambda secret, host, ca: f"postgresql://scoped_{secret['c']}@db.invalid/marathon_photo_dev",
    )
    monkeypatch.setattr(main, "create_app", lambda settings: captured.append(settings) or "app")
    for name in ("MARATHON_DB_HOST", "MARATHON_DB_SSLROOTCERT", "MARATHON_LOCATOR_SECRET_ARN"):
        monkeypatch.setenv(name, "synthetic")
    for component in ("APP", "IDENTITY", "PUBLIC"):
        monkeypatch.setenv(f"MARATHON_{component}_SECRET_ARN", "synthetic")
    monkeypatch.setenv("MARATHON_COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("MARATHON_ORIGINALS_BUCKET", "synthetic-originals")
    monkeypatch.setenv("MARATHON_PREVIEWS_BUCKET", "synthetic-previews")
    monkeypatch.setenv("MARATHON_STAFF_PROVISIONING", "cognito")
    monkeypatch.setenv("MARATHON_STAFF_INVITE_EMAIL", "cognito")
    assert hosted.create_hosted_app() == "app"
    settings = captured[-1]
    assert settings.environment == "development"
    assert (settings.staff_provisioning, settings.staff_invite_email) == ("cognito", "cognito")
    monkeypatch.delenv("MARATHON_STAFF_PROVISIONING")
    hosted.create_hosted_app()
    assert (captured[-1].staff_provisioning, captured[-1].staff_invite_email) == (
        "disabled",
        "suppress",
    )
