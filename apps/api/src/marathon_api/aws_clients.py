"""Separate upload sessions and derivative signing. No AWS calls at import time."""

import json
from functools import lru_cache
from typing import Any
from uuid import UUID

from marathon_api.settings import Settings
from marathon_api.storage import StorageError, _redact_storage_logs


def upload_session_policy(bucket: str, organization: UUID, event: UUID) -> str:
    prefix = f"originals/{organization}/{event}/"
    return json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "s3:PutObject",
                        "s3:AbortMultipartUpload",
                        "s3:ListMultipartUploadParts",
                    ],
                    "Resource": f"arn:aws:s3:::{bucket}/{prefix}*",
                },
                {
                    "Effect": "Allow",
                    "Action": "s3:ListBucket",
                    "Resource": f"arn:aws:s3:::{bucket}",
                    "Condition": {
                        "StringLike": {"s3:prefix": prefix + "*"},
                        "NumericLessThanEquals": {"s3:max-keys": "1"},
                    },
                },
            ],
        },
        separators=(",", ":"),
    )


def _upload_client(settings: Settings, organization: UUID, event: UUID) -> Any:
    if not settings.upload_role_arn:
        raise StorageError()
    return _assumed_upload_client(
        settings.upload_role_arn,
        settings.originals_bucket,
        settings.aws_region,
        organization,
        event,
    )


@lru_cache(maxsize=128)
def _assumed_upload_client(
    role: str, bucket: str, region: str, organization: UUID, event: UUID
) -> Any:
    import boto3  # type: ignore[import-untyped]
    import botocore.session  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]
    from botocore.credentials import RefreshableCredentials  # type: ignore[import-untyped]

    config = Config(
        signature_version="s3v4",
        connect_timeout=3,
        read_timeout=10,
        retries={"max_attempts": 2},
        ignore_configured_endpoint_urls=True,
    )
    sts = boto3.client(
        "sts", region_name=region, config=config.merge(Config(signature_version="v4"))
    )
    policy = upload_session_policy(bucket, organization, event)

    def refresh() -> dict[str, str]:
        try:
            credentials = sts.assume_role(
                RoleArn=role,
                RoleSessionName="marathon-upload",
                DurationSeconds=3600,
                Policy=policy,
            )["Credentials"]
            return {
                "access_key": credentials["AccessKeyId"],
                "secret_key": credentials["SecretAccessKey"],
                "token": credentials["SessionToken"],
                "expiry_time": credentials["Expiration"].isoformat(),
            }
        except Exception:
            raise StorageError() from None

    session = botocore.session.get_session()
    session._credentials = RefreshableCredentials.create_from_metadata(
        metadata=refresh(), refresh_using=refresh, method="sts-assume-role"
    )
    session.set_config_variable("region", region)
    return boto3.Session(botocore_session=session).client("s3", config=config)


def storage_client(settings: Settings, organization: UUID, event: UUID, *, purpose: str) -> Any:
    _redact_storage_logs()
    try:
        if not isinstance(organization, UUID) or not isinstance(event, UUID):
            raise StorageError()
        if purpose == "upload":
            return _upload_client(settings, organization, event)
        if purpose not in {"preview", "branding"}:
            raise StorageError()
        import boto3
        from botocore.config import Config

        # Ambient ECS task credentials: derivative GET and branding/* GET and PUT only, no
        # original GET (P4-007). S3Storage still confines every key to this org and event.
        return boto3.client(
            "s3",
            region_name=settings.aws_region,
            use_ssl=True,
            config=Config(
                signature_version="s3v4",
                connect_timeout=3,
                read_timeout=10,
                retries={"max_attempts": 2},
                ignore_configured_endpoint_urls=True,
            ),
        )
    except Exception:
        raise StorageError() from None
