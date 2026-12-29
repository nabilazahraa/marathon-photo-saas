"""P5-003 request and response models: entitlements, downloads, organizer sales, refunds."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from marathon_api.schemas import ExactMinor, RequestModel, ResponseModel

AccessKind = Literal["photo", "event_all"]
GrantReason = Literal["purchase", "free_event", "manual"]
RefundStatus = Literal["requested", "pending", "succeeded", "failed"]


class EntitlementView(ResponseModel):
    id: UUID
    access_kind: AccessKind
    photo_id: UUID | None
    grant_reason: GrantReason
    valid_until: datetime | None


class EntitlementList(ResponseModel):
    """The runner's live entitlements. Downloads work only while the gallery is open
    (owner decision, 7 December 2026: downloads last until the gallery closes).
    packagePhotoIds: photos the bought all-photos package still covers although the gallery
    does not show them now, such as while matches are re-checked (P6-054)."""

    gallery_open: bool
    entitlements: list[EntitlementView]
    package_photo_ids: list[UUID] = Field(default_factory=list)


class DownloadLink(ResponseModel):
    """A short-lived signed link to the clean original. Never logged or stored."""

    url: str
    expires_at: datetime


class RefundCreate(RequestModel):
    """Refund the listed order lines, or every not yet refunded line when omitted."""

    order_item_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)


class RefundView(ResponseModel):
    id: UUID
    order_id: UUID
    status: RefundStatus
    amount_minor: ExactMinor
    currency: str
    order_item_ids: list[UUID]
    created_at: datetime


class SalesLineView(ResponseModel):
    id: UUID
    product_kind: Literal["single_photo", "all_event_photos"]
    unit_price_minor: ExactMinor
    # Covered by a requested, pending or succeeded refund.
    refunded: bool


class SalesOrderView(ResponseModel):
    id: UUID
    order_reference: str
    bib_number: str
    status: str
    currency: str
    total_minor: ExactMinor
    refunded_minor: ExactMinor
    item_count: int
    created_at: datetime
    paid_at: datetime | None
    refunds: list[RefundView]
    lines: list[SalesLineView]
    # P5-013: the coupon the order used and its discount; totalMinor is what was paid. A
    # coupon order is refunded in full only.
    coupon_name: str | None = None
    coupon_percent_off: int | None = None
    discount_minor: ExactMinor = 0


class SalesTotal(ResponseModel):
    currency: str
    paid_orders: int
    gross_minor: ExactMinor
    refunded_minor: ExactMinor
    net_minor: ExactMinor


class PlatformUsage(ResponseModel):
    """Photos the platform counts for this event (accepted originals). Reported apart from
    the organizer's sales; invoicing is P5-004."""

    accepted_photos: int


class EventSales(ResponseModel):
    event_id: UUID
    # Totals cover every paid or refunded order; the list holds the most recent 500.
    totals: list[SalesTotal]
    orders: list[SalesOrderView]
    orders_truncated: bool
    platform_usage: PlatformUsage
