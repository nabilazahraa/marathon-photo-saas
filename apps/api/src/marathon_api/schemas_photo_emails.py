"""P6-069: the "photos ready" emails of one event, and the platform's daily limit."""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field

from marathon_api.schemas import RequestModel, ResponseModel

# off: fotosho has not switched these emails on. daily_limit: today's are used up. not_open:
# runners cannot open the gallery (not published, or hidden). not_approved: the event still
# waits for fotosho's approval, or was refused.
PhotoEmailState = Literal["ready", "off", "daily_limit", "not_open", "not_approved"]


class PhotoEmailCounts(ResponseModel):
    """Runners with a photo they can see now. Numbers only: never who."""

    # When they were counted. A yes to trying again is for what had failed by then.
    as_of: datetime
    with_photos: int
    # Not told yet.
    waiting: int
    sending: int
    failed: int
    # Handed to a send and nobody knows how it ended, so it may or may not have gone out.
    unsure: int
    # How many of `failed` and `unsure` may be tried again.
    can_retry: int
    # Asked for no more of these emails, or two runners share the address.
    left_out: int


class PhotoEmailStatus(ResponseModel):
    state: PhotoEmailState
    # Every address of the event told so far.
    sent: int
    last_sent_at: datetime | None
    # How many of `waiting` and `can_retry` today's emails still allow.
    left_today: int
    # Only in the states ready and daily_limit: counting reads every photo of the event.
    counts: PhotoEmailCounts | None


class PhotoEmailBatchRequest(RequestModel):
    """One batch: runners not told yet, or with `retry_before` the `failed` and `unsure` ones."""

    # Nobody else once this many runners of the event were told: `sent` and `sending` in the
    # status, and the number the organizer was asked about. Runners whose photos came later wait
    # for another yes.
    up_to: int = Field(ge=1, le=1_000_000)
    # `as_of` of the counts the organizer saw. An email that fails again after it waits too.
    retry_before: AwareDatetime | None = None


class PhotoEmailBatch(ResponseModel):
    """`sent`, `failed` and `unsure` are this batch's own."""

    sent: int
    failed: int
    unsure: int
    # Every address of the event told so far, which makes up for an answer that got lost.
    told: int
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
