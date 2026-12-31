"""P6-067: the approval queue, its decisions and hiding an event."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from marathon_api.schemas import RequestModel, ResponseModel
from marathon_api.schemas_support import plain_text

EVENT_REASONS = {"test_event", "wrong_details", "not_their_race", "unsuitable"}
IMAGE_REASONS = {"unsuitable", "other_brand", "not_this_race", "quality"}


class AdminApproval(ResponseModel):
    """One event with something to check. A version is present for each part that waits and
    is sent back with the decision, so nobody approves something they have not seen."""

    event_id: UUID
    organization_id: UUID
    organization_name: str
    name: str
    starts_at: datetime | None
    timezone_name: str
    location_label: str | None
    listing_version: str | None
    logo_version: str | None
    cover_version: str | None
    current_logo_version: str | None
    current_cover_version: str | None
    submitted_at: datetime | None
    earlier_events: int
    owner_email: str | None


class AdminApprovalList(ResponseModel):
    items: list[AdminApproval]


class AdminApprovalDecision(RequestModel):
    part: Literal["event", "logo", "cover"]
    version: str = Field(pattern=r"^([a-f0-9]{16}|[a-f0-9]{32})$")
    approve: bool
    reason: (
        Literal[
            "test_event",
            "wrong_details",
            "not_their_race",
            "unsuitable",
            "other_brand",
            "not_this_race",
            "quality",
        ]
        | None
    ) = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str | None) -> str | None:
        return plain_text(value) or None if value is not None else None

    @model_validator(mode="after")
    def reason_fits(self) -> Self:
        allowed = EVENT_REASONS if self.part == "event" else IMAGE_REASONS
        if self.approve:
            if self.reason is not None or self.note is not None:
                raise ValueError("an approval has no reason or note")
        elif self.reason not in allowed:
            raise ValueError("a refusal needs a reason that fits")
        return self


class AdminApprovalResult(ResponseModel):
    owner_emailed: bool


class AdminEventVisibility(RequestModel):
    hidden: bool


class AdminEventVisibilityView(ResponseModel):
    hidden: bool
