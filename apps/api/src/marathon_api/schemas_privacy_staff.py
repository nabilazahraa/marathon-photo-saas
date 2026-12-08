"""P4-004 staff privacy schemas (shared contract: schemas_<module>.py)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from marathon_api.schemas import ResponseModel


class RegistrationEmailChange(BaseModel):
    """The corrected roster email. Validated and normalized like a roster import row."""

    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)


ATTESTATION_VERSION_PATTERN = r"^[A-Za-z0-9._-]{1,64}$"


class FaceSettingsChange(BaseModel):
    """Turn an event's face indexing and selfie search on or off (P4-004 part 2).

    Turning indexing on records the organizer's attestation, so the client sends the
    wording version it showed; it must be the server's current version.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")
    indexing_enabled: bool
    search_enabled: bool
    attestation_version: str | None = Field(default=None, pattern=ATTESTATION_VERSION_PATTERN)


class FaceSettingsView(ResponseModel):
    """An event's face settings, attestation and face-data deadline. No face data."""

    indexing_enabled: bool
    search_enabled: bool
    attested: bool
    attested_at: datetime | None
    attestation_version: str | None
    turned_off_before: bool
    delete_after: datetime | None
    deletion_requested: bool
    deletion_confirmed: bool
    can_turn_on: bool
    current_attestation_version: str


class FaceEnrollmentClearedView(ResponseModel):
    """What clearing a registration's enrolled face did (counts only, no face data)."""

    faces_cleared: int
    searches_stopped: int
