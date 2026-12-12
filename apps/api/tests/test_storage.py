"""Credential-free storage behavior, SDK contract, privacy and S9 image validation."""

import base64
import hashlib
import logging
import os
from io import BytesIO
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import boto3
import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.credentials import Credentials
from botocore.exceptions import ClientError, NoCredentialsError
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from marathon_api.http import install
from marathon_api.settings import Settings
from marathon_api.storage import (
    CONTENT_TYPES,
    MAX_BRANDING_BYTES,
    CompletedPart,
    InvalidStorageInput,
    LocalDiskStorage,
    MultipartUpload,
    Namespace,
    ObjectHead,
    S3Storage,
    StorageError,
    StorageNotFound,
    create_storage,
    generate_key,
    image_matches,
    reencode_branding,
)

# Synthetic P3-004 part checksum: canonical base64 SHA-256 of b"synthetic".
SHA = base64.b64encode(hashlib.sha256(b"synthetic").digest()).decode()
PART = {"content_length": 9, "checksum_sha256": SHA}


def image_bytes(format="PNG", *, metadata=False):
    output = BytesIO()
    options = {}
    if metadata:
        info = PngImagePlugin.PngInfo()
        info.add_text("private", "synthetic metadata")
        options["pnginfo"] = info
    Image.new("RGB", (8, 6), "blue").save(output, format=format, **options)
    return output.getvalue()


@pytest.fixture(autouse=True)
def no_aws_http_requests(monkeypatch):
    monkeypatch.setattr(
        "botocore.httpsession.URLLib3Session.send",
        Mock(side_effect=AssertionError("Offline storage tests must not contact AWS")),
    )


@pytest.fixture
def scope():
    return uuid4(), uuid4()


@pytest.fixture
def sdk():
    # UNSIGNED avoids every provider lookup, including metadata/SSO and local AWS files.
    client = boto3.client("s3", region_name="us-east-1", config=Config(signature_version=UNSIGNED))
    with Stubber(client) as stub:
        yield client, stub
        stub.assert_no_pending_responses()


@pytest.fixture
def storage(sdk, scope):
    return S3Storage("synthetic-originals", "synthetic-previews", *scope, client=sdk[0])


@pytest.mark.parametrize("namespace", list(Namespace))
def test_local_roundtrip_and_namespaces(tmp_path, scope, namespace):
    store = LocalDiskStorage(str(tmp_path), *scope)
    key = generate_key(*scope, namespace)
    other = generate_key(*scope, namespace)
    assert key != other
    assert key.startswith(f"{namespace}/{scope[0]}/{scope[1]}/")
    content = image_bytes(metadata=True) if namespace == Namespace.BRANDING else b"exact original"
    store.put(key, content)
    fetched = store.get(key)
    assert fetched == (
        reencode_branding("image/png", content) if namespace == Namespace.BRANDING else content
    )
    assert store.head(key).size == len(fetched)
    assert store.head(key).content_type == CONTENT_TYPES.get(
        key.rsplit(".", 1)[1], "application/octet-stream"
    )
    store.put(key, content)
    assert len(list(tmp_path.rglob("*.*"))) == 1


@pytest.mark.parametrize(
    "content_type,format",
    [
        ("image/png", "PNG"),
        ("image/jpeg", "JPEG"),
        ("image/webp", "WEBP"),
    ],
)
def test_branding_decoded_reencoded(content_type, format):
    data = image_bytes(format) + b"trailing synthetic payload"
    encoded = reencode_branding(content_type, data)
    assert b"trailing synthetic payload" not in encoded
    assert image_matches(content_type, encoded)
    with Image.open(BytesIO(encoded)) as image:
        assert image.format == format and image.size == (8, 6)
        assert not image.info.get("exif")


def test_branding_strips_metadata():
    encoded = reencode_branding("image/png", image_bytes(metadata=True))
    assert b"synthetic metadata" not in encoded
    with Image.open(BytesIO(encoded)) as image:
        assert "private" not in image.info


def test_branding_decoder_logs_private_metadata_redacted(caplog, monkeypatch):
    secret = uuid4().hex
    data = image_bytes(metadata=True)
    real_open = Image.open

    def open_with_diagnostic(*args, **kwargs):
        logging.getLogger("PIL.PngImagePlugin").debug("Private metadata: %s", secret)
        return real_open(*args, **kwargs)

    monkeypatch.setattr(Image, "open", open_with_diagnostic)
    with caplog.at_level(logging.DEBUG):
        reencode_branding("image/png", data)
    assert secret not in caplog.text


def test_png_bad_chunk_crc_rejected():
    data = bytearray(image_bytes(metadata=True))
    position = data.index(b"synthetic metadata")
    data[position] ^= 1
    assert not image_matches("image/png", bytes(data))


@pytest.mark.parametrize(
    "content_type,data",
    [
        ("image/png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64),
        ("image/jpeg", b"\xff\xd8\xff\xe0" + b"\0" * 64),
        ("image/webp", b"RIFF\x00\x00\x00\x00WEBP"),
        ("image/png", b""),
        ("image/svg+xml", b"<svg/>"),
        ("image/png", image_bytes("JPEG")),
        ("image/png", image_bytes()[:40]),
        ("image/webp", image_bytes("WEBP")[:30]),
        ("image/png", b"x" * (MAX_BRANDING_BYTES + 1)),
    ],
)
def test_branding_rejects_bad_images(content_type, data):
    assert not image_matches(content_type, data)
    with pytest.raises(InvalidStorageInput, match="^Invalid object storage input$"):
        reencode_branding(content_type, data)


def test_pixel_limit_and_animation(monkeypatch):
    monkeypatch.setattr("marathon_api.storage.MAX_BRANDING_PIXELS", 1)
    assert not image_matches("image/png", image_bytes())
    monkeypatch.setattr("marathon_api.storage.MAX_BRANDING_PIXELS", 16_000_000)
    output = BytesIO()
    Image.new("RGB", (2, 2), "red").save(
        output,
        format="WEBP",
        save_all=True,
        append_images=[Image.new("RGB", (2, 2), "blue")],
        duration=100,
        loop=0,
    )
    assert not image_matches("image/webp", output.getvalue())


def mpo_bytes() -> bytes:
    """A synthetic two-picture JPEG (MPO), as phones and cameras write."""
    output = BytesIO()
    Image.new("RGB", (8, 6), "red").save(
        output, format="MPO", save_all=True, append_images=[Image.new("RGB", (4, 3), "blue")]
    )
    return output.getvalue()


def test_multi_picture_jpeg_keeps_only_the_primary_picture():
    data = mpo_bytes()
    with Image.open(BytesIO(data)) as source:
        assert source.format == "MPO" and source.n_frames == 2
    encoded = reencode_branding("image/jpeg", data)
    with Image.open(BytesIO(encoded)) as image:
        assert image.format == "JPEG" and image.size == (8, 6)
        assert getattr(image, "n_frames", 1) == 1
        assert image.getpixel((4, 3))[0] > 200  # the red primary, not the blue second picture


def test_branding_applies_exif_rotation_then_drops_it():
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90 degrees clockwise to display
    output = BytesIO()
    Image.new("RGB", (8, 6), "red").save(output, format="JPEG", exif=exif.tobytes())
    encoded = reencode_branding("image/jpeg", output.getvalue())
    with Image.open(BytesIO(encoded)) as image:
        assert image.size == (6, 8)
        assert not image.info.get("exif")


@pytest.mark.parametrize(
    "orientation,size",
    [
        (1, (8, 6)),
        (2, (8, 6)),
        (3, (8, 6)),
        (4, (8, 6)),
        (5, (6, 8)),
        (6, (6, 8)),
        (7, (6, 8)),
        (8, (6, 8)),
        (0, (8, 6)),
        (9, (8, 6)),
        (65535, (8, 6)),
    ],
)
def test_branding_orientation_values(orientation, size):
    exif = Image.Exif()
    exif[0x0112] = orientation
    output = BytesIO()
    Image.new("RGB", (8, 6), "red").save(output, format="JPEG", exif=exif.tobytes())
    with Image.open(BytesIO(reencode_branding("image/jpeg", output.getvalue()))) as image:
        assert image.size == size


@pytest.mark.filterwarnings("ignore")
def test_branding_malformed_exif_never_crashes():
    """Corrupted EXIF either uploads (without rotation if unreadable) or is refused; never a 500."""
    import random

    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "synthetic camera"
    exif[0x011A] = 72.0
    output = BytesIO()
    Image.new("RGB", (8, 6), "red").save(output, format="JPEG", exif=exif.tobytes())
    base = output.getvalue()
    start = base.index(b"Exif\x00\x00")
    end = start + int.from_bytes(base[start - 2 : start], "big") - 2
    rng = random.Random(20261212)
    for _ in range(2000):
        data = bytearray(base)
        for _ in range(rng.randint(1, 4)):
            data[rng.randrange(start + 6, end)] = rng.randrange(256)
        try:
            reencode_branding("image/jpeg", bytes(data))
        except InvalidStorageInput:
            pass


def test_multi_picture_jpeg_only_as_jpeg(monkeypatch):
    data = mpo_bytes()
    for content_type in ("image/png", "image/webp"):
        assert not image_matches(content_type, data)
    monkeypatch.setattr("marathon_api.storage.MAX_BRANDING_PIXELS", 1)
    assert not image_matches("image/jpeg", data)


@pytest.mark.parametrize(
    "unsafe",
    [
        "../secret",
        "/absolute",
        "C:\\secret",
        "originals/../secret",
        "file.jpg",
        "originals/%2e%2e/secret",
        "branding//secret",
        "originals/\\secret",
        "\x00",
        "",
    ],
)
def test_unsafe_keys_denied_before_io(storage, tmp_path, unsafe):
    local = LocalDiskStorage(str(tmp_path))
    for store in (storage, local):
        for action in (
            lambda store=store: store.put(unsafe, b"x"),
            lambda store=store: store.get(unsafe),
            lambda store=store: store.head(unsafe),
        ):
            with pytest.raises(InvalidStorageInput):
                action()
    assert not list(tmp_path.iterdir())


def test_foreign_scope_and_wrong_namespace_denied(storage, tmp_path, scope):
    keys = [
        generate_key(uuid4(), scope[1], Namespace.ORIGINALS),
        generate_key(scope[0], uuid4(), Namespace.ORIGINALS),
        generate_key(*scope, Namespace.ORIGINALS).replace("originals/", "branding/"),
    ]
    for key in keys:
        for store in (storage, LocalDiskStorage(str(tmp_path), *scope)):
            with pytest.raises(InvalidStorageInput):
                store.put(key, b"x")
            with pytest.raises(InvalidStorageInput):
                store.get(key)
            with pytest.raises(InvalidStorageInput):
                store.head(key)
        upload = MultipartUpload(key, uuid4().hex)
        for action in (
            lambda upload=upload: storage.presign_part(upload, 1, **PART),
            lambda upload=upload: storage.complete_multipart(
                upload, [CompletedPart(1, "a" * 32, SHA)]
            ),
            lambda upload=upload: storage.abort_multipart(upload),
        ):
            with pytest.raises(InvalidStorageInput):
                action()


def test_key_factory_no_client_segments(scope):
    for kwargs in ({"branding_kind": "../logo"}, {"content_type": "../png"}):
        with pytest.raises(InvalidStorageInput):
            generate_key(*scope, Namespace.BRANDING, **kwargs)
    with pytest.raises(InvalidStorageInput):
        generate_key("../org", scope[1], Namespace.ORIGINALS)
    with pytest.raises(InvalidStorageInput):
        generate_key(*scope, "../originals")


@pytest.mark.parametrize(
    "namespace,bucket",
    [
        (Namespace.ORIGINALS, "synthetic-originals"),
        (Namespace.BRANDING, "synthetic-originals"),
        (Namespace.PREVIEWS, "synthetic-previews"),
        (Namespace.THUMBNAILS, "synthetic-previews"),
    ],
)
def test_s3_sdk_put_head_get(sdk, storage, scope, namespace, bucket):
    _, stub = sdk
    key = generate_key(*scope, namespace)
    data = image_bytes(metadata=True) if namespace == Namespace.BRANDING else b"byte exact"
    expected = reencode_branding("image/png", data) if namespace == Namespace.BRANDING else data
    kind = CONTENT_TYPES.get(key.rsplit(".", 1)[1], "application/octet-stream")
    location = {"Bucket": bucket, "Key": key}
    stub.add_response(
        "put_object",
        {},
        {**location, "Body": expected, "ContentType": kind, "ServerSideEncryption": "AES256"},
    )
    if namespace == Namespace.ORIGINALS:
        stub.add_response(
            "list_objects_v2",
            {"Contents": [{"Key": key, "Size": len(expected), "ETag": '"' + "a" * 32 + '"'}]},
            {"Bucket": bucket, "Prefix": key, "MaxKeys": 1},
        )
    else:
        stub.add_response(
            "head_object",
            {"ContentLength": len(expected), "ContentType": kind, "ETag": '"' + "a" * 32 + '"'},
            location,
        )
    raw = BytesIO(expected)
    stub.add_response("get_object", {"Body": StreamingBody(raw, len(expected))}, location)
    storage.put(key, data)
    assert storage.head(key).size == len(expected)
    assert storage.get(key) == expected
    assert raw.closed


def test_s3_multipart_lifecycle(sdk, storage):
    _, stub = sdk
    upload_id = uuid4().hex
    stub.add_response(
        "create_multipart_upload",
        {"UploadId": upload_id},
        {
            "Bucket": "synthetic-originals",
            "Key": ANY,
            "ContentType": "application/octet-stream",
            "ServerSideEncryption": "AES256",
            "ChecksumAlgorithm": "SHA256",
        },
    )
    upload = storage.initiate_multipart()
    assert upload.key.startswith(f"originals/{storage.organization_id}/{storage.event_id}/")
    assert upload.key not in repr(upload) and upload_id not in repr(upload)
    location = {"Bucket": "synthetic-originals", "Key": upload.key, "UploadId": upload_id}
    etag = '"' + "a" * 32 + '"'
    stub.add_response(
        "complete_multipart_upload",
        {},
        {
            **location,
            "MultipartUpload": {"Parts": [{"PartNumber": 1, "ETag": etag, "ChecksumSHA256": SHA}]},
        },
    )
    storage.complete_multipart(upload, [CompletedPart(1, etag, SHA)])
    stub.add_response("abort_multipart_upload", {}, location)
    stub.add_client_error("list_parts", "NoSuchUpload", expected_params={**location, "MaxParts": 1})
    storage.abort_multipart(upload)


@pytest.mark.parametrize(
    "number,expiry",
    [(0, 900), (10001, 900), (True, 900), (1, 0), (1, -1), (1, 901), (1, True), (1, 1.5)],
)
def test_presign_limits(storage, scope, number, expiry):
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    with pytest.raises(InvalidStorageInput):
        storage.presign_part(upload, number, expires_in=expiry, **PART)


@pytest.mark.parametrize("expiry", [1, 900])
def test_real_sdk_presigning_is_sigv4_single_part_and_operation(monkeypatch, scope, expiry, caplog):
    # Inject a synthetic runtime provider, not credentials in application configuration.
    monkeypatch.setattr(
        "botocore.session.Session.get_credentials",
        lambda self: Credentials(uuid4().hex, uuid4().hex, uuid4().hex),
    )
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "http://synthetic.invalid")
    with caplog.at_level(logging.DEBUG):
        store = S3Storage("synthetic-originals", "synthetic-previews", *scope)
        upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
        url = store.presign_part(upload, 3, expires_in=expiry, **PART)
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https" and parsed.path == "/" + upload.key
    assert parsed.hostname.endswith(".amazonaws.com")
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == [str(expiry)]
    assert query["partNumber"] == ["3"] and query["uploadId"] == [upload.upload_id]
    # P3-024: length and checksum are signed, so a PUT without them, or with others, fails.
    assert query["X-Amz-SignedHeaders"] == ["content-length;host;x-amz-checksum-sha256"]
    assert upload.key not in caplog.text and url not in caplog.text
    assert query["X-Amz-Security-Token"][0] not in caplog.text
    assert not any("AWS4-HMAC-SHA256" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize(
    "parts",
    [
        [],
        [CompletedPart(0, "a" * 32, SHA)],
        [CompletedPart(1, "unsafe", SHA)],
        [CompletedPart(1, "a" * 32, SHA)] * 2,
        [CompletedPart(2, "a" * 32, SHA), CompletedPart(1, "a" * 32, SHA)],
        [CompletedPart(10001, "a" * 32, SHA)],
        [CompletedPart(True, "a" * 32, SHA)],
    ],
)
def test_multipart_bad_completion_denied(storage, scope, parts):
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    with pytest.raises(InvalidStorageInput):
        storage.complete_multipart(upload, parts)


def test_multipart_branding_bypass_denied(storage, scope):
    upload = MultipartUpload(generate_key(*scope, Namespace.BRANDING), uuid4().hex)
    with pytest.raises(InvalidStorageInput):
        storage.presign_part(upload, 1, **PART)


@pytest.mark.parametrize(
    "code,error",
    [("404", StorageNotFound), ("NoSuchKey", StorageNotFound), ("AccessDenied", StorageError)],
)
def test_s3_failures_are_sanitized(sdk, storage, scope, code, error, caplog):
    key = generate_key(*scope, Namespace.ORIGINALS)
    sdk[1].add_client_error(
        "list_objects_v2",
        code,
        key,
        expected_params={"Bucket": "synthetic-originals", "Prefix": key, "MaxKeys": 1},
    )
    with pytest.raises(error) as caught:
        storage.head(key)
    assert key not in str(caught.value) + repr(caught.value) + caplog.text


def test_sdk_failures_and_logs_do_not_reach_http(scope, caplog):
    key = generate_key(*scope, Namespace.ORIGINALS)
    sensitive = "https://synthetic.invalid/" + uuid4().hex
    client = Mock()

    def fail(**kwargs):
        try:
            raise RuntimeError(sensitive)
        except RuntimeError:
            logging.getLogger("botocore.endpoint").debug("%s %s", key, sensitive, exc_info=True)
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": sensitive}}, "PutObject")

    client.put_object.side_effect = fail
    store = S3Storage("synthetic-originals", "synthetic-previews", *scope, client=client)
    app = FastAPI()
    install(app)

    @app.put("/upload")
    def upload():
        store.put(key, b"synthetic")

    with caplog.at_level(logging.DEBUG), TestClient(app) as web:
        response = web.put("/upload")
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert key not in response.text + caplog.text and sensitive not in response.text + caplog.text


def test_missing_credentials_and_body_errors_sanitized(scope):
    client = Mock()
    client.put_object.side_effect = NoCredentialsError()
    store = S3Storage("synthetic-originals", "synthetic-previews", *scope, client=client)
    key = generate_key(*scope, Namespace.ORIGINALS)
    with pytest.raises(StorageError, match="^Object storage operation failed$"):
        store.put(key, b"x")
    body = Mock()
    body.read.side_effect = OSError(key)
    client.get_object.return_value = {"Body": body}
    with pytest.raises(StorageError, match="^Object storage operation failed$"):
        store.get(key)
    body.close.assert_called_once()


def test_local_missing_and_io_failures(tmp_path, scope, monkeypatch):
    store = LocalDiskStorage(str(tmp_path), *scope)
    key = generate_key(*scope, Namespace.ORIGINALS)
    for action in (lambda: store.get(key), lambda: store.head(key)):
        with pytest.raises(StorageNotFound) as caught:
            action()
        assert key not in str(caught.value)
    monkeypatch.setattr("pathlib.Path.mkdir", Mock(side_effect=OSError(key)))
    with pytest.raises(StorageError, match="^Object storage operation failed$"):
        store.put(key, b"x")


def test_local_multipart_explicitly_unavailable(tmp_path):
    store = LocalDiskStorage(str(tmp_path))
    with pytest.raises(StorageError):
        store.initiate_multipart()


def settings_for_storage(**kwargs):
    return Settings(
        _env_file=None,
        app_dsn="postgresql://synthetic_app@localhost/test",
        identity_dsn="postgresql://synthetic_identity@localhost/test",
        locator_keys={"local": "s" * 32},
        **kwargs,
    )


def test_storage_factory_local_needs_no_aws(tmp_path, scope, monkeypatch):
    monkeypatch.setattr("boto3.client", Mock(side_effect=AssertionError("Unexpected AWS access")))
    assert create_storage(settings_for_storage(), *scope) is None
    assert isinstance(
        create_storage(settings_for_storage(branding_storage_dir=str(tmp_path)), *scope),
        LocalDiskStorage,
    )


@pytest.mark.parametrize(
    "updates",
    [
        {},
        {"originals_bucket": "same", "previews_bucket": "same"},
        {"originals_bucket": "unsafe/path", "previews_bucket": "synthetic-previews"},
        {
            "originals_bucket": "synthetic-originals",
            "previews_bucket": "synthetic-previews",
            "branding_storage_dir": "local",
        },
    ],
)
def test_s3_configuration_fails_closed(updates):
    with pytest.raises(ValueError):
        settings_for_storage(object_storage_backend="s3", **updates)


def test_factory_s3_provider_chain(scope, monkeypatch):
    client = Mock()
    factory = Mock(return_value=client)
    monkeypatch.setattr("boto3.client", factory)
    settings = settings_for_storage(
        object_storage_backend="s3",
        originals_bucket="synthetic-originals",
        previews_bucket="synthetic-previews",
    )
    assert isinstance(create_storage(settings, *scope, purpose="preview"), S3Storage)
    args, kwargs = factory.call_args
    assert args == ("s3",)
    assert set(kwargs) == {"region_name", "use_ssl", "config"}
    assert kwargs["use_ssl"] is True and kwargs["config"].signature_version == "s3v4"
    assert kwargs["config"].ignore_configured_endpoint_urls is True
    assert "synthetic-originals" not in repr(settings)


def test_head_repr_does_not_include_etag():
    value = uuid4().hex
    assert value not in repr(ObjectHead(1, "image/png", value))


@pytest.mark.parametrize(
    "operation",
    [
        "put_object",
        "list_objects_v2",
        "get_object",
        "create_multipart_upload",
        "generate_presigned_url",
        "complete_multipart_upload",
        "abort_multipart_upload",
    ],
)
def test_all_sdk_failure_surfaces_sanitized(scope, operation, caplog):
    key = generate_key(*scope, Namespace.ORIGINALS)
    secret = uuid4().hex
    client = Mock()
    getattr(client, operation).side_effect = RuntimeError(key + secret)
    store = S3Storage("synthetic-originals", "synthetic-previews", *scope, client=client)
    upload = MultipartUpload(key, uuid4().hex)
    actions = {
        "put_object": lambda: store.put(key, b"x"),
        "list_objects_v2": lambda: store.head(key),
        "get_object": lambda: store.get(key),
        "create_multipart_upload": store.initiate_multipart,
        "generate_presigned_url": lambda: store.presign_part(upload, 1, **PART),
        "complete_multipart_upload": lambda: store.complete_multipart(
            upload, [CompletedPart(1, "a" * 32, SHA)]
        ),
        "abort_multipart_upload": lambda: store.abort_multipart(upload),
    }
    with pytest.raises(StorageError) as caught:
        actions[operation]()
    assert key not in str(caught.value) + caplog.text
    assert secret not in repr(caught.value) + caplog.text


def test_branding_put_rejects_before_s3_request(storage, scope):
    with pytest.raises(InvalidStorageInput):
        storage.put(generate_key(*scope, Namespace.BRANDING), b"not an image")


@pytest.mark.parametrize("upload_id", ["", "\n", "x" * 2049, "unicode-\u2603"])
def test_invalid_upload_handle(storage, scope, upload_id):
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), upload_id)
    with pytest.raises(InvalidStorageInput):
        storage.presign_part(upload, 1, **PART)


def test_local_symlink_escape(tmp_path, scope):
    root = tmp_path / "storage"
    external = tmp_path / "external"
    root.mkdir()
    external.mkdir()
    try:
        (root / "originals").symlink_to(external, target_is_directory=True)
    except OSError:
        if os.name == "nt":
            pytest.skip("Symlink creation is unavailable for this Windows user")
        raise
    store = LocalDiskStorage(str(root), *scope)
    key = generate_key(*scope, Namespace.ORIGINALS)
    with pytest.raises(InvalidStorageInput):
        store.put(key, b"x")
    assert not list(external.iterdir())


@pytest.mark.parametrize("code", ["NoSuchUpload", "404", "NoSuchKey"])
def test_abort_missing_multipart_is_idempotent(sdk, storage, scope, code):
    from marathon_api.storage import MultipartUpload

    _, stub = sdk
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    stub.add_client_error(
        "abort_multipart_upload",
        code,
        expected_params={
            "Bucket": "synthetic-originals",
            "Key": upload.key,
            "UploadId": upload.upload_id,
        },
    )
    storage.abort_multipart(upload)


@pytest.mark.parametrize("result", [{"Parts": []}, {"Parts": [], "IsTruncated": False}])
def test_abort_confirms_empty_parts_before_acknowledging(sdk, storage, scope, result):
    from marathon_api.storage import MultipartUpload

    _, stub = sdk
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    location = {"Bucket": "synthetic-originals", "Key": upload.key, "UploadId": upload.upload_id}
    stub.add_response("abort_multipart_upload", {}, location)
    stub.add_response("list_parts", result, {**location, "MaxParts": 1})
    storage.abort_multipart(upload)


@pytest.mark.parametrize("result", [{"Parts": [{"PartNumber": 1}]}, {"IsTruncated": True}])
def test_inflight_parts_after_abort_require_retry(sdk, storage, scope, result):
    from marathon_api.storage import MultipartUpload

    _, stub = sdk
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    location = {"Bucket": "synthetic-originals", "Key": upload.key, "UploadId": upload.upload_id}
    stub.add_response("abort_multipart_upload", {}, location)
    stub.add_response("list_parts", result, {**location, "MaxParts": 1})
    with pytest.raises(StorageError):
        storage.abort_multipart(upload)


def test_abort_confirmation_failure_requires_retry(sdk, storage, scope):
    from marathon_api.storage import MultipartUpload

    _, stub = sdk
    upload = MultipartUpload(generate_key(*scope, Namespace.ORIGINALS), uuid4().hex)
    location = {"Bucket": "synthetic-originals", "Key": upload.key, "UploadId": upload.upload_id}
    stub.add_response("abort_multipart_upload", {}, location)
    stub.add_client_error("list_parts", "SlowDown", expected_params={**location, "MaxParts": 1})
    with pytest.raises(StorageError):
        storage.abort_multipart(upload)
