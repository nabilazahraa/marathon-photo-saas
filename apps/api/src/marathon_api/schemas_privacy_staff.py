"""P4-004 staff privacy schemas (shared contract: schemas_<module>.py)."""

from pydantic import BaseModel, ConfigDict, Field


class RegistrationEmailChange(BaseModel):
    """The corrected roster email. Validated and normalized like a roster import row."""

    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
