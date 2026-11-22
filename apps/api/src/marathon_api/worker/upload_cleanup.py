"""Durable upload cleanup through migration 0013's scoped, fenced interface.

Claims commit before provider calls. Execution holds the session and original
reference locks through conditional deletion and acknowledgement. No raw key or
provider handle is accepted from an invocation or returned in its response.
"""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import text

from marathon_api.database import mutation_timeouts
from marathon_api.storage import MultipartUpload, Namespace, ObjectStorage, _validate_key
from marathon_api.worker.originals import OriginalMissing, OriginalStore
from marathon_api.worker.publication import TenantDatabase


@dataclass(frozen=True)
class UploadCleanupResult:
    expired: int = 0
    claimed: int = 0
    completed: int = 0
    protected: int = 0
    pending: int = 0


def recover_uploads(
    database: TenantDatabase,
    stores: Callable[[UUID, UUID], OriginalStore],
    multipart: Callable[[UUID, UUID], ObjectStorage],
    *,
    organization: UUID,
    event: UUID,
    limit: int = 25,
    has_budget: Callable[[], bool] = lambda: True,
) -> UploadCleanupResult:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid_cleanup_limit")
    params = dict(event=event, limit=limit)
    if not has_budget():
        return UploadCleanupResult()
    with database.tenant(organization) as session:
        mutation_timeouts(session)
        expired = int(
            session.scalar(text("SELECT marathon.prepare_upload_cleanup(:event,:limit)"), params)
            or 0
        )
    claimed = completed = protected = pending = 0
    deadline = monotonic() + 45
    for _ in range(limit):
        if monotonic() >= deadline or not has_budget():
            break
        token = uuid4()
        with database.tenant(organization) as session:
            mutation_timeouts(session)
            job = session.scalar(
                text("SELECT job_id FROM marathon.claim_upload_cleanup(:event,:token)"),
                dict(event=event, token=token),
            )
        if job is None:
            break
        claimed += 1
        identity = dict(event=event, job=job, token=token)
        try:
            with database.tenant(organization) as session:
                mutation_timeouts(session)
                session.execute(
                    text("SELECT set_config('idle_in_transaction_session_timeout','150000ms',true)")
                )
                row = (
                    session.execute(
                        text("SELECT * FROM marathon.lock_upload_cleanup(:event,:job,:token)"),
                        identity,
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    raise RuntimeError("cleanup_claim_unavailable")
                key = row["object_key"]
                if _validate_key(key, organization, event) != Namespace.ORIGINALS:
                    raise RuntimeError("cleanup_scope_unavailable")
                if row["is_protected"]:
                    # Aborting this upload ID cannot remove a completed object
                    # already referenced by a photograph. Its bytes remain untouched.
                    if row["needs_abort"] and row["provider_handle"] is not None:
                        multipart(organization, event).abort_multipart(
                            MultipartUpload(key, row["provider_handle"])
                        )
                    state = "protected"
                elif row["needs_abort"]:
                    # Confirm parts are absent, then allow in-flight provider requests
                    # to settle before a separate durable object-deletion attempt.
                    if row["provider_handle"] is not None:
                        multipart(organization, event).abort_multipart(
                            MultipartUpload(key, row["provider_handle"])
                        )
                    state = "aborted"
                else:
                    store = stores(organization, event)
                    try:
                        etag = store.head_etag(key)
                    except OriginalMissing:
                        pass
                    else:
                        store.delete(key, etag=etag)
                    state = "completed"
                ack = session.scalar(
                    text("SELECT marathon.finish_upload_cleanup(:event,:job,:token,:result)"),
                    {**identity, "result": state},
                )
                if not ack:
                    raise RuntimeError("cleanup_lease_unavailable")
            if state == "completed":
                completed += 1
            elif state == "protected":
                protected += 1
            else:
                pending += 1
        except Exception:
            # If the process dies, the committed lease becomes due. Provider/commit
            # ambiguity is retried against the same permanent tombstone and ETag.
            pending += 1
            try:
                with database.tenant(organization) as session:
                    mutation_timeouts(session)
                    session.execute(
                        text("SELECT marathon.finish_upload_cleanup(:event,:job,:token,'retry')"),
                        identity,
                    )
            except Exception:
                pass
    return UploadCleanupResult(expired, claimed, completed, protected, pending)


def cleanup_adapters() -> tuple[
    Callable[[UUID, UUID], OriginalStore], Callable[[UUID, UUID], ObjectStorage]
]:
    import os

    import boto3  # type: ignore[import-untyped]
    from botocore.config import Config  # type: ignore[import-untyped]

    from marathon_api.storage import S3Storage, _redact_storage_logs
    from marathon_api.worker.originals import S3OriginalStore

    _redact_storage_logs()
    # No API/identity secrets or DSN required. The verified runtime owns DB access.
    originals = os.environ["MARATHON_ORIGINALS_BUCKET"]
    previews = os.environ["MARATHON_PREVIEWS_BUCKET"]
    client = boto3.client(
        "s3",
        region_name=os.environ.get("MARATHON_AWS_REGION", "us-east-1"),
        config=Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 2},
            ignore_configured_endpoint_urls=True,
        ),
    )
    return (
        lambda org, event: S3OriginalStore(client, originals, org, event),
        lambda org, event: S3Storage(originals, previews, org, event, client=client),
    )
