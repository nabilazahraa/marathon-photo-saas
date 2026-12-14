"""Private storage primitives; callers authorize live organization/event scope first.

Keys and upload handles are server state, never request path parameters. Originals remain
byte-exact; branding is decoded and re-encoded on every PUT. S9 local storage stays compatible.
"""

from __future__ import annotations

import logging
import re
import tempfile
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID, uuid4

from PIL import Image, UnidentifiedImageError

if TYPE_CHECKING:
    from marathon_api.settings import Settings

EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
CONTENT_TYPES = {ext: kind for kind, ext in EXTENSIONS.items()}
FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_BRANDING_BYTES = 2 * 1024 * 1024
MAX_BRANDING_PIXELS = 16_000_000
MAX_PRESIGN_SECONDS = 900
# P5-003: entitled original download links live a few minutes at most.
MAX_DOWNLOAD_SECONDS = 300
# P5-010: download file names are server-made: lowercase letters, digits and hyphens.
_DOWNLOAD_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")
# P3-004: each presigned part binds its exact byte length and SHA-256 (S3 rejects others).
MAX_PART_BYTES = 10 * 1024 * 1024
_SHA256_B64 = re.compile(r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_KEY = re.compile(
    rf"(?P<namespace>originals|previews|thumbnails|branding)/(?P<org>{_UUID})/"
    rf"(?P<event>{_UUID})/(?P<name>[0-9a-f]{{32}}\.bin|[0-9a-f]{{32}}\.jpg|"
    r"(?:logo|cover)-[0-9a-f]{32}\.(?:png|jpg|webp))"
)


class StorageError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Object storage operation failed")


class InvalidStorageInput(ValueError):
    def __init__(self) -> None:
        super().__init__("Invalid object storage input")


class StorageNotFound(FileNotFoundError):
    def __init__(self) -> None:
        super().__init__("Object not found")


class Namespace(StrEnum):
    ORIGINALS = "originals"
    PREVIEWS = "previews"
    THUMBNAILS = "thumbnails"
    BRANDING = "branding"


def generate_key(
    organization_id: UUID,
    event_id: UUID,
    namespace: Namespace,
    *,
    branding_kind: str = "logo",
    content_type: str = "image/png",
) -> str:
    """No filename/path argument: suffixes and identifiers originate on the server."""
    if not isinstance(organization_id, UUID) or not isinstance(event_id, UUID):
        raise InvalidStorageInput()
    if not isinstance(namespace, Namespace):
        raise InvalidStorageInput()
    name = uuid4().hex
    if namespace == Namespace.BRANDING:
        if branding_kind not in {"logo", "cover"} or content_type not in EXTENSIONS:
            raise InvalidStorageInput()
        name = f"{branding_kind}-{name}.{EXTENSIONS[content_type]}"
    else:
        name += ".bin" if namespace == Namespace.ORIGINALS else ".jpg"
    return f"{namespace}/{organization_id}/{event_id}/{name}"


def _validate_key(key: str, organization_id: UUID | None, event_id: UUID | None) -> Namespace:
    match = _KEY.fullmatch(key) if isinstance(key, str) else None
    if match is None:
        raise InvalidStorageInput()
    namespace = Namespace(match["namespace"])
    name = match["name"]
    if (
        (organization_id is not None and match["org"] != str(organization_id))
        or (event_id is not None and match["event"] != str(event_id))
        or (namespace == Namespace.ORIGINALS and not name.endswith(".bin"))
        or (namespace in {Namespace.PREVIEWS, Namespace.THUMBNAILS} and not name.endswith(".jpg"))
        or (namespace == Namespace.BRANDING and not name.startswith(("logo-", "cover-")))
        or (namespace != Namespace.BRANDING and name.startswith(("logo-", "cover-")))
    ):
        raise InvalidStorageInput()
    return namespace


_ORIENTATION = {
    2: (Image.Transpose.FLIP_LEFT_RIGHT,),
    3: (Image.Transpose.ROTATE_180,),
    4: (Image.Transpose.FLIP_TOP_BOTTOM,),
    5: (Image.Transpose.TRANSPOSE,),
    6: (Image.Transpose.ROTATE_270,),
    7: (Image.Transpose.TRANSVERSE,),
    8: (Image.Transpose.ROTATE_90,),
}


def _upright(image: Image.Image) -> Image.Image:
    """Apply only the EXIF orientation value. Unlike ImageOps.exif_transpose this never
    re-serialises the EXIF block, which raises on malformed EXIF; anything unreadable or
    unknown means no rotation."""
    try:
        orientation = image.getexif().get(0x0112)
    except Exception:
        return image
    result = image
    for step in _ORIENTATION.get(orientation, ()) if isinstance(orientation, int) else ():
        result = result.transpose(step)
    return result


def reencode_branding(content_type: str, data: bytes) -> bytes:
    """Decode the complete image, enforce limits, discard metadata and trailing payloads."""
    if content_type not in FORMATS or not 0 < len(data) <= MAX_BRANDING_BYTES:
        raise InvalidStorageInput()
    _redact_storage_logs()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                # Phone and camera JPEGs often carry a second picture (depth or HDR gain map)
                # and decode as MPO: keep only the primary picture, which is the JPEG itself.
                # Every other multi-frame image (animated WebP or PNG) is still refused.
                multi_picture_jpeg = content_type == "image/jpeg" and image.format == "MPO"
                if (
                    (image.format != FORMATS[content_type] and not multi_picture_jpeg)
                    or image.width * image.height > MAX_BRANDING_PIXELS
                    or (getattr(image, "n_frames", 1) != 1 and not multi_picture_jpeg)
                ):
                    raise InvalidStorageInput()
                if multi_picture_jpeg:
                    image.seek(0)
                image.load()
                # Apply the EXIF rotation before metadata is discarded (phone photos).
                upright = _upright(image)
                mode = "RGB" if content_type == "image/jpeg" else "RGBA"
                clean = Image.new(mode, upright.size)
                clean.paste(upright.convert(mode))
                output = BytesIO()
                clean.save(output, format=FORMATS[content_type])
                encoded = output.getvalue()
                if len(encoded) > MAX_BRANDING_BYTES:
                    raise InvalidStorageInput()
                return encoded
    except (
        OSError,
        ValueError,
        SyntaxError,
        UnidentifiedImageError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ):
        raise InvalidStorageInput() from None


def image_matches(content_type: str, data: bytes) -> bool:
    """S9 compatibility: validate by decoding, rather than trusting magic bytes."""
    try:
        reencode_branding(content_type, data)
        return True
    except InvalidStorageInput:
        return False


@dataclass(frozen=True)
class ObjectHead:
    size: int
    content_type: str
    etag: str = field(default="", repr=False)


@dataclass(frozen=True, repr=False)
class MultipartUpload:
    key: str
    upload_id: str


@dataclass(frozen=True)
class CompletedPart:
    number: int
    etag: str = field(repr=False)
    checksum_sha256: str = field(repr=False)


class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def head(self, key: str) -> ObjectHead: ...

    def initiate_multipart(self) -> MultipartUpload: ...

    def presign_part(
        self,
        upload: MultipartUpload,
        number: int,
        *,
        content_length: int,
        checksum_sha256: str,
        expires_in: int = MAX_PRESIGN_SECONDS,
    ) -> str: ...

    def complete_multipart(self, upload: MultipartUpload, parts: list[CompletedPart]) -> None: ...

    def abort_multipart(self, upload: MultipartUpload) -> None: ...

    def delete_branding(self, key: str) -> None: ...


def _content_type(key: str) -> str:
    return CONTENT_TYPES.get(key.rsplit(".", 1)[-1], "application/octet-stream")


def _prepare(key: str, data: bytes) -> bytes:
    return reencode_branding(_content_type(key), data) if key.startswith("branding/") else data


class LocalDiskStorage:
    """Private local S9 files. Scope is optional because the legacy router authorizes it.

    Direct multipart operations require S3Storage; there is no local upload HTTP endpoint.
    """

    def __init__(
        self, root: str, organization_id: UUID | None = None, event_id: UUID | None = None
    ):
        if (organization_id is None) != (event_id is None):
            raise InvalidStorageInput()
        if organization_id is not None and (
            not isinstance(organization_id, UUID) or not isinstance(event_id, UUID)
        ):
            raise InvalidStorageInput()
        self.root = Path(root).resolve()
        self.organization_id = organization_id
        self.event_id = event_id

    def _path(self, key: str) -> Path:
        _validate_key(key, self.organization_id, self.event_id)
        try:
            path = (self.root / key).resolve()
        except OSError:
            raise StorageError() from None
        if not path.is_relative_to(self.root):
            raise InvalidStorageInput()
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        data = _prepare(key, data)
        temporary: Path | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                temporary.chmod(0o600)
                stream.write(data)
            temporary.replace(path)
        except OSError:
            raise StorageError() from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    raise StorageError() from None

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise StorageNotFound() from None
        except OSError:
            raise StorageError() from None

    def delete_branding(self, key: str) -> None:
        """Remove a replaced or removed event logo or cover. Only branding keys are
        accepted, so photos can never be removed here. Absent is done."""
        if _validate_key(key, self.organization_id, self.event_id) != Namespace.BRANDING:
            raise InvalidStorageInput()
        path = self._path(key)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            raise StorageError() from None

    def head(self, key: str) -> ObjectHead:
        path = self._path(key)
        try:
            return ObjectHead(path.stat().st_size, _content_type(key))
        except FileNotFoundError:
            raise StorageNotFound() from None
        except OSError:
            raise StorageError() from None

    def initiate_multipart(self) -> MultipartUpload:
        raise StorageError()

    def presign_part(
        self,
        upload: MultipartUpload,
        number: int,
        *,
        content_length: int,
        checksum_sha256: str,
        expires_in: int = MAX_PRESIGN_SECONDS,
    ) -> str:
        raise StorageError()

    def complete_multipart(self, upload: MultipartUpload, parts: list[CompletedPart]) -> None:
        raise StorageError()

    def abort_multipart(self, upload: MultipartUpload) -> None:
        raise StorageError()


class _PrivateStorageLogs:
    def __init__(self, previous: Callable[..., logging.LogRecord]) -> None:
        self.previous = previous

    def __call__(self, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = self.previous(*args, **kwargs)
        if record.name.split(".", 1)[0] in {"boto3", "botocore", "s3transfer", "urllib3", "PIL"}:
            record.msg = "Storage diagnostic redacted"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return record


def _redact_storage_logs() -> None:
    """SDK/Pillow DEBUG traces may contain private data; redact before handlers see them."""
    previous = logging.getLogRecordFactory()
    if not isinstance(previous, _PrivateStorageLogs):
        logging.setLogRecordFactory(_PrivateStorageLogs(previous))


class S3Storage:
    """One live-authorized org/event scope, using standard SDK credential providers.

    Upload workflows retain handles server-side; client keys/IDs never grant authority.
    S3 validates the key/upload ID association. No custom endpoint or public ACL is used.
    """

    def __init__(
        self,
        originals_bucket: str,
        previews_bucket: str,
        organization_id: UUID,
        event_id: UUID,
        *,
        region: str = "us-east-1",
        client: Any = None,
    ) -> None:
        if (
            not isinstance(organization_id, UUID)
            or not isinstance(event_id, UUID)
            or originals_bucket == previews_bucket
            or not all(
                re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
                for bucket in (originals_bucket, previews_bucket)
            )
        ):
            raise InvalidStorageInput()
        self.organization_id = organization_id
        self.event_id = event_id
        self._originals_bucket = originals_bucket
        self._previews_bucket = previews_bucket
        _redact_storage_logs()
        try:
            if client is None:
                import boto3  # type: ignore[import-untyped]
                from botocore.config import Config  # type: ignore[import-untyped]

                client = boto3.client(
                    "s3",
                    region_name=region,
                    use_ssl=True,
                    config=Config(
                        signature_version="s3v4",
                        ignore_configured_endpoint_urls=True,
                        connect_timeout=5,
                        read_timeout=30,
                        retries={"mode": "standard", "max_attempts": 3},
                    ),
                )
            self._client = client
        except Exception:
            raise StorageError() from None

    def _location(self, key: str) -> dict[str, str]:
        namespace = _validate_key(key, self.organization_id, self.event_id)
        bucket = (
            self._originals_bucket
            if namespace in {Namespace.ORIGINALS, Namespace.BRANDING}
            else self._previews_bucket
        )
        return {"Bucket": bucket, "Key": key}

    def _call(self, operation: str, **params: Any) -> Any:
        try:
            return getattr(self._client, operation)(**params)
        except Exception as exc:
            from botocore.exceptions import ClientError  # type: ignore[import-untyped]

            if (
                operation in {"abort_multipart_upload", "list_parts"}
                and isinstance(exc, ClientError)
                and exc.response.get("Error", {}).get("Code") == "NoSuchUpload"
            ):
                raise StorageNotFound() from None
            if isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") in {
                "404",
                "NoSuchKey",
                "NotFound",
            }:
                raise StorageNotFound() from None
            raise StorageError() from None

    def put(self, key: str, data: bytes) -> None:
        location = self._location(key)
        self._call(
            "put_object",
            **location,
            Body=_prepare(key, data),
            ContentType=_content_type(key),
            ServerSideEncryption="AES256",
        )

    def head(self, key: str) -> ObjectHead:
        location = self._location(key)
        if key.startswith("originals/"):
            # HEAD requires original-byte GET permission and can return 403 for a
            # missing key. The API instead lists one exact, server-held key under
            # a prefix-constrained role. Never treat AccessDenied as absence.
            result = self._call("list_objects_v2", Bucket=location["Bucket"], Prefix=key, MaxKeys=1)
            items = result.get("Contents", [])
            if not isinstance(items, list):
                raise StorageError()
            if not items:
                raise StorageNotFound()
            if len(items) != 1 or items[0].get("Key") != key:
                raise StorageError()
            item = items[0]
            size, etag = item.get("Size"), item.get("ETag")
            if type(size) is not int or size < 0 or not isinstance(etag, str):
                raise StorageError()
            return ObjectHead(size, "application/octet-stream", etag)
        result = self._call("head_object", **location)
        return ObjectHead(
            result["ContentLength"],
            result.get("ContentType", _content_type(key)),
            result.get("ETag", ""),
        )

    def get(self, key: str) -> bytes:
        result = self._call("get_object", **self._location(key))
        try:
            body = result["Body"]
            try:
                data: bytes = body.read()
                return data
            finally:
                body.close()
        except Exception:
            raise StorageError() from None

    def delete_branding(self, key: str) -> None:
        """Remove a replaced or removed event logo or cover of this organization and event.

        Only branding keys are accepted, so originals and photo variants can never be
        removed here. Absent is done.
        """
        if _validate_key(key, self.organization_id, self.event_id) != Namespace.BRANDING:
            raise InvalidStorageInput()
        try:
            self._call("delete_object", **self._location(key))
        except StorageNotFound:
            return

    def delete_variant(self, key: str) -> None:
        """P3-021 purge: remove one server-held derivative of a tombstoned photo.

        Only preview/thumbnail keys of this storage's own organization and event are
        accepted, so originals and branding can never be removed here. Variant keys are
        content-addressed per photo, so no other photo shares them. Absent is done.
        """
        if _validate_key(key, self.organization_id, self.event_id) not in {
            Namespace.PREVIEWS,
            Namespace.THUMBNAILS,
        }:
            raise InvalidStorageInput()
        try:
            self._call("delete_object", **self._location(key))
        except StorageNotFound:
            return

    def initiate_multipart(self) -> MultipartUpload:
        key = generate_key(self.organization_id, self.event_id, Namespace.ORIGINALS)
        result = self._call(
            "create_multipart_upload",
            **self._location(key),
            ContentType="application/octet-stream",
            ServerSideEncryption="AES256",
            # Every part must then carry, and S3 must verify, its own SHA-256.
            ChecksumAlgorithm="SHA256",
        )
        return MultipartUpload(key, result["UploadId"])

    def _upload_location(self, upload: MultipartUpload) -> dict[str, str]:
        location = self._location(upload.key)
        if (
            not upload.key.startswith("originals/")
            or not isinstance(upload.upload_id, str)
            or not 1 <= len(upload.upload_id) <= 2048
            or not upload.upload_id.isascii()
            or any(ord(char) < 33 or ord(char) > 126 for char in upload.upload_id)
        ):
            raise InvalidStorageInput()
        return {**location, "UploadId": upload.upload_id}

    def presign_part(
        self,
        upload: MultipartUpload,
        number: int,
        *,
        content_length: int,
        checksum_sha256: str,
        expires_in: int = MAX_PRESIGN_SECONDS,
    ) -> str:
        location = self._upload_location(upload)
        if (
            type(number) is not int
            or not 1 <= number <= 10_000
            or type(expires_in) is not int
            or not 1 <= expires_in <= MAX_PRESIGN_SECONDS
            or type(content_length) is not int
            or not 1 <= content_length <= MAX_PART_BYTES
            or not isinstance(checksum_sha256, str)
            or not _SHA256_B64.fullmatch(checksum_sha256)
        ):
            raise InvalidStorageInput()
        # Both become SigV4 signed headers: S3 refuses a PUT with any other length or a
        # body whose SHA-256 differs, so a URL cannot carry more or different bytes.
        result: str = self._call(
            "generate_presigned_url",
            ClientMethod="upload_part",
            Params={
                **location,
                "PartNumber": number,
                "ContentLength": content_length,
                "ChecksumSHA256": checksum_sha256,
            },
            ExpiresIn=expires_in,
            HttpMethod="PUT",
        )
        return result

    def presign_get(
        self, key: str, *, expires_in: int, content_type: str, download_name: str
    ) -> str:
        """P5-003: a short-lived link to one original of this storage's organization and
        event, for an entitled download. Only originals keys are accepted; the client is the
        download role's session, which can read nothing but this event's originals. The
        link and key are never logged.

        P5-010: originals are stored as untyped ``.bin`` objects, so the link names the
        image type and a server-made file name (never the uploader's filename); without
        them browsers save the photo as ``<random>.bin``."""
        if _validate_key(key, self.organization_id, self.event_id) is not Namespace.ORIGINALS:
            raise InvalidStorageInput()
        if type(expires_in) is not int or not 1 <= expires_in <= MAX_DOWNLOAD_SECONDS:
            raise InvalidStorageInput()
        if not isinstance(content_type, str) or content_type not in EXTENSIONS:
            raise InvalidStorageInput()
        if not isinstance(download_name, str):
            raise InvalidStorageInput()
        if _DOWNLOAD_NAME.fullmatch(download_name) is None:
            raise InvalidStorageInput()
        filename = f"{download_name}.{EXTENSIONS[content_type]}"
        result: str = self._call(
            "generate_presigned_url",
            ClientMethod="get_object",
            Params={
                **self._location(key),
                "ResponseContentType": content_type,
                "ResponseContentDisposition": f'attachment; filename="{filename}"',
            },
            ExpiresIn=expires_in,
            HttpMethod="GET",
        )
        return result

    def complete_multipart(self, upload: MultipartUpload, parts: list[CompletedPart]) -> None:
        location = self._upload_location(upload)
        if not 1 <= len(parts) <= 10_000:
            raise InvalidStorageInput()
        previous = 0
        for part in parts:
            if (
                type(part.number) is not int
                or not previous < part.number <= 10_000
                or not re.fullmatch(r'(?:[0-9a-fA-F]{32}|"[0-9a-fA-F]{32}")', part.etag)
                or not isinstance(part.checksum_sha256, str)
                or not _SHA256_B64.fullmatch(part.checksum_sha256)
            ):
                raise InvalidStorageInput()
            previous = part.number
        self._call(
            "complete_multipart_upload",
            **location,
            MultipartUpload={
                "Parts": [
                    {"PartNumber": p.number, "ETag": p.etag, "ChecksumSHA256": p.checksum_sha256}
                    for p in parts
                ]
            },
        )

    def abort_multipart(self, upload: MultipartUpload) -> None:
        """Abort and verify one bounded page before acknowledging cleanup.

        S3 can finish an in-flight part concurrently with an abort. Retain retry
        intent unless ListParts is empty or the upload no longer exists. No loop,
        bucket listing, or premature durable acknowledgement is permitted.
        """
        location = self._upload_location(upload)
        try:
            self._call("abort_multipart_upload", **location)
            result = self._call("list_parts", **location, MaxParts=1)
        except StorageNotFound:
            return
        if not isinstance(result, dict) or result.get("Parts") or result.get("IsTruncated"):
            raise StorageError()


def create_storage(
    settings: Settings, organization_id: UUID, event_id: UUID, *, purpose: str = "upload"
) -> ObjectStorage | None:
    """Factory for new upload/worker consumers; S9 keeps its existing local wiring."""
    if settings.object_storage_backend == "s3":
        from marathon_api.aws_clients import storage_client

        return S3Storage(
            settings.originals_bucket,
            settings.previews_bucket,
            organization_id,
            event_id,
            region=settings.aws_region,
            client=storage_client(settings, organization_id, event_id, purpose=purpose),
        )
    if settings.branding_storage_dir:
        return LocalDiskStorage(settings.branding_storage_dir, organization_id, event_id)
    return None
