"""P4-002 participant gallery schemas (shared contract: schemas_<module>.py)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _View(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class PhotoPreview(_View):
    """Short-lived links to watermarked derivatives only; never originals or object keys."""

    photo_id: UUID = Field(alias="photoId")
    preview_url: str = Field(alias="previewUrl", json_schema_extra={"format": "uri"})
    preview_expires_at: datetime = Field(alias="previewExpiresAt")
    captured_at: datetime | None = Field(default=None, alias="capturedAt")
    thumbnail_url: str = Field(alias="thumbnailUrl", json_schema_extra={"format": "uri"})
    thumbnail_expires_at: datetime = Field(alias="thumbnailExpiresAt")
    # P4-011: shown without staff approval, so the runner may hide it with "This isn't me".
    # Found by the runner's face, or since P4-012 by their bib read on a person; the wire name
    # is kept.
    found_by_face: bool = Field(default=False, alias="foundByFace")


class PhotoPage(_View):
    items: list[PhotoPreview]
    next_cursor: str | None = Field(default=None, alias="nextCursor")
    total_count: int = Field(alias="totalCount")
    # FR-PUB-03 term. The session works only while the event is published, so the gallery
    # of any page served is live.
    gallery_status: Literal["live"] = Field(default="live", alias="galleryStatus")
