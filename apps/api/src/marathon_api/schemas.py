from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ResponseModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class EventView(ResponseModel):
    id: UUID
    organization_id: UUID
    slug: str
    name: str
    starts_at: datetime | None
    timezone_name: str
    location_label: str | None
    gallery_mode: str
    status: str


class OrganizationView(ResponseModel):
    organization_id: UUID
    organization_name: str
    role: str


class OrganizationList(BaseModel):
    items: list[OrganizationView]


class EventList(ResponseModel):
    items: list[EventView]
    next_cursor: str | None = None


class ParticipantView(ResponseModel):
    event_id: UUID
    registration_id: UUID
    bib_number: str
    has_face_enrollment: bool = False


class ChallengeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    event_id: UUID = Field(alias="eventId")
    bib_number: str = Field(alias="bibNumber", strict=True, min_length=1, pattern=r"^\S(?:.*\S)?$")
    registered_email: str = Field(alias="registeredEmail", min_length=3, max_length=320)


class ConsumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=16, max_length=2048)


# Platform admin (P2-007). Requests reject unknown fields; responses carry no roster,
# photo, order or personal data.
SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"
EMAIL = r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$"


class RequestModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", alias_generator=to_camel, populate_by_name=True, str_strip_whitespace=True
    )


class AdminOrganizationCreate(RequestModel):
    id: UUID
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=63, pattern=SLUG)


class AdminOrganizationView(ResponseModel):
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime


class AdminOrganizationList(ResponseModel):
    items: list[AdminOrganizationView]


class AdminOrganizationStatusChange(RequestModel):
    status: Literal["active", "suspended", "closed"]


class AdminOrganizationStatusView(ResponseModel):
    organization_id: UUID
    status: str


class AdminOwnerInvitation(RequestModel):
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL)

    @property
    def email_normalized(self) -> str:
        return self.email.strip().lower()


class AdminOwnerInvitationView(ResponseModel):
    membership_id: UUID
    organization_id: UUID
    role: Literal["owner"] = "owner"
    status: Literal["invited"] = "invited"


class AdminFeeContract(RequestModel):
    participant_tier_limit: int = Field(gt=0, le=2_147_483_647)
    registered_participant_count: int = Field(ge=0, le=2_147_483_647)
    fixed_fee_minor: int = Field(ge=0, le=9_223_372_036_854_775_807)
    included_unique_photo_count: int = Field(ge=0, le=2_147_483_647)
    per_extra_photo_minor: int = Field(ge=0, le=9_223_372_036_854_775_807)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class AdminFeeContractView(ResponseModel):
    fee_contract_id: UUID
    organization_id: UUID
    event_id: UUID
    status: Literal["draft"] = "draft"
