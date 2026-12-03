"""Private RDS credentials resolved in memory by ECS task roles, never image layers."""

import json
import os
import re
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
            "staff_provisioning": "disabled",
        }
        return create_app(Settings(**parameters))
    except Exception:
        raise RuntimeError("hosted_runtime_unavailable") from None
