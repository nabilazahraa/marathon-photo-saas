from datetime import datetime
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
