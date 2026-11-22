"""Bounded private original reads and conditional duplicate deletion.

Only server-persisted keys resolved by PipelineWorker may enter this scoped adapter.
It adds no public storage endpoint and never falls back to unconditional deletion.
"""

import re
from typing import Any, Protocol
from uuid import UUID

from marathon_api.storage import (
    Namespace,
    StorageError,
    _redact_storage_logs,
    _validate_key,
)
from marathon_api.worker.validation import MAX_ORIGINAL_BYTES, InvalidOriginal


def _valid_etag(value: Any) -> bool:
    # S3 returns quoted opaque tags. In particular, disallow IfMatch="*".
    return isinstance(value, str) and re.fullmatch(r'"[A-Za-z0-9-]{1,128}"', value) is not None


class OriginalMissing(StorageError):
    pass


class OriginalChanged(StorageError):
    pass


class OriginalStore(Protocol):
    def read(self, key: str, *, etag: str | None = None) -> tuple[bytes, str]: ...
    def delete(self, key: str, *, etag: str) -> None: ...

    def head_etag(self, key: str) -> str: ...


class S3OriginalStore:
    def __init__(self, client: Any, bucket: str, organization_id: UUID, event_id: UUID):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
            raise StorageError()
        self.client = client
        self.bucket = bucket
        self.organization_id = organization_id
        self.event_id = event_id
        _redact_storage_logs()

    def _location(self, key: str) -> dict[str, str]:
        if _validate_key(key, self.organization_id, self.event_id) != Namespace.ORIGINALS:
            raise StorageError()
        return {"Bucket": self.bucket, "Key": key}

    def read(self, key: str, *, etag: str | None = None) -> tuple[bytes, str]:
        location = self._location(key)
        invalid_size = False
        too_large = False
        unavailable = ""
        try:
            if etag is not None:
                if not _valid_etag(etag):
                    raise StorageError()
                location["IfMatch"] = etag
            result = self.client.get_object(**location)
            body = result["Body"]
            try:
                size = result["ContentLength"]
                if not 0 < size <= MAX_ORIGINAL_BYTES:
                    invalid_size = size <= 0
                    too_large = size > MAX_ORIGINAL_BYTES
                else:
                    # ContentLength can be stale/incorrect on a synthetic provider;
                    # never perform an unbounded SDK Body.read().
                    data = body.read(MAX_ORIGINAL_BYTES + 1)
                    too_large = len(data) > MAX_ORIGINAL_BYTES
                    if not too_large and len(data) == size:
                        etag = result["ETag"]
                        if _valid_etag(etag):
                            return data, etag
            finally:
                body.close()
        except Exception as exc:
            from botocore.exceptions import ClientError  # type: ignore[import-untyped]

            if isinstance(exc, ClientError):
                code = exc.response.get("Error", {}).get("Code")
                if code in {"404", "NoSuchKey", "NotFound"}:
                    unavailable = "missing"
                elif code in {"412", "PreconditionFailed"}:
                    unavailable = "changed"
        if unavailable == "missing":
            raise OriginalMissing()
        if unavailable == "changed":
            raise OriginalChanged()
        if invalid_size:
            raise InvalidOriginal()
        if too_large:
            raise InvalidOriginal("image_too_large")
        raise StorageError()

    def head_etag(self, key: str) -> str:
        """Metadata only: rejected objects may be too large or malformed to read.

        Never fetch original bytes merely to remove an already rejected object.
        """
        location = self._location(key)
        missing = False
        try:
            result = self.client.head_object(**location)
            etag = result.get("ETag")
            if _valid_etag(etag):
                return str(etag)
        except Exception as exc:
            from botocore.exceptions import ClientError

            missing = isinstance(exc, ClientError) and exc.response.get("Error", {}).get(
                "Code"
            ) in {"404", "NoSuchKey", "NotFound"}
        if missing:
            raise OriginalMissing()
        raise StorageError()

    def delete(self, key: str, *, etag: str) -> None:
        """Only after durable rejection commit; IfMatch protects object replacement.

        The caller holds the shared database original-reference lock and has
        persisted cleanup intent. No unconditional fallback is permitted.
        A 404 is already clean; 412/other failures remain retryable, never unconditional.
        """
        location = self._location(key)
        if not _valid_etag(etag):
            raise StorageError()
        changed = False
        try:
            self.client.delete_object(**location, IfMatch=etag)
            return
        except Exception as exc:
            from botocore.exceptions import ClientError

            if isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") in {
                "404",
                "NoSuchKey",
                "NotFound",
            }:
                return
            if isinstance(exc, ClientError):
                changed = exc.response.get("Error", {}).get("Code") in {"412", "PreconditionFailed"}
        if changed:
            raise OriginalChanged()
        raise StorageError()
