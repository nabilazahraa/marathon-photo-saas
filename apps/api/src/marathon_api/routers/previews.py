"""Staff review access to generated derivatives; participant auth remains Phase 4."""

from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from marathon_api.auth import authorize_event
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event
from marathon_api.onboarding import staff_transaction
from marathon_api.storage import S3Storage, StorageError, create_storage
from marathon_api.worker.preview_storage import PREVIEW_URL_SECONDS, PreviewSigner
from marathon_api.worker.previews import valid_variant

router = APIRouter(prefix="/events/{event_id}/photos", tags=["Previews"])
VariantKind = Literal["thumbnail", "watermarked_preview"]


class PreviewURLView(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    photo_id: UUID = Field(alias="photoId")
    variant_kind: VariantKind = Field(alias="variantKind")
    url: str
    expires_at: datetime = Field(alias="expiresAt")
    width_px: int = Field(alias="widthPx")
    height_px: int = Field(alias="heightPx")
    watermark_version: int = Field(alias="watermarkVersion")


def _signer(context: ContextDep, org: UUID, event: UUID) -> PreviewSigner:
    # Local storage has no public delivery route or signature fallback.
    storage = create_storage(context.config, org, event, purpose="preview")
    if not isinstance(storage, S3Storage):
        raise unavailable()
    return PreviewSigner(storage)


@router.get("/{photo_id}/variants/{variant_kind}/url", response_model=PreviewURLView)
def preview_url(
    event_id: UUID, photo_id: UUID, variant_kind: VariantKind, actor: StaffDep, context: ContextDep
) -> PreviewURLView:
    org, _ = event_scope(context, actor, event_id, "review")
    # Live identity/org/member locks block revocation throughout URL minting.
    # Review capability is intentionally owner/admin only (photographers upload only).
    with staff_transaction(context.db, actor, org) as (session, member):
        session.scalar(select(Event).where(Event.id == event_id).with_for_update(read=True))
        authorize_event(session, member, event_id, "review")
        row = (
            session.execute(
                text("""SELECT v.private_object_key,v.width_px,v.height_px,
            v.watermark_version,clock_timestamp() AS now
            FROM marathon.photo_variants v JOIN marathon.photos p
              ON (p.organization_id,p.event_id,p.id)=(v.organization_id,v.event_id,v.photo_id)
            WHERE v.organization_id=:org AND v.event_id=:event AND v.photo_id=:photo
              AND v.variant_kind=:kind AND EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
                WHERE (j.organization_id,j.event_id,j.photo_id)=
                    (v.organization_id,v.event_id,v.photo_id)
                  AND j.job_kind='preview' AND j.status='completed')"""),
                dict(org=org, event=event_id, photo=photo_id, kind=variant_kind),
            )
            .mappings()
            .one_or_none()
        )
        if row is None or not valid_variant(
            row["private_object_key"],
            org,
            event_id,
            variant_kind,
            row["width_px"],
            row["height_px"],
            row["watermark_version"],
        ):
            raise denied(404)
        try:
            url = _signer(context, org, event_id).sign(row["private_object_key"], org, event_id)
        except StorageError:
            raise unavailable() from None
        return PreviewURLView(
            photoId=photo_id,
            variantKind=variant_kind,
            url=url,
            expiresAt=row["now"] + timedelta(seconds=PREVIEW_URL_SECONDS),
            widthPx=row["width_px"],
            heightPx=row["height_px"],
            watermarkVersion=row["watermark_version"],
        )
