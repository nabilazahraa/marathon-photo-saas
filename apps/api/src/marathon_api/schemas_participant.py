"""P4-001 request and response bodies for participant email one-time-code sign-in."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from marathon_api.schemas import ResponseModel


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    event_id: UUID = Field(alias="eventId")
    # P4-010: sign-in is by email only. Still accepted so a web build from before the
    # change keeps working during a release; the value is ignored.
    bib_number: str | None = Field(default=None, alias="bibNumber", max_length=64, deprecated=True)
    registered_email: str = Field(alias="registeredEmail", min_length=3, max_length=320)


class ChallengeHandleView(ResponseModel):
    """Returned whether or not a registration matched."""

    challenge: str
    message: str


class CodeConsumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge: str = Field(min_length=16, max_length=512)
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")
