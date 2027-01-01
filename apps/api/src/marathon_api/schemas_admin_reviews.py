"""P6-067: the approval queue, its decisions and hiding an event."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from marathon_api.event_reviews import ReviewPartName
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


class ApprovalVersions(RequestModel):
    """The version the admin saw of each part this decision is about."""

    event: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    logo: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")
    cover: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")

    def parts(self) -> dict[ReviewPartName, str]:
        named: dict[ReviewPartName, str | None] = {
            "event": self.event,
            "logo": self.logo,
            "cover": self.cover,
        }
        return {part: version for part, version in named.items() if version is not None}


class AdminApprovalDecision(RequestModel):
    """Approves every part named together, or refuses exactly one for a reason."""

    versions: ApprovalVersions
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

    # Before the length limit, so that a line break sent as two characters counts as one.
    @field_validator("note", mode="before")
    @classmethod
    def note_text(cls, value: object) -> object:
        return plain_text(value) or None if isinstance(value, str) else value

    @model_validator(mode="after")
    def fits_its_parts(self) -> Self:
        parts = self.versions.parts()
        if self.approve:
            if not parts or self.reason is not None or self.note is not None:
                raise ValueError("an approval names its parts and has no reason or note")
            return self
        if len(parts) != 1:
            raise ValueError("a refusal is about one part")
        if self.reason not in (EVENT_REASONS if "event" in parts else IMAGE_REASONS):
            raise ValueError("a refusal needs a reason that fits")
        return self


class AdminApprovalResult(ResponseModel):
    owner_emailed: bool


class AdminEventVisibility(RequestModel):
    hidden: bool


class AdminEventVisibilityView(ResponseModel):
    hidden: bool
