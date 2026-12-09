"""Refresh only the existing private profile and exact approved operator role."""

import json
import logging
import os
import re
import subprocess
from datetime import UTC, datetime

from phase4_contract import ACCOUNT, OPERATOR, REGION, require
from phase4_diagnostics import DiagnosticSession, operation

BASE_MANDATORY_REFRESH = 120


def metadata(value):
    expires = value["Expiration"]
    if isinstance(expires, str):
        expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    require(
        expires.tzinfo is not None and (expires - datetime.now(UTC)).total_seconds() > 600,
        "fresh_private_credentials_required",
    )
    return {
        "access_key": value["AccessKeyId"],
        "secret_key": value["SecretAccessKey"],
        "token": value["SessionToken"],
        "expiry_time": expires.isoformat(),
    }


def refreshing(refresh, initial, mandatory=None):
    import boto3
    import botocore.session
    from botocore.credentials import RefreshableCredentials

    core = botocore.session.get_session()
    core._credentials = RefreshableCredentials.create_from_metadata(
        metadata=initial,
        refresh_using=refresh,
        method="phase4-private",
        mandatory_timeout=mandatory,
    )
    core.set_config_variable("region", REGION)
    return boto3.Session(botocore_session=core)


def is_operator(identity):
    return (
        re.fullmatch(
            rf"arn:aws:sts::{ACCOUNT}:assumed-role/MarathonPhotoDevDeploymentOperator/[A-Za-z0-9+=,.@_-]+",
            identity["Arn"],
        )
        is not None
    )


def session(profile, operator_only=False):
    import boto3
    from botocore.config import Config

    logging.disable(logging.CRITICAL)
    require(not any(n.startswith("AWS_ENDPOINT_URL") for n in os.environ), "endpoint_override")
    config = Config(
        ignore_configured_endpoint_urls=True,
        connect_timeout=5,
        read_timeout=30,
        retries={"total_max_attempts": 1},
    )

    def export():
        with operation("credentials.export"):
            result = subprocess.run(
                [
                    "aws",
                    "configure",
                    "export-credentials",
                    "--profile",
                    profile,
                    "--format",
                    "process",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            require(result.returncode == 0, "private_authentication_required")
            value = json.loads(result.stdout)
            checked = boto3.Session(
                aws_access_key_id=value["AccessKeyId"],
                aws_secret_access_key=value["SecretAccessKey"],
                aws_session_token=value["SessionToken"],
                region_name=REGION,
            )
            identity = checked.client("sts", config=config).get_caller_identity()
            require(identity["Account"] == ACCOUNT, "account_binding")
            if operator_only:
                require(is_operator(identity), "operator_identity_binding")
            return metadata(value), identity

    initial, identity = export()

    def renew():
        value, renewed = export()
        # One stage keeps one caller: a mid-stage login as anyone else is never adopted.
        require(renewed["Arn"] == identity["Arn"], "credential_identity_changed")
        return value

    # Every adopted credential still passes metadata()'s >600 s check. Between 600 s and this
    # mandatory floor a failed refresh keeps the current, still-valid credentials (botocore's
    # advisory refresh) instead of aborting a running stage; aws login renews well before it.
    floor = None if operator_only else BASE_MANDATORY_REFRESH
    return DiagnosticSession(refreshing(renew, initial, floor)), config, identity


def operator_session(profile, base=None):
    # Reuse the stage's checked base session instead of a second export mid-stage.
    result, config, identity = base or session(profile)
    if is_operator(identity):
        bound, config, _ = session(profile, operator_only=True)
        return bound, config

    def assume():
        with operation("credentials.assume"):
            return metadata(
                result.client("sts", config=config).assume_role(
                    RoleArn=OPERATOR, RoleSessionName="P6Phase4Approved", DurationSeconds=3600
                )["Credentials"]
            )

    return DiagnosticSession(refreshing(assume, assume())), config
