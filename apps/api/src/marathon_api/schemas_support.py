"""P6-063 request body of the help message form."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

SupportTopic = Literal["photos", "sign_in", "payment", "privacy", "other"]

# One plain ASCII address. It becomes the Reply-To header, so nothing that could make a
# second address, a display name or a comment is accepted.
EMAIL_PATTERN = r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"


def _printable(value: str) -> bool:
    return all(c.isprintable() for c in value)


class SupportMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)
    email: str = Field(min_length=6, max_length=254, pattern=EMAIL_PATTERN)
    topic: SupportTopic
    message: str = Field(min_length=1, max_length=4000)
    event_id: UUID | None = Field(default=None, alias="eventId")
    event_name: str | None = Field(default=None, alias="eventName", max_length=200)
    bib_number: str | None = Field(default=None, alias="bibNumber", max_length=64)
    order_reference: str | None = Field(default=None, alias="orderReference", max_length=64)

    @field_validator("event_name", "bib_number", "order_reference")
    @classmethod
    def single_line(cls, value: str | None) -> str | None:
        """These are printed as one labelled line each; a line break could fake another."""
        if value is not None and not _printable(value):
            raise ValueError("must be one line of printable text")
        return value or None

    @field_validator("message")
    @classmethod
    def plain_text(cls, value: str) -> str:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        kept = "".join(c for c in value if c in "\n\t" or c.isprintable()).strip()
        if not kept:
            raise ValueError("must contain text")
        return kept
