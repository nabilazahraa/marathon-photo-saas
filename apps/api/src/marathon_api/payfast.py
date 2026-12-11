"""P5-012 PayFast (Pakistan) hosted checkout: the adapter and a pretend PayFast.

Decision in the active conversation, 11 December 2026 (tasks/P5-012.yaml): the payment
simulation follows PayFast. That names what to simulate; it is not the payment_provider
approval a real integration needs. No real PayFast account, address or credential is used
here and no money moves. The
simulation runs only where the free test adapter may run (environment=test, or a development
stack with MARATHON_PAYMENT_TEST_MODE) and refuses to start anywhere else.

The protocol below is PayFast's hosted checkout as public integration libraries describe
its Merchant Integration Guide v2.3. It has not been checked against PayFast's own
documents; confirm every name and rule with the merchant guide before a real integration.
1. Server to PayFast: GetAccessToken with MERCHANT_ID, SECURED_KEY, BASKET_ID, TXNAMT and
   CURRENCY_CODE answers an ACCESS_TOKEN for that basket and amount.
2. Browser to PayFast: a form POST to PostTransaction with the token, the amount, the
   basket and the merchant's SUCCESS_URL and FAILURE_URL opens PayFast's payment page.
3. PayFast sends the browser back to SUCCESS_URL or FAILURE_URL and notifies the merchant
   with err_code ("000" is paid), transaction_id, basket_id and
   validation_hash = SHA256("basket_id|secured_key|merchant_id|err_code").

What the hash does not cover, and how this adapter answers it:
- No amount: the token is issued for one basket and amount, and the reported amount is
  still compared with the stored attempt by the webhook.
- No time: a notification can be repeated for ever, so it is applied once per
  (transaction, err_code) and an attempt changes state once.
- No merchant reference in the notification: the webhook passes the stored reference of the
  merchant account its URL names; the hash proves the sender holds that account's key.

Our basket is the payment attempt id, so every checkout has its own basket. Refunds and a
payment listing are not part of the hosted-checkout protocol in the public material; the
refund notification here is the simulation's own format.

PayFastSimulator is the pretend PayFast: it issues tokens, serves the payment page
(marathon_api.payfast_simulator_routes) and sends its notifications through the same
verified webhook path a real provider uses. It keeps no database records: a payment's
details travel in its signed token, and what it remembers (decisions, its payment list,
the next-refund switch) lives in memory and is lost when the API restarts.
"""

import hashlib
import heapq
import hmac
import itertools
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from urllib.parse import parse_qsl, urlencode
from uuid import UUID

from fastapi import FastAPI

from marathon_api.errors import unavailable
from marathon_api.participant import decode, encode
from marathon_api.payments import (
    PaymentInstructions,
    PaymentStart,
    ProviderPayment,
    RefundStart,
    VerifiedEvent,
    WebhookRejected,
    _test_mode_allowed,
)
from marathon_api.settings import Settings

log = logging.getLogger("marathon.payments")

SUCCESS_CODE = "000"
# A started payment can be paid for this long (decision of 11 December 2026, P5-012).
PAYMENT_WINDOW_SECONDS = 900
SIMULATOR_PREFIX = "/v1/payment-simulator"
POST_TRANSACTION_PATH = "/Ecommerce/api/Transaction/PostTransaction"
MAX_FORM_FIELDS = 64
TOKEN_VERSION = "pfs1"
MAX_REMEMBERED = 2000
# Deliveries waiting at once, for the whole simulation. Each decision holds at most one.
MAX_SCHEDULED = 256
_AMOUNT = re.compile(r"(0|[1-9][0-9]{0,12})(?:\.([0-9]{1,2}))?")

Outcome = Literal["paid", "declined", "cancelled"]
Scenario = Literal["normal", "late", "twice", "held", "wrong_amount"]
# The simulation's own codes; only "000" (paid) is PayFast's.
OUTCOMES: dict[str, tuple[str, str, Literal["succeeded", "failed", "cancelled"]]] = {
    "paid": (SUCCESS_CODE, "Success", "succeeded"),
    "declined": ("301", "Simulation: the payment was declined", "failed"),
    "cancelled": ("302", "Simulation: the customer cancelled", "cancelled"),
}
SCENARIOS: frozenset[str] = frozenset({"normal", "late", "twice", "held", "wrong_amount"})
CANCELLED_CODE = "302"
REFUND_DECLINED_CODE = "303"


def validation_hash(reference: str, secured_key: str, merchant_id: str, err_code: str) -> str:
    return hashlib.sha256(
        "|".join([reference, secured_key, merchant_id, err_code]).encode()
    ).hexdigest()


def amount_text(minor: int) -> str:
    """Minor units as PayFast's decimal amount (two decimal places, as for PKR)."""
    if minor < 0:
        raise ValueError
    return f"{minor // 100}.{minor % 100:02d}"


def amount_minor(value: str) -> int:
    match = _AMOUNT.fullmatch(value)
    if match is None:
        raise ValueError
    return int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))


def form_fields(body: bytes) -> dict[str, str]:
    """A form-encoded body as fields with lower-case names. Raises ValueError on a
    malformed body, too many fields or a repeated name."""
    pairs = parse_qsl(
        body.decode("utf-8"),
        keep_blank_values=True,
        strict_parsing=bool(body),
        max_num_fields=MAX_FORM_FIELDS,
    )
    fields: dict[str, str] = {}
    for key, value in pairs:
        name = key.lower()
        if name in fields:
            raise ValueError
        fields[name] = value
    return fields


def _text(value: str, limit: int = 200) -> str:
    if not 1 <= len(value) <= limit or not value.isprintable():
        raise ValueError
    return value


def _currency(value: str) -> str:
    if len(value) != 3 or not value.isascii() or not value.isupper():
        raise ValueError
    return value


def _attempt_id(basket: str) -> UUID | None:
    """Our payment attempt id when the basket is one in its canonical form."""
    try:
        found = UUID(basket)
    except ValueError:
        return None
    return found if str(found) == basket else None


@dataclass(frozen=True)
class MerchantCredentials:
    merchant_id: str
    secured_key: str
    merchant_name: str


class PayFastService(Protocol):
    """PayFast as the adapter uses it. Only the simulation implements it now."""

    post_transaction_url: str

    def credentials(
        self, merchant_account_id: UUID, merchant_reference: str
    ) -> MerchantCredentials: ...

    def get_access_token(self, form: dict[str, str], start: PaymentStart) -> dict[str, Any]: ...

    def request_refund(self, start: RefundStart) -> str: ...

    def list_payments(self, merchant_account_id: UUID) -> list[ProviderPayment]: ...

    def bind(self, app: FastAPI, adapter: "PayFastAdapter") -> None: ...


@dataclass
class PayFastAdapter:
    """PayFast hosted checkout behind the PaymentAdapter interface."""

    service: PayFastService
    provider: str = "payfast"
    payment_window_seconds: int | None = PAYMENT_WINDOW_SECONDS

    def _instructions(self, start: PaymentStart) -> PaymentInstructions:
        credentials = self.service.credentials(
            start.merchant_account_id, start.provider_merchant_reference
        )
        basket = str(start.payment_attempt_id)
        amount = amount_text(start.amount_minor)
        answer = self.service.get_access_token(
            {
                "MERCHANT_ID": credentials.merchant_id,
                "SECURED_KEY": credentials.secured_key,
                "BASKET_ID": basket,
                "TXNAMT": amount,
                "CURRENCY_CODE": start.currency,
            },
            start,
        )
        token = answer.get("ACCESS_TOKEN")
        if not isinstance(token, str) or not token:
            raise RuntimeError("PayFast issued no access token")
        opened = start.opened_at or datetime.now(UTC)
        return PaymentInstructions(
            basket,
            self.service.post_transaction_url,
            {
                "MERCHANT_ID": credentials.merchant_id,
                "MERCHANT_NAME": credentials.merchant_name,
                "TOKEN": token,
                "PROCCODE": "00",
                "TXNAMT": amount,
                # PayFast asks for the customer's mobile number and email address. Sending a
                # runner's details to a provider is a decision for the real integration; the
                # simulation sends none.
                "CUSTOMER_MOBILE_NO": "",
                "CUSTOMER_EMAIL_ADDRESS": "",
                # "A random string value" in the guide, not a cryptographic signature.
                "SIGNATURE": secrets.token_hex(16),
                "VERSION": "MARATHON-PHOTO-1",
                "TXNDESC": "Marathon Photo order",
                "SUCCESS_URL": start.success_url,
                "FAILURE_URL": start.failure_url,
                "BASKET_ID": basket,
                "ORDER_DATE": opened.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "CURRENCY_CODE": start.currency,
                "TRAN_TYPE": "ECOMM_PURCHASE",
            },
        )

    def start_payment(self, start: PaymentStart) -> PaymentInstructions:
        return self._instructions(start)

    def resume_payment(self, start: PaymentStart) -> PaymentInstructions | None:
        # A new token for the same basket; the payment page closes when the window that
        # began at opened_at ends.
        return self._instructions(start)

    def request_refund(self, start: RefundStart) -> str:
        return self.service.request_refund(start)

    def verify_webhook(
        self,
        merchant_account_id: UUID,
        headers: dict[str, str],
        body: bytes,
        now: datetime,
        merchant_reference: str | None = None,
    ) -> VerifiedEvent:
        if merchant_reference is None:
            raise WebhookRejected
        credentials = self.service.credentials(merchant_account_id, merchant_reference)
        try:
            fields = form_fields(body)
            err_code = _text(fields["err_code"], 16)
            supplied = fields["validation_hash"].lower()
            refund = "refund_reference" in fields
            subject = _text(fields["refund_reference"] if refund else fields["basket_id"])
        except (KeyError, ValueError):
            raise WebhookRejected from None
        expected = validation_hash(
            subject, credentials.secured_key, credentials.merchant_id, err_code
        )
        if not hmac.compare_digest(expected.encode(), supplied.encode()):
            raise WebhookRejected
        paid = err_code == SUCCESS_CODE
        # The simulation's cancel code. PayFast's own codes for a cancel are not in the
        # public material; check them in the merchant guide.
        payment_kind: Literal["payment.succeeded", "payment.failed", "payment.cancelled"] = (
            "payment.succeeded"
            if paid
            else "payment.cancelled"
            if err_code == CANCELLED_CODE
            else "payment.failed"
        )
        try:
            basket = _text(fields["basket_id"])
            attempt = _attempt_id(basket)
            if refund:
                return VerifiedEvent(
                    event_reference=f"{subject}:{err_code}",
                    kind="refund.succeeded" if paid else "refund.failed",
                    occurred_at=now,
                    provider_payment_reference=basket,
                    provider_merchant_reference=merchant_reference,
                    amount_minor=amount_minor(fields["refund_amount"]),
                    currency=_currency(fields["transaction_currency"]),
                    payment_attempt_id=attempt,
                    provider_refund_reference=subject,
                    refund_id=UUID(fields["refund_request_id"]),
                )
            if attempt is None:
                raise ValueError
            transaction = _text(fields["transaction_id"], 64)
            return VerifiedEvent(
                event_reference=f"{transaction}:{err_code}",
                kind=payment_kind,
                occurred_at=now,
                provider_payment_reference=basket,
                provider_merchant_reference=merchant_reference,
                amount_minor=amount_minor(fields["transaction_amount"]),
                currency=_currency(fields["transaction_currency"]),
                payment_attempt_id=attempt,
            )
        except (KeyError, ValueError):
            raise WebhookRejected from None

    def list_payments(self, merchant_account_id: UUID) -> list[ProviderPayment]:
        return self.service.list_payments(merchant_account_id)

    def bind(self, app: FastAPI) -> None:
        self.service.bind(app, self)


# ---------------------------------------------------------------------------------------
# The pretend PayFast


Refusal = Literal["invalid", "expired", "decided", "busy"]


class SimulatorRefused(Exception):
    """A request the pretend PayFast refuses. Carries no request content."""

    def __init__(self, reason: Refusal):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SimulatedPayment:
    """What a verified payment token says."""

    organization_id: UUID
    merchant_account_id: UUID
    merchant_id: str
    basket_id: str
    amount: str
    currency: str
    success_url: str
    failure_url: str
    expires_at: int


class Scheduler:
    """The simulation's deliveries, run one at a time in time order by a single daemon
    thread, from a bounded queue: a burst of decisions cannot start threads or crowd out
    other runners' confirmations. A full queue refuses with SimulatorRefused("busy")."""

    def __init__(self, limit: int = MAX_SCHEDULED) -> None:
        self._limit = limit
        self._queue: list[tuple[float, int, Callable[[], None]]] = []
        self._order = itertools.count()
        self._ready = threading.Condition()
        self._thread: threading.Thread | None = None

    def __call__(self, delay: float, run: Callable[[], None]) -> None:
        with self._ready:
            if len(self._queue) >= self._limit:
                raise SimulatorRefused("busy")
            # Started before anything is queued: a thread that cannot start queues nothing.
            if self._thread is None or not self._thread.is_alive():
                thread = threading.Thread(target=self._work, name="payfast-simulator", daemon=True)
                thread.start()
                self._thread = thread
            heapq.heappush(self._queue, (time.monotonic() + delay, next(self._order), run))
            self._ready.notify()

    def _next(self) -> Callable[[], None]:
        with self._ready:
            while True:
                if not self._queue:
                    self._ready.wait()
                    continue
                due = self._queue[0][0] - time.monotonic()
                if due <= 0:
                    return heapq.heappop(self._queue)[2]
                self._ready.wait(due)

    def _work(self) -> None:
        while True:
            run = self._next()
            try:
                run()
            except Exception:
                log.warning("payment simulation: a scheduled delivery failed")


Send = Callable[[UUID, UUID, bytes], None]
Key = tuple[UUID, str]


@dataclass
class PayFastSimulator:
    settings: Settings
    post_transaction_url: str = SIMULATOR_PREFIX + POST_TRANSACTION_PATH
    # Seconds between the tester's choice and the notification reaching the shop.
    confirmation_delay: float = 3.0
    late_delay: float = 30.0
    refund_delay: float = 5.0
    retry_delay: float = 2.0
    schedule: Callable[[float, Callable[[], None]], None] = field(default_factory=Scheduler)
    ledger: dict[Key, ProviderPayment] = field(default_factory=dict)
    # The notification each decided payment sent, to send again on request. A payment is
    # decided once.
    decided: dict[Key, dict[str, str]] = field(default_factory=dict)
    # Payments with a notification on its way (scheduled or being retried): at most one.
    in_flight: set[Key] = field(default_factory=set)
    decline_next_refund: bool = False

    def __post_init__(self) -> None:
        if self.settings.environment == "production" or not _test_mode_allowed(self.settings):
            raise RuntimeError("The payment simulation runs only in test or development")
        key = self.settings.locator_keys[self.settings.locator_active_kid]
        self._root = hmac.digest(
            key.get_secret_value().encode(), b"p5-012|payfast-simulator", "sha256"
        )
        self._send: Send | None = None
        self._lock = threading.Lock()

    def bind(self, app: FastAPI, adapter: PayFastAdapter) -> None:
        def send(organization_id: UUID, merchant_account_id: UUID, body: bytes) -> None:
            from marathon_api.payment_webhook_routes import deliver_in_process

            deliver_in_process(
                app.state.context, adapter, organization_id, merchant_account_id, {}, body
            )

        self._send = send

    def credentials(
        self, merchant_account_id: UUID, merchant_reference: str
    ) -> MerchantCredentials:
        key = hmac.digest(self._root, f"key|{merchant_account_id}".encode(), "sha256").hex()
        return MerchantCredentials(merchant_reference, key, "Marathon Photo")

    # -- tokens ---------------------------------------------------------------------

    def _sign(self, payload: str) -> bytes:
        return hmac.digest(self._root, f"{TOKEN_VERSION}|{payload}".encode(), "sha256")

    def _token(self, payment: SimulatedPayment) -> str:
        payload = encode(
            json.dumps(
                [
                    str(payment.organization_id),
                    str(payment.merchant_account_id),
                    payment.merchant_id,
                    payment.basket_id,
                    payment.amount,
                    payment.currency,
                    payment.success_url,
                    payment.failure_url,
                    payment.expires_at,
                ],
                separators=(",", ":"),
            ).encode()
        )
        return ".".join([TOKEN_VERSION, payload, encode(self._sign(payload))])

    def read_token(self, token: str, now: datetime) -> SimulatedPayment:
        try:
            if len(token) > 4096:
                raise ValueError
            version, payload, signature = token.split(".")
            if version != TOKEN_VERSION or not hmac.compare_digest(
                self._sign(payload), decode(signature)
            ):
                raise ValueError
            org, merchant, merchant_id, basket, amount, currency, good, bad, expires = json.loads(
                decode(payload)
            )
            payment = SimulatedPayment(
                UUID(org), UUID(merchant), merchant_id, basket, amount, currency, good, bad, expires
            )
        except (ValueError, TypeError, KeyError):
            raise SimulatorRefused("invalid") from None
        if now.timestamp() >= payment.expires_at:
            raise SimulatorRefused("expired")
        return payment

    # -- PayFast's server API ---------------------------------------------------------

    def get_access_token(self, form: dict[str, str], start: PaymentStart) -> dict[str, Any]:
        credentials = self.credentials(start.merchant_account_id, start.provider_merchant_reference)
        if form.get("MERCHANT_ID") != credentials.merchant_id or not hmac.compare_digest(
            form.get("SECURED_KEY", "").encode(), credentials.secured_key.encode()
        ):
            return {}
        opened = start.opened_at or datetime.now(UTC)
        payment = SimulatedPayment(
            start.organization_id,
            start.merchant_account_id,
            credentials.merchant_id,
            form["BASKET_ID"],
            form["TXNAMT"],
            form["CURRENCY_CODE"],
            start.success_url,
            start.failure_url,
            int(opened.timestamp()) + PAYMENT_WINDOW_SECONDS,
        )
        with self._lock:
            self.ledger.setdefault(
                (payment.merchant_account_id, payment.basket_id),
                ProviderPayment(payment.basket_id, "pending", start.amount_minor, start.currency),
            )
            self._trim(self.ledger)
        return {"ACCESS_TOKEN": self._token(payment)}

    def request_refund(self, start: RefundStart) -> str:
        reference = "SIMR" + secrets.token_hex(8).upper()
        with self._lock:
            declined, self.decline_next_refund = self.decline_next_refund, False
        code = REFUND_DECLINED_CODE if declined else SUCCESS_CODE
        credentials = self.credentials(start.merchant_account_id, start.provider_merchant_reference)
        notice = {
            "refund_reference": reference,
            "refund_request_id": str(start.refund_id),
            "basket_id": start.provider_payment_reference,
            "err_code": code,
            "err_msg": "Simulation: the refund was declined" if declined else "Success",
            "refund_amount": amount_text(start.amount_minor),
            "transaction_currency": start.currency,
            "validation_hash": validation_hash(
                reference, credentials.secured_key, credentials.merchant_id, code
            ),
        }
        try:
            self._deliver_later(
                None, start.organization_id, start.merchant_account_id, notice, self.refund_delay
            )
        except SimulatorRefused:
            # Refused before any refund is recorded: the request answers 503, its
            # transaction stores nothing and the organizer can ask again. (The declined
            # switch is given back for the next try.)
            log.warning("payment simulation: the delivery queue is full")
            with self._lock:
                self.decline_next_refund = self.decline_next_refund or declined
            raise unavailable() from None
        return reference

    def list_payments(self, merchant_account_id: UUID) -> list[ProviderPayment]:
        with self._lock:
            return [
                payment
                for (merchant, _), payment in self.ledger.items()
                if merchant == merchant_account_id
            ]

    # -- the payment page -------------------------------------------------------------

    def open(self, form: dict[str, str], now: datetime) -> SimulatedPayment:
        """The payment a PostTransaction form opens. The form must repeat what the token
        was issued for (fields are lower-cased by form_fields)."""
        payment = self.read_token(form.get("token", ""), now)
        posted = (
            form.get("merchant_id"),
            form.get("basket_id"),
            form.get("txnamt"),
            form.get("currency_code"),
            form.get("success_url"),
            form.get("failure_url"),
        )
        issued = (
            payment.merchant_id,
            payment.basket_id,
            payment.amount,
            payment.currency,
            payment.success_url,
            payment.failure_url,
        )
        if posted != issued:
            raise SimulatorRefused("invalid")
        return payment

    def remembered(self, payment: SimulatedPayment) -> dict[str, str] | None:
        with self._lock:
            return self.decided.get((payment.merchant_account_id, payment.basket_id))

    def decide(self, payment: SimulatedPayment, outcome: str, scenario: str) -> str:
        """Record the tester's choice, schedule the notification and return the address
        PayFast sends the browser back to. A payment is decided once: a second choice is
        refused with SimulatorRefused("decided")."""
        code, message, status = OUTCOMES[outcome]
        if scenario not in SCENARIOS:
            raise SimulatorRefused("invalid")
        credentials = self.credentials(payment.merchant_account_id, payment.merchant_id)
        notice = {
            "transaction_id": "SIM" + secrets.token_hex(8).upper(),
            "err_code": code,
            "err_msg": message,
            "basket_id": payment.basket_id,
            "order_date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "validation_hash": validation_hash(
                payment.basket_id, credentials.secured_key, credentials.merchant_id, code
            ),
            "PaymentName": "Simulation",
            "transaction_amount": payment.amount,
            "merchant_amount": payment.amount,
            "transaction_currency": payment.currency,
        }
        sent = dict(notice)
        if scenario == "wrong_amount" and outcome == "paid":
            wrong = amount_text(amount_minor(payment.amount) + 100)
            sent["transaction_amount"] = sent["merchant_amount"] = wrong
        key = (payment.merchant_account_id, payment.basket_id)
        with self._lock:
            if key in self.decided:
                raise SimulatorRefused("decided")
            before = self.ledger.get(key)
            self.ledger[key] = ProviderPayment(
                payment.basket_id, status, amount_minor(payment.amount), payment.currency
            )
            self.decided[key] = sent
            self._trim(self.ledger)
            self._trim(self.decided)
            # Reserved with the decision, in one critical section: no resend can slip in.
            if scenario != "held":
                self.in_flight.add(key)
        if scenario != "held":
            first = self.late_delay if scenario == "late" else self.confirmation_delay
            try:
                self._deliver_later(
                    key,
                    payment.organization_id,
                    payment.merchant_account_id,
                    sent,
                    first,
                    repeats=1 if scenario == "twice" else 0,
                )
            except Exception:
                # Nothing was sent: the payment stays open for another try.
                with self._lock:
                    self.decided.pop(key, None)
                    if before is None:
                        self.ledger.pop(key, None)
                    else:
                        self.ledger[key] = before
                raise
        target = payment.success_url if code == SUCCESS_CODE else payment.failure_url
        return target + ("&" if "?" in target else "?") + urlencode(notice)

    def resend(self, payment: SimulatedPayment) -> Literal["sent", "on_its_way", "nothing"]:
        """Send a decided payment's notification again, now, unless one is on its way."""
        notice = self.remembered(payment)
        if notice is None:
            return "nothing"
        key = (payment.merchant_account_id, payment.basket_id)
        with self._lock:
            if key in self.in_flight:
                return "on_its_way"
            self.in_flight.add(key)
        self._deliver_later(key, payment.organization_id, payment.merchant_account_id, notice, 0.0)
        return "sent"

    # -- delivery ---------------------------------------------------------------------

    def _trim(self, records: dict[Key, Any]) -> None:
        while len(records) > MAX_REMEMBERED:
            del records[next(iter(records))]

    def _deliver_later(
        self,
        key: Key | None,
        organization_id: UUID,
        merchant_account_id: UUID,
        notice: dict[str, str],
        delay: float,
        repeats: int = 0,
    ) -> None:
        """Schedule one notification (sent again `repeats` more times, a second apart).
        Each holds one place in the queue at a time: a retry or repeat is scheduled when the
        previous delivery ends. Raises SimulatorRefused("busy") when the queue is full.
        A payment's key, which the caller has added to in_flight, marks its notification
        as on its way until the last delivery ends (or scheduling fails)."""
        body = urlencode(notice).encode()

        def done() -> None:
            if key is not None:
                with self._lock:
                    self.in_flight.discard(key)

        def follow(next_delay: float, next_repeats: int, next_tries: int) -> None:
            try:
                self.schedule(next_delay, lambda: run(next_repeats, next_tries))
            except SimulatorRefused:
                log.warning("payment simulation: the delivery queue is full")
                done()

        def run(repeats_left: int, tries: int) -> None:
            send = self._send
            if send is None:
                log.warning("payment simulation: no delivery path is bound")
                done()
                return
            try:
                send(organization_id, merchant_account_id, body)
            except Exception:
                # Never the notification itself: it names a payment and carries its hash.
                log.warning("payment simulation: a notification was not delivered")
                if tries > 1:
                    follow(self.retry_delay, repeats_left, tries - 1)
                    return
            if repeats_left > 0:
                follow(1.0, repeats_left - 1, 3)
                return
            done()

        try:
            self.schedule(delay, lambda: run(repeats, 3))
        except Exception:
            done()
            raise


def simulated_payfast_adapter(settings: Settings) -> PayFastAdapter:
    """PayFast hosted checkout against the pretend PayFast. Its provider name stays "test":
    collection accounts and orders made with the free test adapter keep working, and every
    record says plainly that no money moved."""
    return PayFastAdapter(service=PayFastSimulator(settings), provider="test")
