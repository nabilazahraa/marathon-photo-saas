"""Offline AWS transport tests; production database results are never mocked."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import UUID

import boto3
import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.stub import Stubber

from marathon_api.aws_clients import storage_client, upload_session_policy
from marathon_api.settings import Settings
from marathon_api.storage import S3Storage, StorageError, StorageNotFound

ORG = UUID("10000000-0000-4000-8000-000000000001")
EVENT = UUID("20000000-0000-4000-8000-000000000001")
KEY = f"originals/{ORG}/{EVENT}/" + "a" * 32 + ".bin"


def settings(**updates):
    return Settings(
        _env_file=None,
        app_dsn="postgresql://synthetic_app@localhost/test",
        identity_dsn="postgresql://synthetic_identity@localhost/test",
        locator_keys={"local": "x" * 32},
        originals_bucket="synthetic-originals",
        previews_bucket="synthetic-previews",
        object_storage_backend="s3",
        **updates,
    )


@pytest.mark.parametrize("contents", [[], [{"Key": KEY + "other", "Size": 3, "ETag": "x"}]])
def test_original_metadata_does_not_read_bytes_or_accept_prefix_neighbours(contents):
    client = boto3.client("s3", region_name="us-east-1", config=Config(signature_version=UNSIGNED))
    with Stubber(client) as stub:
        stub.add_response(
            "list_objects_v2",
            {"Contents": contents},
            {"Bucket": "synthetic-originals", "Prefix": KEY, "MaxKeys": 1},
        )
        store = S3Storage("synthetic-originals", "synthetic-previews", ORG, EVENT, client=client)
        with pytest.raises(StorageNotFound if not contents else StorageError):
            store.head(KEY)
        stub.assert_no_pending_responses()


def test_session_policy_is_event_scoped_without_original_reads():
    policy = json.loads(upload_session_policy("synthetic-originals", ORG, EVENT))
    writes, metadata = policy["Statement"]
    assert writes["Resource"].endswith(f"/originals/{ORG}/{EVENT}/*")
    assert "s3:GetObject" not in writes["Action"]
    assert metadata["Action"] == "s3:ListBucket"
    assert metadata["Condition"]["StringLike"]["s3:prefix"] == f"originals/{ORG}/{EVENT}/*"
    assert metadata["Condition"]["NumericLessThanEquals"]["s3:max-keys"] == "1"


def test_upload_credentials_refresh_and_preview_uses_separate_client(monkeypatch):
    from marathon_api import aws_clients

    aws_clients._assumed_upload_client.cache_clear()

    sts, preview, upload = Mock(), Mock(), Mock()
    expiration = datetime.now(UTC) + timedelta(hours=1)
    sts.assume_role.return_value = {
        "Credentials": {
            "AccessKeyId": "synthetic",
            "SecretAccessKey": "synthetic",
            "SessionToken": "synthetic",
            "Expiration": expiration,
        }
    }
    factory = Mock(side_effect=lambda service, **kw: sts if service == "sts" else preview)
    monkeypatch.setattr(boto3, "client", factory)
    session_factory = Mock()
    session_factory.return_value.client.return_value = upload
    monkeypatch.setattr(boto3, "Session", session_factory)
    config = settings(
        upload_role_arn="arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-Upload"
    )
    assert storage_client(config, ORG, EVENT, purpose="upload") is upload
    assert storage_client(config, ORG, EVENT, purpose="upload") is upload
    assert sts.assume_role.call_count == 1
    assert factory.call_args.kwargs["config"].signature_version == "v4"
    assert (
        session_factory.return_value.client.call_args.kwargs["config"].signature_version == "s3v4"
    )
    credentials = session_factory.call_args.kwargs["botocore_session"].get_credentials()
    credentials._expiry_time = datetime.now(UTC) - timedelta(seconds=1)
    credentials.get_frozen_credentials()
    assert sts.assume_role.call_count == 2
    assert storage_client(config, ORG, EVENT, purpose="preview") is preview
    assert factory.call_args.kwargs["config"].signature_version == "s3v4"
    assert session_factory.call_count == 1
    assert "s3:GetObject" not in sts.assume_role.call_args.kwargs["Policy"]
    assert aws_clients is not None


def test_upload_without_role_fails_closed(monkeypatch):
    monkeypatch.setattr(boto3, "client", Mock(side_effect=AssertionError("no AWS")))
    with pytest.raises(StorageError):
        storage_client(settings(), ORG, EVENT, purpose="upload")
