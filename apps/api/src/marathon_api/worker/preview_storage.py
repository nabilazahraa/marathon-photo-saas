"""Scoped derivative-only short-lived S3 signatures. No original GET/sign interface."""

from typing import Any
from uuid import UUID

from pydantic import Field, model_validator

from marathon_api.settings import WorkerSettings
from marathon_api.storage import Namespace, S3Storage, StorageError, _validate_key

PREVIEW_URL_SECONDS = 120


class PreviewWorkerSettings(WorkerSettings):
    previews_bucket: str = Field(default="", repr=False)

    @model_validator(mode="after")
    def private_buckets(self) -> "PreviewWorkerSettings":
        # Reuse the storage adapter's exact bucket/scope configuration checks.
        scope = UUID(int=0)
        S3Storage(self.originals_bucket, self.previews_bucket, scope, scope, client=object())
        return self


class PreviewSigner:
    def __init__(self, storage: S3Storage):
        self.storage = storage

    def sign(self, key: str, org: UUID, event: UUID) -> str:
        try:
            if _validate_key(key, org, event) not in {Namespace.PREVIEWS, Namespace.THUMBNAILS}:
                raise StorageError()
            # S3Storage also verifies the adapter's bound org/event and maps only
            # these namespaces to the distinct private previews bucket.
            location = self.storage._location(key)
            url: Any = self.storage._client.generate_presigned_url(
                "get_object",
                Params={
                    **location,
                    "ResponseContentType": "image/jpeg",
                    "ResponseCacheControl": "no-store",
                    "ResponseContentDisposition": "inline",
                },
                ExpiresIn=PREVIEW_URL_SECONDS,
                HttpMethod="GET",
            )
            if isinstance(url, str) and url.startswith("https://"):
                return url
        except Exception:
            pass
        raise StorageError()
