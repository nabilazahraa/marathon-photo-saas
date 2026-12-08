"""P5-005 request and response models: platform collection and organizer payouts."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, PlainSerializer, WithJsonSchema

from marathon_api.schemas import ExactMinor, RequestModel, ResponseModel

Currency = str
# Like ExactMinor (sent as a string so browsers keep bigint precision) but may be negative.
SignedMinor = Annotated[
    int,
    PlainSerializer(str, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^-?[0-9]+$"}, mode="serialization"),
]


class EventPaymentsUpdate(RequestModel):
    """Turn selling on or off for an event. Payments are collected in the platform's
    account (owner decision, 8 December 2026); the organizer is owed every sale."""

    enabled: bool
    currency: Currency = Field(default="PKR", pattern=r"^[A-Z]{3}$")


class EventPaymentsView(ResponseModel):
    event_id: UUID
    enabled: bool
    currency: Currency | None
    # Who receives the runner's money. Always the platform in this design.
    collected_by: Literal["platform"] = "platform"
    # False when no payment provider is configured on this stack (checkout is refused).
    provider_ready: bool


class BalanceView(ResponseModel):
    """What the platform owes the organization in one currency: paid sales minus succeeded
    refunds minus recorded payouts. Platform photo fees are invoiced separately (P5-004)."""

    currency: Currency
    sales_minor: ExactMinor
    refunded_minor: ExactMinor
    paid_out_minor: ExactMinor
    # May be negative only if a refund succeeds after a payout.
    balance_minor: SignedMinor
    # Requested or pending refunds: promised back to runners, so not available for payout.
    pending_refund_minor: ExactMinor


class PayoutView(ResponseModel):
    id: UUID
    currency: Currency
    amount_minor: ExactMinor
    paid_on: date
    transfer_reference: str
    created_at: datetime


class OrganizerPayouts(ResponseModel):
    organization_id: UUID
    balances: list[BalanceView]
    payouts: list[PayoutView]


class PayoutCreate(RequestModel):
    """A bank transfer the platform made to the organization. Never account numbers."""

    currency: Currency = Field(pattern=r"^[A-Z]{3}$")
    amount_minor: int = Field(gt=0, le=9_223_372_036_854_775_807)
    paid_on: date
    transfer_reference: str = Field(min_length=1, max_length=120)


class TestPaymentOutcome(RequestModel):
    """Test mode only: how the pretend payment on the test payment page ends."""

    outcome: Literal["succeeded", "cancelled", "failed"]


class TestPaymentResult(ResponseModel):
    # The webhook's own answer: processed, duplicate or rejected.
    status: str
    # The order's state afterwards, so the page says "paid" only when it is.
    order_state: str
