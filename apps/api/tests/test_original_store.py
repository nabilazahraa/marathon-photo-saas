"""Credential-free SDK tests; no live AWS requests or real original fixtures."""

from io import BytesIO
from uuid import uuid4

import boto3
import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.response import StreamingBody
from botocore.stub import Stubber

from marathon_api.storage import InvalidStorageInput, Namespace, StorageError, generate_key
from marathon_api.worker import originals
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.validation import InvalidOriginal


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(
        "botocore.httpsession.URLLib3Session.send",
        lambda *args, **kwargs: pytest.fail("Live AWS is forbidden"),
    )
    client = boto3.client("s3", region_name="us-east-1", config=Config(signature_version=UNSIGNED))
    org, event = uuid4(), uuid4()
    key = generate_key(org, event, Namespace.ORIGINALS)
    with Stubber(client) as stub:
        yield S3OriginalStore(client, "synthetic-originals", org, event), stub, key
        stub.assert_no_pending_responses()


def test_bounded_read_and_response_close(store):
    adapter, stub, key = store
    stream = BytesIO(b"synthetic-image")
    body = StreamingBody(stream, 15)
    stub.add_response(
        "get_object",
        {"Body": body, "ContentLength": 15, "ETag": '"synthetic-etag"'},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    assert adapter.read(key) == (b"synthetic-image", '"synthetic-etag"')
    assert stream.closed


def test_oversize_rejected_before_read_and_stream_closed(store, monkeypatch):
    adapter, stub, key = store
    monkeypatch.setattr(originals, "MAX_ORIGINAL_BYTES", 5)
    stream = BytesIO(b"synthetic-image")
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(stream, 15), "ContentLength": 15},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        adapter.read(key)
    assert stream.closed


def test_stream_errors_are_sanitized_and_body_closed(store):
    adapter, stub, key = store
    stream = BytesIO(b"short")
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(stream, 15), "ContentLength": 15},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    with pytest.raises(StorageError) as caught:
        adapter.read(key)
    assert caught.value.__context__ is None and stream.closed


def test_short_advertised_size_cannot_cause_unbounded_read(store, monkeypatch):
    adapter, stub, key = store
    monkeypatch.setattr(originals, "MAX_ORIGINAL_BYTES", 5)
    stream = BytesIO(b"synthetic-image")
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(stream, 15), "ContentLength": 1},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    with pytest.raises(InvalidOriginal, match="image_too_large"):
        adapter.read(key)
    assert stream.closed


def test_conditional_delete_replay_and_precondition_failure(store, caplog):
    adapter, stub, key = store
    params = {"Bucket": "synthetic-originals", "Key": key, "IfMatch": '"synthetic-etag"'}
    stub.add_response("delete_object", {}, params)
    adapter.delete(key, etag='"synthetic-etag"')
    stub.add_client_error("delete_object", "NoSuchKey", expected_params=params)
    adapter.delete(key, etag='"synthetic-etag"')
    stub.add_client_error(
        "delete_object", "PreconditionFailed", "synthetic-private", expected_params=params
    )
    with pytest.raises(StorageError) as caught:
        adapter.delete(key, etag='"synthetic-etag"')
    assert caught.value.__context__ is None
    assert key not in caplog.text and "synthetic-private" not in caplog.text


def test_namespace_and_tenant_rejected_without_sdk_call(store):
    adapter, _, _ = store
    for key in (
        generate_key(uuid4(), adapter.event_id, Namespace.ORIGINALS),
        generate_key(adapter.organization_id, uuid4(), Namespace.ORIGINALS),
        generate_key(adapter.organization_id, adapter.event_id, Namespace.PREVIEWS),
        "../private",
    ):
        with pytest.raises((InvalidStorageInput, StorageError)):
            adapter.read(key)


@pytest.mark.parametrize("etag", ["", "*", '"*"', "unquoted", '"bad\ntag"'])
def test_delete_requires_concrete_observed_etag_without_sdk_call(store, etag):
    adapter, _, key = store
    with pytest.raises(StorageError):
        adapter.delete(key, etag=etag)


def test_empty_original_is_a_permanent_image_rejection(store):
    adapter, stub, key = store
    stream = BytesIO()
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(stream, 0), "ContentLength": 0},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    with pytest.raises(InvalidOriginal, match="invalid_image"):
        adapter.read(key)
    assert stream.closed


def test_provider_failures_never_leak_keys_or_diagnostics(store, caplog):
    adapter, stub, key = store
    stub.add_client_error(
        "get_object",
        "AccessDenied",
        "synthetic-private",
        expected_params={"Bucket": "synthetic-originals", "Key": key},
    )
    with pytest.raises(StorageError) as caught:
        adapter.read(key)
    assert caught.value.__context__ is None
    assert key not in str(caught.value) + caplog.text
    assert "synthetic-private" not in str(caught.value) + caplog.text


@pytest.mark.parametrize("tag", ['"synthetic-tag"', None, '"*"', "invalid"])
def test_rejected_cleanup_metadata_requires_a_conditional_tag(store, tag):
    adapter, stub, key = store
    stub.add_response(
        "head_object",
        {"ContentLength": 100, **({"ETag": tag} if tag else {})},
        {"Bucket": "synthetic-originals", "Key": key},
    )
    if tag == '"synthetic-tag"':
        assert adapter.head_etag(key) == tag
    else:
        with pytest.raises(StorageError):
            adapter.head_etag(key)


@pytest.mark.parametrize("code", ["NoSuchKey", "404", "SlowDown"])
def test_rejected_cleanup_metadata_maps_provider_errors(store, code):
    adapter, stub, key = store
    stub.add_client_error(
        "head_object", code, expected_params={"Bucket": "synthetic-originals", "Key": key}
    )
    with pytest.raises(originals.OriginalMissing if code != "SlowDown" else StorageError):
        adapter.head_etag(key)
