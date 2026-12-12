"""P5-002 payment provider adapter interface, the free test-mode adapter and the signed
merchant webhook locator.

Every adapter implements PaymentAdapter. Two exist, both moving no money and both selected
only by the MARATHON_PAYMENT_TEST_MODE setting; settings refuse that setting in production
and the adapters refuse to start anywhere else:
- FreeTestModeAdapter (environment=test): an instant pretend provider for automated tests.
- The PayFast simulation (P5-012, development stacks; marathon_api.payfast): PayFast's
  hosted checkout against a pretend PayFast, named on 11 December 2026 as the gateway to
  simulate (tasks/P5-012.yaml). No real PayFast adapter or credentials exist yet, and the
  payment_provider approval for a real provider is still open.

Webhook URLs carry a server-signed locator (schema decision S1) for (organization,
merchant account, endpoint). Its version tag differs from participant credentials, so a
session cookie can never be used as a webhook locator or the reverse.
"""

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from fastapi import FastAPI

from marathon_api.participant import decode, encode
from marathon_api.settings import Settings

PaymentEventKind = Literal[
    "payment.succeeded",
    "payment.failed",
    "payment.cancelled",
    "refund.succeeded",
    "refund.failed",
]
EVENT_KINDS: frozenset[str] = frozenset(
    {
        "payment.succeeded",
        "payment.failed",
        "payment.cancelled",
        "refund.succeeded",
        "refund.failed",
    }
)
# Provider events older or newer than this are rejected (replay window).
WEBHOOK_TOLERANCE_SECONDS = 300
MAX_WEBHOOK_BYTES = 65536
LOCATOR_VERSION = "pw1"


class WebhookRejected(Exception):
    """A webhook that fails verification. Carries no request content."""


@dataclass(frozen=True)
class PaymentStart:
    organization_id: UUID
    event_id: UUID
    order_id: UUID
    # Our payment attempt id, sent to the provider as metadata and echoed in its events.
    payment_attempt_id: UUID
    merchant_account_id: UUID
    provider_merchant_reference: str
    amount_minor: int
    currency: str
    # P5-012: where the provider sends the browser after the payment, and when this payment
    # was first opened (a repeat checkout reopens the same payment). The free adapter
    # ignores them.
    success_url: str = ""
    failure_url: str = ""
    opened_at: datetime | None = None


@dataclass(frozen=True)
class RefundStart:
    organization_id: UUID
    event_id: UUID
    # Our refund id, sent to the provider as metadata and echoed in its refund events.
    refund_id: UUID
    merchant_account_id: UUID
    provider_payment_reference: str
    amount_minor: int
    currency: str
    # P5-012: the merchant account's stored provider reference (the free adapter ignores it).
    provider_merchant_reference: str = ""


@dataclass(frozen=True)
class PaymentInstructions:
    provider_payment_reference: str
    # Where the browser goes to pay. None when the provider has no hosted page (free test
    # mode). A path without a host is a page served by this API (the PayFast simulation).
    payment_url: str | None
    # P5-012: when set, the browser must POST exactly these form fields to payment_url (a
    # gateway whose hosted page is opened by a form post, as PayFast's is).
    payment_fields: dict[str, str] | None = None


@dataclass(frozen=True)
class VerifiedEvent:
    event_reference: str
    kind: PaymentEventKind
    occurred_at: datetime
    provider_payment_reference: str
    provider_merchant_reference: str
    amount_minor: int
    currency: str
    # The payment attempt id the provider echoes from our metadata, if any.
    payment_attempt_id: UUID | None
    # Refund events only: the provider's refund reference and our echoed refund id.
    provider_refund_reference: str | None = None
    refund_id: UUID | None = None


@dataclass(frozen=True)
class ProviderPayment:
    """A payment as the provider records it, for reconciliation."""

    provider_payment_reference: str
    status: Literal["pending", "succeeded", "failed", "cancelled"]
    amount_minor: int
    currency: str


class PaymentAdapter(Protocol):
    provider: str
    # P5-012: seconds a started payment stays payable at the provider. After it (plus a
    # margin for a confirmation on its way) the order is cancelled. None: no time limit.
    payment_window_seconds: int | None

    def start_payment(self, start: PaymentStart) -> PaymentInstructions: ...

    def resume_payment(self, start: PaymentStart) -> PaymentInstructions | None:
        """P5-012: reopen a payment that was started and not finished (same attempt), or
        None when the provider has nothing to reopen."""
        ...

    def request_refund(self, start: RefundStart) -> str: ...

    def verify_webhook(
        self,
        merchant_account_id: UUID,
        headers: dict[str, str],
        body: bytes,
        now: datetime,
        merchant_reference: str | None = None,
    ) -> VerifiedEvent:
        """merchant_reference is the stored provider reference of the merchant account the
        webhook URL names, for providers whose events do not carry one (P5-012)."""
        ...

    def list_payments(self, merchant_account_id: UUID) -> list[ProviderPayment]: ...


def _test_mode_allowed(settings: Settings) -> bool:
    return settings.environment == "test" or (
        settings.environment == "development" and settings.payment_test_mode
    )


@dataclass
class FreeTestModeAdapter:
    """Free test mode: no provider, no money. Signs and verifies its own webhooks with a
    per-merchant key derived from the server locator key, and keeps an in-memory ledger
    standing in for the provider's records."""

    settings: Settings
    provider: str = "test"
    signature_header: str = "marathon-test-signature"
    payment_window_seconds: int | None = None
    ledger: dict[tuple[UUID, str], ProviderPayment] = field(default_factory=dict)
    refunds: dict[tuple[UUID, str], RefundStart] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.settings.environment == "production" or not _test_mode_allowed(self.settings):
            raise RuntimeError("The test payment adapter runs only in test or development")
        key = self.settings.locator_keys[self.settings.locator_active_kid]
        self._root = hmac.digest(
            key.get_secret_value().encode(), b"p5-002|test-payment-adapter", "sha256"
        )

    def _merchant_key(self, merchant_account_id: UUID) -> bytes:
        return hmac.digest(self._root, str(merchant_account_id).encode(), "sha256")

    def start_payment(self, start: PaymentStart) -> PaymentInstructions:
        reference = "tp_" + secrets.token_hex(16)
        self.ledger[(start.merchant_account_id, reference)] = ProviderPayment(
            reference, "pending", start.amount_minor, start.currency
        )
        return PaymentInstructions(reference, None)

    def resume_payment(self, start: PaymentStart) -> PaymentInstructions | None:
        return None

    def request_refund(self, start: RefundStart) -> str:
        reference = "tr_" + secrets.token_hex(16)
        self.refunds[(start.merchant_account_id, reference)] = start
        return reference

    def sign(self, merchant_account_id: UUID, body: bytes, timestamp: int) -> str:
        digest = hmac.digest(
            self._merchant_key(merchant_account_id), f"{timestamp}.".encode() + body, "sha256"
        )
        return f"t={timestamp},v1={digest.hex()}"

    def event(
        self,
        *,
        merchant_account_id: UUID,
        provider_merchant_reference: str,
        provider_payment_reference: str,
        kind: str,
        amount_minor: int,
        currency: str,
        payment_attempt_id: UUID | None = None,
        provider_refund_reference: str | None = None,
        refund_id: UUID | None = None,
        event_reference: str | None = None,
        timestamp: int | None = None,
    ) -> tuple[bytes, dict[str, str]]:
        """Build a signed provider event, as the provider would send it. Used by tests and
        the reconciliation tests to drive the same verification path as a real callback."""
        stamp = int(datetime.now(UTC).timestamp()) if timestamp is None else timestamp
        body = json.dumps(
            {
                "id": event_reference or "evt_" + secrets.token_hex(12),
                "type": kind,
                "created": stamp,
                "data": {
                    "payment_reference": provider_payment_reference,
                    "merchant_reference": provider_merchant_reference,
                    "amount_minor": amount_minor,
                    "currency": currency,
                    "attempt_reference": None
                    if payment_attempt_id is None
                    else str(payment_attempt_id),
                    "refund_reference": provider_refund_reference,
                    "refund_attempt_reference": None if refund_id is None else str(refund_id),
                },
            },
            separators=(",", ":"),
        ).encode()
        statuses: dict[str, Literal["succeeded", "failed", "cancelled"]] = {
            "payment.succeeded": "succeeded",
            "payment.failed": "failed",
            "payment.cancelled": "cancelled",
        }
        status = statuses.get(kind)
        if status is not None:
            self.ledger[(merchant_account_id, provider_payment_reference)] = ProviderPayment(
                provider_payment_reference, status, amount_minor, currency
            )
        return body, {self.signature_header: self.sign(merchant_account_id, body, stamp)}

    def verify_webhook(
        self,
        merchant_account_id: UUID,
        headers: dict[str, str],
        body: bytes,
        now: datetime,
        merchant_reference: str | None = None,
    ) -> VerifiedEvent:
        try:
            parts = dict(
                item.split("=", 1) for item in headers[self.signature_header].split(",", 1)
            )
            timestamp = int(parts["t"])
            supplied = bytes.fromhex(parts["v1"])
        except (KeyError, ValueError):
            raise WebhookRejected from None
        expected = hmac.digest(
            self._merchant_key(merchant_account_id), f"{timestamp}.".encode() + body, "sha256"
        )
        if not hmac.compare_digest(expected, supplied):
            raise WebhookRejected
        if abs(now.timestamp() - timestamp) > WEBHOOK_TOLERANCE_SECONDS:
            raise WebhookRejected
        try:
            payload: Any = json.loads(body)
            data = payload["data"]
            event = VerifiedEvent(
                event_reference=_reference(payload["id"]),
                kind=_kind(payload["type"]),
                occurred_at=datetime.fromtimestamp(timestamp, UTC),
                provider_payment_reference=_reference(data["payment_reference"]),
                provider_merchant_reference=_reference(data["merchant_reference"]),
                amount_minor=_minor(data["amount_minor"]),
                currency=_currency(data["currency"]),
                payment_attempt_id=None
                if data.get("attempt_reference") is None
                else UUID(_reference(data["attempt_reference"])),
                provider_refund_reference=None
                if data.get("refund_reference") is None
                else _reference(data["refund_reference"]),
                refund_id=None
                if data.get("refund_attempt_reference") is None
                else UUID(_reference(data["refund_attempt_reference"])),
            )
            if event.kind.startswith("refund.") and event.provider_refund_reference is None:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise WebhookRejected from None
        return event

    def list_payments(self, merchant_account_id: UUID) -> list[ProviderPayment]:
        return [
            payment
            for (merchant, _), payment in self.ledger.items()
            if merchant == merchant_account_id
        ]


def _reference(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 255 or not value.isprintable():
        raise ValueError
    return value


def _kind(value: object) -> PaymentEventKind:
    if value not in EVENT_KINDS:
        raise ValueError
    return value  # type: ignore[return-value]


def _minor(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError
    return value


def _currency(value: object) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isupper():
        raise ValueError
    return value


def configured_payment_adapter(settings: Settings) -> PaymentAdapter | None:
    """The adapter selected by settings, or None (payments not available). A development
    stack with the test-mode setting runs the PayFast simulation (P5-012); environment=test
    keeps the instant free adapter."""
    if settings.payment_test_mode and _test_mode_allowed(settings):
        if settings.environment == "development":
            from marathon_api.payfast import simulated_payfast_adapter

            return simulated_payfast_adapter(settings)
        return FreeTestModeAdapter(settings)
    return None


def _bind(app: FastAPI, adapter: PaymentAdapter | None) -> None:
    # The PayFast simulation sends its confirmations through this application.
    bind = getattr(adapter, "bind", None)
    if bind is not None:
        bind(app)


def payment_adapter(app: FastAPI, settings: Settings) -> PaymentAdapter | None:
    """The application's adapter, built once from settings."""
    if not hasattr(app.state, "payment_adapter"):
        app.state.payment_adapter = configured_payment_adapter(settings)
        _bind(app, app.state.payment_adapter)
    adapter: PaymentAdapter | None = app.state.payment_adapter
    return adapter


def install_payment_adapter(app: FastAPI, settings: Settings, adapter: PaymentAdapter) -> None:
    """Tests only: use this adapter instead of the one selected by settings."""
    if settings.environment != "test":
        raise RuntimeError("Injected payment adapters are test-only")
    app.state.payment_adapter = adapter
    _bind(app, adapter)


@dataclass(frozen=True)
class MerchantLocator:
    organization_id: UUID
    merchant_account_id: UUID
    endpoint_id: UUID
    secret: bytes


class MerchantLocators:
    """Issue and verify the signed locator in a merchant's webhook URL (S1)."""

    def __init__(self, settings: Settings):
        self.keys = {
            kid: key.get_secret_value().encode() for kid, key in settings.locator_keys.items()
        }
        self.kid = settings.locator_active_kid

    def _sign(self, kid: str, locator: str, secret: str) -> bytes:
        message = "|".join([LOCATOR_VERSION, kid, locator, secret]).encode()
        return hmac.digest(self.keys[kid], message, "sha256")

    def issue(
        self, organization_id: UUID, merchant_account_id: UUID, endpoint_id: UUID
    ) -> tuple[str, bytes]:
        secret = encode(secrets.token_bytes(32))
        locator = encode(
            json.dumps(
                [str(organization_id), str(merchant_account_id), str(endpoint_id)],
                separators=(",", ":"),
            ).encode()
        )
        signature = encode(self._sign(self.kid, locator, secret))
        token = ".".join([LOCATOR_VERSION, self.kid, locator, secret, signature])
        return token, hashlib.sha256(decode(secret)).digest()

    def verify(self, token: str) -> MerchantLocator:
        try:
            if len(token) > 1024:
                raise ValueError
            version, kid, locator, secret, signature = token.split(".")
            if version != LOCATOR_VERSION or kid not in self.keys:
                raise ValueError
            if not hmac.compare_digest(self._sign(kid, locator, secret), decode(signature)):
                raise ValueError
            org, merchant, endpoint = json.loads(decode(locator))
            raw_secret = decode(secret)
            if len(raw_secret) != 32:
                raise ValueError
            return MerchantLocator(UUID(org), UUID(merchant), UUID(endpoint), raw_secret)
        except (ValueError, TypeError, KeyError):
            raise WebhookRejected from None
