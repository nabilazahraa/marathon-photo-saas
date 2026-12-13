"""P5-014 organizer sales insights, the searchable order list and order details.

Amounts are minor units as strings (ExactMinor). Runner email is present only for owners and
admins of the organization; billing members see the runner's name and bib (owner decision,
nabilazahraa, 13 December 2026).
"""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from marathon_api.schemas import ExactMinor, ResponseModel
from marathon_api.schemas_entitlements import RefundView

SalesStatusFilter = Literal["all", "paid", "refunded", "unpaid"]


class SalesRunner(ResponseModel):
    bib_number: str
    display_name: str | None
    # Owners and admins only; null for billing members.
    email: str | None = None


class SalesDay(ResponseModel):
    """One day in the event's time zone with at least one paid order."""

    day: date
    orders: int
    sales_minor: ExactMinor


class SalesCurrencySummary(ResponseModel):
    currency: str
    paid_orders: int
    # What runners paid, after coupon discounts and before refunds.
    sales_minor: ExactMinor
    refunded_minor: ExactMinor
    net_minor: ExactMinor
    discount_minor: ExactMinor
    average_order_minor: ExactMinor
    photos_sold: int
    packages_sold: int
    # List prices of the lines sold, before coupon discounts.
    photo_list_minor: ExactMinor
    package_list_minor: ExactMinor
    days: list[SalesDay]


class SalesCouponSummary(ResponseModel):
    coupon_id: UUID
    name: str
    percent_off: int
    currency: str
    paid_orders: int
    discount_minor: ExactMinor
    sales_minor: ExactMinor


class SalesStatusCount(ResponseModel):
    status: str
    orders: int


class SalesSummary(ResponseModel):
    event_id: UUID
    timezone: str
    date_from: date | None
    date_to: date | None
    currencies: list[SalesCurrencySummary]
    buyers: int
    registered_runners: int
    coupons: list[SalesCouponSummary]
    # Every order placed in the range, by status, including unpaid ones.
    statuses: list[SalesStatusCount]
    # Photos counted for platform usage (billed separately); not limited by the range.
    accepted_photos: int


class SalesOrderRow(ResponseModel):
    id: UUID
    order_reference: str
    status: str
    currency: str
    total_minor: ExactMinor
    refunded_minor: ExactMinor
    discount_minor: ExactMinor
    coupon_name: str | None
    coupon_percent_off: int | None
    created_at: datetime
    paid_at: datetime | None
    photos: int
    packages: int
    runner: SalesRunner


class SalesOrderPage(ResponseModel):
    total: int
    limit: int
    offset: int
    orders: list[SalesOrderRow]


class SalesOrderLine(ResponseModel):
    id: UUID
    product_kind: Literal["single_photo", "all_event_photos"]
    photo_id: UUID | None
    unit_price_minor: ExactMinor
    # A refund for the line was requested, is pending or succeeded.
    refunded: bool


class SalesPayment(ResponseModel):
    """A payment attempt; provider references stay server-side."""

    provider: str
    status: str
    amount_minor: ExactMinor
    captured_minor: ExactMinor
    currency: str
    created_at: datetime


class SalesOrderDetail(SalesOrderRow):
    lines: list[SalesOrderLine]
    payments: list[SalesPayment]
    refunds: list[RefundView]
