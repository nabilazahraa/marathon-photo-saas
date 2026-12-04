"""Audited photo publication with persisted preview readiness and atomic bounded batches."""

from uuid import UUID

from fastapi import APIRouter, Response
from sqlalchemy import select, text

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import (
    BulkPhotoPublicationRequest,
    PhotoPublicationRequest,
    PublicationStatus,
)
from marathon_api.worker.previews import valid_variant

router = APIRouter(prefix="/events/{event_id}/photos", tags=["Photo publication"])


def _change(
    event_id: UUID,
    photo_ids: list[UUID],
    status: PublicationStatus,
    actor: Staff,
    context: AppContext,
) -> None:
    org, _ = event_scope(context, actor, event_id, "review")
    with staff_transaction(context.db, actor, org) as (session, member):
        session.scalar(
            select(Event)
            .where(Event.organization_id == org, Event.id == event_id)
            .with_for_update(read=True)
        )
        authorize_event(session, member, event_id, "review")
        # Lock waits must be followed by fresh snapshots (including worker completion).
        if (
            session.scalar(text("SELECT current_setting('transaction_isolation')"))
            != "read committed"
        ):
            raise unavailable()
        params = dict(org=org, event=event_id, photos=sorted(photo_ids))
        # One bounded scan; PostgreSQL sorts before LockRows. No job locks: the
        # preview worker takes job -> photo, so photo -> job would invert its order.
        rows = list(
            session.execute(
                text("""SELECT id,publication_status FROM marathon.photos
            WHERE organization_id=:org AND event_id=:event AND id=ANY(:photos)
            ORDER BY id FOR UPDATE"""),
                params,
            ).mappings()
        )
        if len(rows) != len(photo_ids):
            raise denied(404)
        changed = [row for row in rows if row["publication_status"] != status]
        if not changed:
            return
        params["photos"] = [row["id"] for row in changed]
        if status == "published":
            # Separate statement after photo locking sees committed worker results.
            # Both immutable v1 variants and completed preview job must agree on
            # tenant/event/photo. Whole-photo processing_status also covers OCR
            # and is intentionally not used as a proxy for preview completion.
            variants = list(
                session.execute(
                    text("""SELECT v.photo_id,v.variant_kind,
                v.private_object_key,v.width_px,v.height_px,v.watermark_version
                FROM marathon.photo_variants v
                WHERE v.organization_id=:org AND v.event_id=:event
                  AND v.photo_id=ANY(:photos) AND EXISTS (
                    SELECT 1 FROM marathon.photo_processing_jobs j
                    WHERE (j.organization_id,j.event_id,j.photo_id)=
                        (v.organization_id,v.event_id,v.photo_id)
                      AND j.job_kind='preview' AND j.processing_version>=1
                      AND j.status='completed' AND j.finished_at IS NOT NULL)"""),
                    params,
                ).mappings()
            )
            ready: dict[UUID, set[str]] = {row["id"]: set() for row in changed}
            for variant in variants:
                if not valid_variant(
                    variant["private_object_key"],
                    org,
                    event_id,
                    variant["variant_kind"],
                    variant["width_px"],
                    variant["height_px"],
                    variant["watermark_version"],
                ):
                    raise denied(409)
                ready[variant["photo_id"]].add(variant["variant_kind"])
            if any(kinds != {"thumbnail", "watermarked_preview"} for kinds in ready.values()):
                raise denied(409)
        updated = session.execute(
            text("""UPDATE marathon.photos SET publication_status=:status,
            published_at=CASE WHEN :status='published' THEN clock_timestamp() ELSE NULL END
            WHERE organization_id=:org AND event_id=:event AND id=ANY(:photos)"""),
            {**params, "status": status},
        )
        # A photo deleted (P3-021) while this request waited for its lock is no longer
        # visible to the update: fail the whole request rather than audit a no-op.
        if updated.rowcount != len(changed):  # type: ignore[attr-defined]
            raise denied(404)
        for row in changed:
            record_audit(
                session,
                organization_id=org,
                event_id=event_id,
                actor_user_id=actor.user_id,
                action="photo.publication_changed",
                resource_type="photo",
                resource_id=row["id"],
                metadata={"from": row["publication_status"], "to": status},
            )


# Declare the static batch path before the UUID route, even for the same method.
@router.patch("/publication", status_code=204, response_class=Response)
def bulk_publication(
    event_id: UUID, body: BulkPhotoPublicationRequest, actor: StaffDep, context: ContextDep
) -> Response:
    _change(event_id, body.photo_ids, body.publication_status, actor, context)
    return Response(status_code=204)


@router.patch("/{photo_id}", status_code=204, response_class=Response)
def photo_publication(
    event_id: UUID,
    photo_id: UUID,
    body: PhotoPublicationRequest,
    actor: StaffDep,
    context: ContextDep,
) -> Response:
    _change(event_id, [photo_id], body.publication_status, actor, context)
    return Response(status_code=204)
