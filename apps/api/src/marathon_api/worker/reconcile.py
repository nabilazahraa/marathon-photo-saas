"""Trusted operator recovery entrypoint; never registered as an HTTP route.

A deployment must schedule this entrypoint for explicit organization/event scopes.
No tenant enumeration or broader database/S3 privileges are needed. Published work
older than the transport grace interval can be replayed; DB/SQS budgets stay bounded.
"""

import argparse
from dataclasses import asdict
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from marathon_api.worker.dispatch import recover_event_jobs
from marathon_api.worker.publication import Publisher


class RecoveryScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    organization_id: UUID
    event_id: UUID
    after: UUID | None = None
    limit: int = Field(default=100, ge=1, le=1000, strict=True)


def recovery_handler(event: object, context: Any = None) -> dict[str, Any]:
    from marathon_api.worker.lambda_handler import _runtime

    failed = False
    try:
        scope = RecoveryScope.model_validate(event)
        worker, queue, _, _, _ = _runtime()
        result = Publisher(worker.database, queue).recover(
            organization=scope.organization_id,
            event=scope.event_id,
            limit=scope.limit,
            after=scope.after,
        )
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
            return dict(
                scanned=legacy.scanned,
                published=legacy.sent,
                pending=legacy.failed,
                cursor=str(legacy.cursor) if legacy.cursor else None,
            )
        response = asdict(result)
        response["cursor"] = str(result.cursor) if result.cursor else None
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
    args = parser.parse_args()
    scope = RecoveryScope(
        organization_id=args.organization, event_id=args.event, after=args.after, limit=args.limit
    )
    result = recovery_handler(scope.model_dump())
    # Counts and a pagination identifier only; never object paths, errors, or credentials.
    print(
        f"Scanned {result['scanned']}; published {result['published']}; pending {result['pending']}"
    )
    if result["cursor"]:
        print(f"Recovery cursor: {result['cursor']}")


if __name__ == "__main__":
    main()
