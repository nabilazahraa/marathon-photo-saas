"""P6-069: the "photos ready" emails of one event, and the platform's daily limit."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from marathon_api.schemas import RequestModel, ResponseModel

# off: fotosho has not switched these emails on. daily_limit: today's are used up. not_open:
# runners cannot open the gallery (not published, or hidden). not_approved: the event still
# waits for fotosho's approval, or was refused.
PhotoEmailState = Literal["ready", "off", "daily_limit", "not_open", "not_approved"]


class PhotoEmailStatus(ResponseModel):
    """Counts only: never who. `waiting`, `sending`, `failed`, `unsure` and `left_out` are about
    runners with a photo they can see now; `sent` counts every address told so far."""

    state: PhotoEmailState
    runners: int
    with_photos: int
    waiting: int
    sending: int
    sent: int
    failed: int
    # Handed to a send that never wrote how it ended, so it may or may not have gone out.
    unsure: int
    # How many of `failed` and `unsure` may be tried again.
    can_retry: int
    # Asked for no more of these emails, or two runners share the address.
    left_out: int
    last_sent_at: datetime | None


class PhotoEmailBatchRequest(RequestModel):
    """One batch: runners not told yet, or with `retry` those whose email failed."""

    retry: bool = False


class PhotoEmailBatch(ResponseModel):
    sent: int
    failed: int
    # Nobody is left for this run. When false and nothing stopped it, ask for the next batch.
    finished: bool
    stopped: Literal["off", "daily_limit", "not_open", "not_approved", "trouble"] | None = None


class PhotoEmailStopRequest(RequestModel):
    token: str = Field(min_length=1, max_length=300, pattern=r"^[A-Za-z0-9._-]+$")


class AdminPhotoEmailSettings(ResponseModel):
    daily_limit: int
    used_today: int


class AdminPhotoEmailLimit(RequestModel):
    """0 switches these emails off."""

    daily_limit: int = Field(ge=0, le=20000)
