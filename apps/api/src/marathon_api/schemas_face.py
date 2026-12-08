"""P4-003 request and response bodies for participant face consent, enrollment and search.

No body carries a face id, a similarity value or image data.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from marathon_api.schemas import ResponseModel


class FaceConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    consent_kind: Literal["face_enrollment", "face_search"] = Field(alias="consentKind")
    action: Literal["granted", "withdrawn"]
    policy_version: str = Field(
        alias="policyVersion", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"
    )


class FaceConsentState(ResponseModel):
    consent_kind: Literal["face_enrollment", "face_search"]
    action: Literal["granted", "withdrawn"] | None
    policy_version: str | None
    recorded_at: datetime | None


class FaceConsentsView(ResponseModel):
    current_policy_version: str
    face_search_available: bool
    consents: list[FaceConsentState]


FaceEnrollmentStatus = Literal[
    "none", "pending", "active", "revoked", "deletion_pending", "deleted"
]


class FaceEnrollmentView(ResponseModel):
    status: FaceEnrollmentStatus


class FaceSearchView(ResponseModel):
    search_id: UUID
    status: Literal["authorized", "processing", "completed", "rejected", "failed"]
    match_count: int | None
    photo_ids: list[UUID] | None = None
    requested_at: datetime | None = None
    processed_at: datetime | None = None
