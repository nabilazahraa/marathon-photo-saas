"""Offline AWS transport tests; production database results are never mocked."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import boto3
import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.stub import Stubber

from marathon_api.aws_clients import (
    download_session_policy,
    storage_client,
    upload_session_policy,
)
from marathon_api.settings import Settings
from marathon_api.storage import InvalidStorageInput, S3Storage, StorageError, StorageNotFound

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


# P5-003 entitled downloads through the download role (P5-007).
DOWNLOAD_ROLE = "arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-Download"


def offline_signing_client():
    return boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="AKIASYNTHETICEXAMPLE",
        aws_secret_access_key="synthetic-secret",
        config=Config(signature_version="s3v4"),
    )


def test_download_session_policy_reads_only_this_events_originals():
    policy = json.loads(download_session_policy("synthetic-originals", ORG, EVENT))
    (statement,) = policy["Statement"]
    assert statement == {
        "Effect": "Allow",
        "Action": "s3:GetObject",
        "Resource": f"arn:aws:s3:::synthetic-originals/originals/{ORG}/{EVENT}/*",
    }


def test_presign_get_signs_one_original_of_this_event_for_a_few_minutes():
    store = S3Storage(
        "synthetic-originals", "synthetic-previews", ORG, EVENT, client=offline_signing_client()
    )
    file = {"content_type": "image/jpeg", "download_name": "marathon-photo-0123456789ab"}
    url = store.presign_get(KEY, expires_in=120, **file)
    assert url.startswith("https://synthetic-originals.s3.amazonaws.com/" + KEY + "?")
    query = parse_qs(urlsplit(url).query)
    assert query["X-Amz-Expires"] == ["120"]
    # P5-010: browsers save a typed, named photo instead of "<random>.bin".
    assert query["response-content-type"] == ["image/jpeg"]
    assert query["response-content-disposition"] == [
        'attachment; filename="marathon-photo-0123456789ab.jpg"'
    ]
    png = store.presign_get(KEY, expires_in=120, content_type="image/png", download_name="p")
    assert parse_qs(urlsplit(png).query)["response-content-disposition"] == [
        'attachment; filename="p.png"'
    ]
    other_event = f"originals/{ORG}/{ORG}/" + "a" * 32 + ".bin"
    preview = f"previews/{ORG}/{EVENT}/" + "a" * 32 + ".jpg"
    for key in (other_event, preview, KEY + "/../x"):
        with pytest.raises(InvalidStorageInput):
            store.presign_get(key, expires_in=120, **file)
    for expires in (0, 301, 120.0, True):
        with pytest.raises(InvalidStorageInput):
            store.presign_get(KEY, expires_in=expires, **file)
    for content_type in ("image/heic", "application/octet-stream", "", None, ["image/jpeg"]):
        with pytest.raises(InvalidStorageInput):
            store.presign_get(KEY, expires_in=120, content_type=content_type, download_name="p")
    for name in ('a"; x=', "a.jpg", "../a", "A", "-a", "a-", "", "a" * 65, "photo\nx", None):
        with pytest.raises(InvalidStorageInput):
            store.presign_get(KEY, expires_in=120, content_type="image/jpeg", download_name=name)


def test_download_client_assumes_the_download_role_narrowed_to_the_event(monkeypatch):
    from marathon_api import aws_clients

    aws_clients._assumed_download_client.cache_clear()
    sts, download = Mock(), Mock()
    sts.assume_role.return_value = {
        "Credentials": {
            "AccessKeyId": "synthetic",
            "SecretAccessKey": "synthetic",
            "SessionToken": "synthetic",
            "Expiration": datetime.now(UTC) + timedelta(hours=1),
        }
    }
    monkeypatch.setattr(boto3, "client", Mock(return_value=sts))
    session_factory = Mock()
    session_factory.return_value.client.return_value = download
    monkeypatch.setattr(boto3, "Session", session_factory)
    config = settings(download_role_arn=DOWNLOAD_ROLE)
    try:
        assert storage_client(config, ORG, EVENT, purpose="download") is download
        assert storage_client(config, ORG, EVENT, purpose="download") is download
        assert sts.assume_role.call_count == 1
        call = sts.assume_role.call_args.kwargs
        assert call["RoleArn"] == DOWNLOAD_ROLE
        assert call["RoleSessionName"] == "marathon-download"
        assert call["Policy"] == download_session_policy("synthetic-originals", ORG, EVENT)
    finally:
        aws_clients._assumed_download_client.cache_clear()


def test_download_without_the_role_fails_closed(monkeypatch):
    monkeypatch.setattr(boto3, "client", Mock(side_effect=AssertionError("no AWS")))
    with pytest.raises(StorageError):
        storage_client(settings(), ORG, EVENT, purpose="download")


@pytest.mark.parametrize(
    "arn",
    [
        "arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-Upload",
        "arn:aws:iam::000000000000:role/MarathonPhotoDev-Download",
        "arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-DownloadX",
    ],
)
def test_only_the_fixed_download_role_is_accepted(arn):
    with pytest.raises(ValueError):
        settings(download_role_arn=arn)
