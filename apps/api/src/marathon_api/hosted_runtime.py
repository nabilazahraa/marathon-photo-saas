"""Private RDS credentials resolved in memory by ECS task roles, never image layers."""

import json
import os
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import URL

from marathon_api.storage import _redact_storage_logs


def secret_value(client: Any, arn: str) -> dict[str, str]:
    value = json.loads(client.get_secret_value(SecretId=arn)["SecretString"])
    if not isinstance(value, dict):
        raise ValueError("secret_unavailable")
    return value


def login_secret(client: Any, arn: str, component: str) -> dict[str, str]:
    value = secret_value(client, arn)
    if (
        value.get("username") != f"marathon_{component}"
        or value.get("dbname") != "marathon_photo_dev"
        or not isinstance(value.get("password"), str)
        or len(value["password"]) < 32
    ):
        raise ValueError("login_secret_unavailable")
    return value


def bootstrap_secret(client: Any, arn: str) -> dict[str, str]:
    value = secret_value(client, arn)
    if (
        value.get("username") != "marathon_bootstrap"
        or not isinstance(value.get("password"), str)
        or len(value["password"]) < 16
        or value.get("dbname", "marathon_photo_dev") != "marathon_photo_dev"
    ):
        raise ValueError("bootstrap_secret_unavailable")
    # RDS-generated bootstrap secrets need not carry dbname. Never select a
    # database from secret metadata; the verified instance target fixes it.
    return {**value, "dbname": "marathon_photo_dev"}


def database_url(secret: dict[str, str], host: str, ca: str) -> str:
    if not re.fullmatch(r"[a-z0-9.-]+\.us-east-1\.rds\.amazonaws\.com", host):
        raise ValueError("private_database_configuration_unavailable")
    if not ca:
        raise ValueError("database_certificate_unavailable")
    return URL.create(
        "postgresql+psycopg",
        username=secret["username"],
        password=secret["password"],
        host=host,
        port=5432,
        database=secret["dbname"],
        query={"sslmode": "verify-full", "sslrootcert": ca},
    ).render_as_string(hide_password=False)


def aws_client(service: str) -> Any:
    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    _redact_storage_logs()
    return boto3.client(
        service,
        region_name="us-east-1",
        config=Config(
            connect_timeout=3,
            read_timeout=10,
            retries={"max_attempts": 2},
            ignore_configured_endpoint_urls=True,
        ),
    )


def staff_provisioning_parameters(environ: Mapping[str, str]) -> dict[str, Any]:
    """Staff invitations on the hosted development stack (owner decision, 12 December 2026).

    Off unless the stack sets MARATHON_STAFF_PROVISIONING=cognito; any other value keeps it
    off. Cognito's invitation email is sent only with MARATHON_STAFF_INVITE_EMAIL=cognito.
    """
    if environ.get("MARATHON_STAFF_PROVISIONING") != "cognito":
        return {"staff_provisioning": "disabled", "staff_invite_email": "suppress"}
    invite_email = (
        "cognito" if environ.get("MARATHON_STAFF_INVITE_EMAIL") == "cognito" else "suppress"
    )
    return {
        "staff_provisioning": "cognito",
        "staff_provisioning_dev_stack": True,
        "staff_invite_email": invite_email,
    }


def create_hosted_app() -> Any:
    from marathon_api.main import create_app
    from marathon_api.settings import Settings

    try:
        client = aws_client("secretsmanager")
        host, ca = os.environ["MARATHON_DB_HOST"], os.environ["MARATHON_DB_SSLROOTCERT"]
        dsns = {
            component + "_dsn": database_url(
                login_secret(
                    client, os.environ[f"MARATHON_{component.upper()}_SECRET_ARN"], component
                ),
                host,
                ca,
            )
            for component in ("app", "identity", "public")
        }
        key = secret_value(client, os.environ["MARATHON_LOCATOR_SECRET_ARN"])["key"]
        parameters: dict[str, Any] = {
            "_env_file": None,
            **dsns,
            "locator_keys": {"hosted": key},
            "locator_active_kid": "hosted",
            "environment": "development",
            "object_storage_backend": "s3",
            "branding_storage_dir": "",
            **staff_provisioning_parameters(os.environ),
        }
        return create_app(Settings(**parameters))
    except Exception:
        raise RuntimeError("hosted_runtime_unavailable") from None
