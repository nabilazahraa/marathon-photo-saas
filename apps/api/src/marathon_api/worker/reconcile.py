"""Trusted operator recovery entrypoint; never registered as an HTTP route.

A deployment must schedule this entrypoint for explicit organization/event scopes.
Tenant enumeration and broad database/storage rights are forbidden. Published work
older than the transport grace interval can be replayed; DB/SQS budgets stay bounded.
"""

import argparse
from dataclasses import asdict
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from marathon_api.worker.cleanup import sweep_rejected
from marathon_api.worker.dispatch import recover_event_jobs
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.publication import Publisher


class RecoveryScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    organization_id: UUID
    event_id: UUID
    after: UUID | None = None
    limit: int = Field(default=100, ge=1, le=1000, strict=True)
    cleanup_uploads: bool = Field(default=False, strict=True)
    cleanup_rejected: bool = Field(default=False, strict=True)
    cleanup_after: UUID | None = None
    cleanup_limit: int = Field(default=25, ge=1, le=100, strict=True)
    # P3-021: purge storage of tombstoned photos (all due events) in this invocation.
    purge_deleted_photos: bool = Field(default=False, strict=True)
    purge_limit: int = Field(default=25, ge=1, le=100, strict=True)
    # P4-003: delete event face data due at gallery close or 90 days (all due events).
    purge_face_data: bool = Field(default=False, strict=True)


def recovery_handler(event: object, context: Any = None) -> dict[str, Any]:
    from marathon_api.worker.lambda_handler import _runtime

    failed = False
    try:
        scope = RecoveryScope.model_validate(event)
        worker, queue, _, _, _ = _runtime()
        uploads = None
        if scope.cleanup_uploads:
            from marathon_api.worker.upload_cleanup import cleanup_adapters, recover_uploads

            if not isinstance(worker, PipelineWorker):
                raise RuntimeError("cleanup_unavailable")
            stores, multipart = cleanup_adapters()
            uploads = asdict(
                recover_uploads(
                    worker.database,
                    stores,
                    multipart,
                    organization=scope.organization_id,
                    event=scope.event_id,
                    limit=scope.cleanup_limit,
                    has_budget=lambda: (
                        context is None or context.get_remaining_time_in_millis() > 65000
                    ),
                )
            )
        purge = None
        if scope.purge_deleted_photos:
            from marathon_api.worker.photo_purge import purge_all_deleted_photos
            from marathon_api.worker.upload_cleanup import cleanup_adapters

            if not isinstance(worker, PipelineWorker):
                raise RuntimeError("purge_unavailable")
            purge_originals, purge_variants = cleanup_adapters()
            # Sweeps every event with due deletions, not only this scope's event.
            purge = asdict(
                purge_all_deleted_photos(
                    worker.database,
                    purge_originals,
                    # cleanup_adapters builds S3Storage, which provides delete_variant.
                    purge_variants,  # type: ignore[arg-type]
                    session_organization=scope.organization_id,
                    limit=scope.purge_limit,
                    has_budget=lambda: (
                        context is None or context.get_remaining_time_in_millis() > 65000
                    ),
                )
            )
        faces = None
        if scope.purge_face_data:
            from marathon_api.worker.face_index import FacePipelineWorker
            from marathon_api.worker.face_retention import sweep_face_retention

            if not isinstance(worker, FacePipelineWorker):
                raise RuntimeError("face_retention_unavailable")
            # Sweeps every event with due face data, not only this scope's event.
            faces = asdict(
                sweep_face_retention(
                    worker.database,
                    worker.face_provider,
                    session_organization=scope.organization_id,
                    has_budget=lambda: (
                        context is None or context.get_remaining_time_in_millis() > 65000
                    ),
                )
            )
        cleanup = None
        if scope.cleanup_rejected:
            if not isinstance(worker, PipelineWorker):
                raise RuntimeError("cleanup_unavailable")
            cleanup = asdict(
                sweep_rejected(
                    worker.database,
                    worker.stores,
                    organization=scope.organization_id,
                    event=scope.event_id,
                    after=scope.cleanup_after,
                    limit=scope.cleanup_limit,
                    has_budget=lambda: (
                        context is None or context.get_remaining_time_in_millis() > 120000
                    ),
                )
            )
            cleanup["cursor"] = str(cleanup["cursor"]) if cleanup["cursor"] else None
        result = Publisher(worker.database, queue).recover(
            organization=scope.organization_id,
            event=scope.event_id,
            limit=scope.limit,
            after=scope.after,
        )
        response: dict[str, Any]
        if result.scanned == 0:
            legacy = recover_event_jobs(
                worker.database,
                queue,
                organization_id=scope.organization_id,
                event_id=scope.event_id,
                limit=scope.limit,
                after=scope.after,
                legacy_only=True,
            )
            response = dict(
                scanned=legacy.scanned,
                published=legacy.sent,
                pending=legacy.failed,
                cursor=str(legacy.cursor) if legacy.cursor else None,
            )
        else:
            response = asdict(result)
            response["cursor"] = str(result.cursor) if result.cursor else None
        if uploads is not None:
            response["uploads"] = uploads
        if cleanup is not None:
            response["cleanup"] = cleanup
        if purge is not None:
            response["purge"] = purge
        if faces is not None:
            response["face_retention"] = faces
        return response
    except Exception:
        failed = True
    if failed:
        raise RuntimeError("recovery_unavailable")
    raise RuntimeError("recovery_unavailable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--organization", type=UUID, required=True)
    parser.add_argument("--event", type=UUID, required=True)
    parser.add_argument("--after", type=UUID)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--cleanup-uploads", action="store_true")
    parser.add_argument("--cleanup-rejected", action="store_true")
    parser.add_argument("--cleanup-after", type=UUID)
    parser.add_argument("--cleanup-limit", type=int, default=25)
    args = parser.parse_args()
    scope = RecoveryScope(
        organization_id=args.organization,
        event_id=args.event,
        after=args.after,
        limit=args.limit,
        cleanup_rejected=args.cleanup_rejected,
        cleanup_uploads=args.cleanup_uploads,
        cleanup_after=args.cleanup_after,
        cleanup_limit=args.cleanup_limit,
    )
    result = recovery_handler(scope.model_dump())
    # Counts and a pagination identifier only; never object paths, errors, or credentials.
    print(
        f"Scanned {result['scanned']}; published {result['published']}; pending {result['pending']}"
    )
    if "uploads" in result:
        print(f"Upload cleanup: {result['uploads']}")
    if "cleanup" in result:
        print(f"Cleanup: {result['cleanup']}")
    if result["cursor"]:
        print(f"Recovery cursor: {result['cursor']}")


if __name__ == "__main__":
    main()


def cleanup_handler(event: object, context: Any = None) -> dict[str, Any]:
    """Disabled scheduled entrypoint. Input is one explicitly configured trusted scope."""
    scope = RecoveryScope.model_validate(event)
    return recovery_handler(
        scope.model_copy(update={"cleanup_uploads": True}).model_dump(), context
    )
