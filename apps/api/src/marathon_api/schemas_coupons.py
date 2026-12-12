"""P5-013 request and response models for organizer coupons and the runner's coupon check."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from marathon_api.coupons import MAX_SINGLE_USE_CODES, PERCENTS, AppliesTo
from marathon_api.schemas import RequestModel, ResponseModel

CodeStatus = Literal["unused", "reserved", "used"]


class CouponCreate(RequestModel):
    """A shared coupon has one code, typed by the organizer or generated; a single-use
    coupon is a batch of `count` generated codes, each usable once. Every runner uses a
    coupon once. maxUses caps a shared coupon's uses; expiresAt ends it."""

    name: str = Field(min_length=1, max_length=80)
    percent_off: int
    applies_to: AppliesTo
    kind: Literal["shared", "single_use"]
    code: str | None = Field(default=None, max_length=64)
    count: int | None = Field(default=None, ge=1, le=MAX_SINGLE_USE_CODES)
    max_uses: int | None = Field(default=None, ge=1, le=100000)
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _shape(self) -> "CouponCreate":
        if self.percent_off not in PERCENTS:
            raise ValueError("percentOff must be 10, 20, ... or 100")
        if self.kind == "shared" and self.count is not None:
            raise ValueError("count is for single-use coupons")
        if self.kind == "single_use" and (
            self.count is None or self.code is not None or self.max_uses is not None
        ):
            raise ValueError("single-use coupons take count only")
        return self


class CouponUpdate(RequestModel):
    active: bool


class CouponView(ResponseModel):
    id: UUID
    name: str
    percent_off: int
    applies_to: AppliesTo
    kind: Literal["shared", "single_use"]
    # The shared code; single-use codes are listed by the codes route.
    code: str | None
    code_count: int
    max_uses: int | None
    expires_at: datetime | None
    active: bool
    # Orders paid (or later refunded) with the coupon, and unpaid orders holding a use.
    used: int
    reserved: int
    created_at: datetime


class CouponList(ResponseModel):
    coupons: list[CouponView]


class CouponCodeView(ResponseModel):
    code: str
    status: CodeStatus


class CouponCodeList(ResponseModel):
    coupon_id: UUID
    codes: list[CouponCodeView]


class CouponCheck(RequestModel):
    code: str = Field(min_length=1, max_length=64)


class CouponQuote(ResponseModel):
    """What the runner's coupon gives. The order prices it again when it is placed."""

    name: str
    percent_off: int
    applies_to: AppliesTo
