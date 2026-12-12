"""P5-001 request and response models for participant orders and event gallery mode."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import UUID4, Field

from marathon_api.schemas import ExactMinor, RequestModel, ResponseModel

GalleryMode = Literal["free", "prepaid", "paid"]
ProductKind = Literal["single_photo", "all_event_photos"]
# Order states shown to participants. "awaiting_payment" is a pending order whose checkout
# has started; the rest are the order's own status.
OrderState = Literal[
    "pending",
    "awaiting_payment",
    "paid",
    "failed",
    "cancelled",
    "refunded",
    "partially_refunded",
]
MAX_ORDER_ITEMS = 100


class SinglePhotoItem(RequestModel):
    product_kind: Literal["single_photo"]
    photo_id: UUID


class AllEventPhotosItem(RequestModel):
    product_kind: Literal["all_event_photos"]


OrderItemInput = Annotated[
    SinglePhotoItem | AllEventPhotosItem, Field(discriminator="product_kind")
]


class OrderCreate(RequestModel):
    """Client-chosen UUIDv4 order id (P0-007 S3) and the items to buy. An exact retry with
    the same id returns the same order; a changed or foreign retry is a conflict. Prices
    come from the organizer's active prices, never the client."""

    order_id: UUID4
    items: list[OrderItemInput] = Field(min_length=1, max_length=MAX_ORDER_ITEMS)
    # P5-013: an organizer's coupon code (case-insensitive). The discount is worked out
    # here from the coupon and the order's lines; a 100% coupon unlocks the photos at once.
    coupon_code: str | None = Field(default=None, min_length=1, max_length=64)


class GalleryModeUpdate(RequestModel):
    mode: GalleryMode


class GalleryModeView(ResponseModel):
    event_id: UUID
    mode: GalleryMode


class CatalogPrice(ResponseModel):
    product_kind: ProductKind
    currency: str
    price_minor: ExactMinor


class OrderItemView(ResponseModel):
    id: UUID
    product_kind: ProductKind
    photo_id: UUID | None
    unit_price_minor: ExactMinor
    currency: str


class OrderCoupon(ResponseModel):
    """P5-013: the coupon an order used. The code is not repeated."""

    name: str
    percent_off: int


class OrderView(ResponseModel):
    id: UUID
    order_reference: str
    state: OrderState
    currency: str
    # What the runner pays: the line total minus any coupon discount.
    total_minor: ExactMinor
    created_at: datetime
    paid_at: datetime | None
    items: list[OrderItemView]
    # P5-013: the line total before the coupon, and the coupon's discount.
    subtotal_minor: ExactMinor = 0
    discount_minor: ExactMinor = 0
    coupon: OrderCoupon | None = None


class OrderList(ResponseModel):
    """What the purchase page needs: the event's mode, its prices and the runner's orders."""

    gallery_mode: GalleryMode
    payments_ready: bool
    owns_all_event_photos: bool
    prices: list[CatalogPrice]
    orders: list[OrderView]


class OrderCreated(ResponseModel):
    """Paid mode returns the new (or replayed) order. Free mode grants event access and
    returns no order. owned_photo_overlap flags single photos the runner already owns that
    an all-event package also covers. superseded_order_ids lists the runner's earlier
    unpaid orders (checkout never started) that shared an item and were cancelled whole."""

    gallery_mode: GalleryMode
    order: OrderView | None
    access_granted: bool
    owned_photo_overlap: list[UUID]
    superseded_order_ids: list[UUID] = []


class CheckoutView(ResponseModel):
    """Checkout state. Starting checkout opens the provider payment (P5-002)."""

    order_id: UUID
    state: OrderState
    # Where to pay, when the provider has a hosted page; None with the free test adapter.
    # A path without a host is a page of this API (the PayFast simulation, P5-012).
    payment_url: str | None = None
    # P5-012: when set, the browser must POST exactly these fields to payment_url. Both are
    # returned again while the order awaits payment, so an unfinished payment can be reopened.
    payment_fields: dict[str, str] | None = None
