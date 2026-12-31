"""P6-039: explicit metadata-only platform oversight payloads."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from marathon_api.schemas import RequestModel, ResponseModel, ReviewStatus, _check_timezone

EventStatus = Literal["draft", "published", "archived"]
OrganizationStatus = Literal["pending", "active", "suspended", "closed"]


class AdminMoney(ResponseModel):
    currency: str
    sales_minor: str
    refunded_minor: str
    pending_refund_minor: str
    paid_out_minor: str
    balance_minor: str


class AdminOverview(ResponseModel):
    organizations: int
    events: int
    live_events: int
    draft_events: int
    archived_events: int
    staff: int
    registrations: int
    photos: int
    published_photos: int
    processing_jobs: int
    failed_jobs: int
    orders: int
    test_orders: int
    money: list[AdminMoney]


class AdminEventRow(ResponseModel):
    id: UUID
    organization_id: UUID
    organization_name: str
    organization_status: OrganizationStatus
    name: str
    slug: str
    status: EventStatus
    starts_at: datetime | None
    timezone_name: str
    location_label: str | None
    gallery_mode: Literal["free", "paid", "prepaid"]
    created_at: datetime
    # P6-067: fotosho's check of the event, and whether an admin has hidden it.
    listing_status: ReviewStatus = "none"
    hidden: bool = False


class AdminEventPage(ResponseModel):
    items: list[AdminEventRow]
    next_cursor: UUID | None


class AdminRace(ResponseModel):
    id: UUID
    name: str
    code: str
    distance_m: int | None
    sort_order: int
    status: str


class AdminCheckpoint(ResponseModel):
    id: UUID
    race_id: UUID
    name: str
    distance_m: int | None
    sort_order: int
    status: str


class AdminProduct(ResponseModel):
    id: UUID
    kind: str
    price_minor: str
    currency: str
    active: bool


class AdminEventDetail(AdminEventRow):
    published_at: datetime | None
    brand_primary_color: str | None
    version: str
    payments_enabled: bool
    face_indexing_enabled: bool
    face_search_enabled: bool
    face_retention_until: datetime | None
    races: list[AdminRace]
    checkpoints: list[AdminCheckpoint]
    products: list[AdminProduct]


class AdminEventDetails(ResponseModel):
    event: AdminEventDetail
    overview: AdminOverview


class AdminEventEdit(RequestModel):
    expected_version: str = Field(pattern=r"^[a-f0-9]{32}$")
    name: str = Field(min_length=1, max_length=200)
    starts_at: AwareDatetime | None
    timezone_name: str = Field(max_length=100)
    location_label: str | None = Field(max_length=200)

    _tz = field_validator("timezone_name")(_check_timezone)

    @field_validator("name")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name is required")
        return value.strip()


class AdminStaffRow(ResponseModel):
    id: UUID
    display_name: str | None
    role: str
    status: str
    user_status: str
    created_at: datetime


class AdminStaffPage(ResponseModel):
    items: list[AdminStaffRow]
    next_cursor: UUID | None


class AdminActivityRow(ResponseModel):
    id: UUID
    organization_id: UUID | None
    event_id: UUID | None
    action: str
    resource_type: str
    resource_id: UUID | None
    occurred_at: datetime


class AdminActivityPage(ResponseModel):
    items: list[AdminActivityRow]
    next_cursor: str | None
