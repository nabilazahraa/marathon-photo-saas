"""P5-002 verified payment webhook: POST /v1/webhooks/payments/{provider}/{merchantLocator}.

No Cognito or participant session. The only path that marks an order paid and creates
purchase entitlements. Order of checks (schema decision S1):
1. Verify the server-signed merchant locator; tenant context comes from it.
2. In that tenant's transaction, match the live webhook endpoint by id and secret hash.
3. Verify the provider signature and replay window through the adapter.
4. Match the merchant reference, payment attempt, amount and currency to stored data.
5. Apply the event once: provider event references are unique per merchant, and the
   payment attempt row lock serializes concurrent callbacks.

Webhook bodies, signatures, locators and object keys never reach logs or errors. Failures
answer a generic problem body: 404 for adapter, locator or endpoint failures, 400 for
signature, replay or event-matching failures.

Exposed to main.py through routers/payment_webhooks.py (P4-P6 shared contract).
"""

import hashlib
import hmac
import re
import time
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from marathon_api.audit import record_audit
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep
from marathon_api.errors import denied, mapped_db_errors, unavailable
from marathon_api.payments import (
    MAX_WEBHOOK_BYTES,
    MerchantLocators,
    PaymentAdapter,
    VerifiedEvent,
    WebhookRejected,
    payment_adapter,
)

router = APIRouter(prefix="/v1/webhooks/payments")

WebhookStatus = Literal["processed", "duplicate", "rejected"]


class WebhookAck(BaseModel):
    status: WebhookStatus


class _Duplicate(Exception):
    """Another delivery of the same provider event committed first; roll back."""


async def _bounded_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and (
        not re.fullmatch(r"[0-9]+", declared) or int(declared) > MAX_WEBHOOK_BYTES
    ):
        raise denied(413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_WEBHOOK_BYTES:
            raise denied(413)
    return bytes(body)


@router.post("/{provider}/{merchant_locator}", response_model=WebhookAck)
async def receive_payment_webhook(
    provider: str, merchant_locator: str, request: Request, context: ContextDep
) -> WebhookAck:
    body = await _bounded_body(request)
    headers = {key.lower(): value for key, value in request.headers.items()}
    adapter = payment_adapter(request.app, context.config)
    status = await run_in_threadpool(
        process_webhook, context, adapter, provider, merchant_locator, headers, body
    )
    return WebhookAck(status=status)


def process_webhook(
    context: AppContext,
    adapter: PaymentAdapter | None,
    provider: str,
    merchant_locator: str,
    headers: dict[str, str],
    body: bytes,
    now: datetime | None = None,
) -> WebhookStatus:
    if adapter is None or adapter.provider != provider:
        raise denied(404)
    try:
        locator = MerchantLocators(context.config).verify(merchant_locator)
    except WebhookRejected:
        raise denied(404) from None
    try:
        with mapped_db_errors(), context.db.tenant(locator.organization_id) as session:
            return _apply(session, adapter, locator, headers, body, now or datetime.now(UTC))
    except _Duplicate:
        return "duplicate"


def _apply(
    session: Session,
    adapter: PaymentAdapter,
    locator: Any,
    headers: dict[str, str],
    body: bytes,
    now: datetime,
) -> WebhookStatus:
    endpoint = (
        session.execute(
            text(
                """SELECT e.secret_hash, m.provider_merchant_reference
                   FROM marathon.merchant_webhook_endpoints e
                   JOIN marathon.merchant_accounts m
                     ON m.organization_id = e.organization_id AND m.id = e.merchant_account_id
                    AND m.provider = e.provider
                   WHERE e.organization_id = :o AND e.id = :endpoint
                     AND e.merchant_account_id = :m AND e.provider = :p
                     AND e.revoked_at IS NULL AND m.status IN ('verified', 'disabled')"""
            ),
            {
                "o": locator.organization_id,
                "endpoint": locator.endpoint_id,
                "m": locator.merchant_account_id,
                "p": adapter.provider,
            },
        )
        .mappings()
        .one_or_none()
    )
    if endpoint is None or not hmac.compare_digest(
        bytes(endpoint["secret_hash"]), hashlib.sha256(locator.secret).digest()
    ):
        raise denied(404)
    try:
        # P5-012: the stored reference goes to the adapter for providers whose events carry
        # none (PayFast); such an adapter proves the merchant by the event's hash instead.
        event = adapter.verify_webhook(
            locator.merchant_account_id,
            headers,
            body,
            now,
            endpoint["provider_merchant_reference"],
        )
    except WebhookRejected:
        raise denied(400) from None
    if not hmac.compare_digest(
        event.provider_merchant_reference.encode(),
        endpoint["provider_merchant_reference"].encode(),
    ):
        raise denied(400)

    attempt = _find_attempt(session, adapter, locator, event)
    if attempt is None:
        raise denied(400)
    # Same per-runner lock as order creation and checkout (P5-001), then the attempt row.
    session.execute(
        text(
            "SELECT pg_catalog.pg_advisory_xact_lock("
            "pg_catalog.hashtextextended('p5-order:' || :r, 0))"
        ),
        {"r": str(attempt["registration_id"])},
    )
    attempt = _find_attempt(session, adapter, locator, event, lock=True)
    if attempt is None:
        raise denied(400)
    seen = session.scalar(
        text(
            "SELECT 1 FROM marathon.payment_webhook_events WHERE merchant_account_id=:m "
            "AND provider=:p AND provider_event_reference=:ref"
        ),
        {"m": locator.merchant_account_id, "p": adapter.provider, "ref": event.event_reference},
    )
    if seen:
        return "duplicate"

    outcome, action = _effect(session, adapter, attempt, event)
    inserted = session.scalar(
        text(
            """INSERT INTO marathon.payment_webhook_events
                 (organization_id, event_id, payment_attempt_id, merchant_account_id, provider,
                  provider_event_reference, signature_verified, processing_status, processed_at)
               VALUES (:o, :e, :a, :m, :p, :ref, true, :status, clock_timestamp())
               ON CONFLICT (merchant_account_id, provider, provider_event_reference) DO NOTHING
               RETURNING id"""
        ),
        {
            "o": attempt["organization_id"],
            "e": attempt["event_id"],
            "a": attempt["id"],
            "m": locator.merchant_account_id,
            "p": adapter.provider,
            "ref": event.event_reference,
            "status": outcome,
        },
    )
    if inserted is None:
        raise _Duplicate
    record_audit(
        session,
        organization_id=attempt["organization_id"],
        actor_user_id=None,
        action=action,
        resource_type="order",
        resource_id=attempt["order_id"],
        event_id=attempt["event_id"],
        metadata={"paymentAttemptId": attempt["id"], "providerEvent": event.kind},
    )
    return outcome


def _find_attempt(
    session: Session,
    adapter: PaymentAdapter,
    locator: Any,
    event: VerifiedEvent,
    *,
    lock: bool = False,
) -> Any | None:
    """The attempt this provider payment belongs to: by provider payment reference, else
    by our attempt id echoed in the provider's metadata (a second provider payment for the
    same attempt, which is a duplicate capture)."""
    query = """SELECT p.id, p.organization_id, p.event_id, p.order_id, p.status,
                      p.provider_payment_reference, p.amount_minor, p.currency,
                      o.registration_id, o.status AS order_status
               FROM marathon.payment_attempts p
               JOIN marathon.orders o
                 ON o.organization_id = p.organization_id AND o.event_id = p.event_id
                AND o.id = p.order_id
               WHERE p.organization_id = :o AND p.merchant_account_id = :m
                 AND p.provider = :p AND {match}"""
    suffix = " FOR UPDATE OF p, o" if lock else ""
    params = {"o": locator.organization_id, "m": locator.merchant_account_id, "p": adapter.provider}
    found = (
        session.execute(
            text(query.format(match="p.provider_payment_reference = :ref") + suffix),
            {**params, "ref": event.provider_payment_reference},
        )
        .mappings()
        .one_or_none()
    )
    if found is None and event.payment_attempt_id is not None:
        found = (
            session.execute(
                text(query.format(match="p.id = :attempt") + suffix),
                {**params, "attempt": event.payment_attempt_id},
            )
            .mappings()
            .one_or_none()
        )
    return found


def _effect(
    session: Session, adapter: PaymentAdapter, attempt: Any, event: VerifiedEvent
) -> tuple[WebhookStatus, str]:
    """Apply one verified provider event. Returns the stored processing status and the
    audit action."""
    if event.payment_attempt_id is not None and event.payment_attempt_id != attempt["id"]:
        return "rejected", "payment.webhook_rejected"
    if event.kind in ("refund.succeeded", "refund.failed"):
        return _refund_effect(session, attempt, event)
    if event.amount_minor != attempt["amount_minor"] or event.currency != attempt["currency"]:
        if event.kind == "payment.succeeded":
            # Money was captured but cannot pay this order: hold it for refund.
            _flag_refund(session, adapter, attempt, event, "amount_mismatch")
        return "rejected", "payment.webhook_rejected"
    same_payment = event.provider_payment_reference == attempt["provider_payment_reference"]
    keys = {
        "o": attempt["organization_id"],
        "e": attempt["event_id"],
        "a": attempt["id"],
        "order": attempt["order_id"],
    }
    if event.kind == "payment.succeeded":
        if same_payment and attempt["status"] in ("initiated", "pending"):
            if attempt["order_status"] != "pending":
                _flag_refund(session, adapter, attempt, event, "order_not_payable")
                return "processed", "payment.capture_needs_refund"
            session.execute(
                text(
                    "UPDATE marathon.payment_attempts SET status='succeeded', "
                    "captured_minor=amount_minor WHERE organization_id=:o AND event_id=:e "
                    "AND id=:a"
                ),
                keys,
            )
            session.execute(
                text(
                    "UPDATE marathon.orders SET status='paid', paid_at=clock_timestamp() "
                    "WHERE organization_id=:o AND event_id=:e AND id=:order"
                ),
                keys,
            )
            session.execute(
                text(
                    """INSERT INTO marathon.download_entitlements
                         (organization_id, event_id, registration_id, source_order_item_id,
                          access_kind, photo_id, grant_reason)
                       SELECT organization_id, event_id, registration_id, id,
                              CASE product_kind_snapshot WHEN 'single_photo' THEN 'photo'
                                   ELSE 'event_all' END,
                              photo_id, 'purchase'
                       FROM marathon.order_items
                       WHERE organization_id=:o AND event_id=:e AND order_id=:order
                       ON CONFLICT (source_order_item_id)
                         WHERE grant_reason = 'purchase' DO NOTHING"""
                ),
                keys,
            )
            return "processed", "order.paid"
        if same_payment and attempt["status"] == "succeeded":
            return "processed", "payment.event_repeated"
        # A second provider payment for this attempt is a duplicate capture; a capture for
        # an attempt that already failed or was cancelled cannot pay the order either.
        # Deliberately conservative: only the stored provider payment can pay the order, so
        # if a second payment succeeds while the stored one later fails, the runner is
        # refunded rather than granted. Revisit with the real provider's semantics.
        _flag_refund(
            session,
            adapter,
            attempt,
            event,
            "order_not_payable" if same_payment else "duplicate_capture",
        )
        return "processed", "payment.capture_needs_refund"

    # payment.failed or payment.cancelled
    if same_payment and attempt["status"] in ("initiated", "pending"):
        result = "failed" if event.kind == "payment.failed" else "cancelled"
        session.execute(
            text(
                "UPDATE marathon.payment_attempts SET status=:status "
                "WHERE organization_id=:o AND event_id=:e AND id=:a"
            ),
            {**keys, "status": result},
        )
        if attempt["order_status"] == "pending":
            session.execute(
                text(
                    "UPDATE marathon.orders SET status=:status "
                    "WHERE organization_id=:o AND event_id=:e AND id=:order"
                ),
                {**keys, "status": result},
            )
        return "processed", f"payment.{result}"
    return "processed", "payment.event_repeated"


def _refund_effect(
    session: Session, attempt: Any, event: VerifiedEvent
) -> tuple[WebhookStatus, str]:
    """P5-003: a refund changes state only when the provider confirms it here. A full
    refund ends the order as refunded (the frozen trigger revokes its purchases); a partial
    refund revokes the entitlements of its own refund lines only."""
    keys = {"o": attempt["organization_id"], "e": attempt["event_id"], "a": attempt["id"]}
    refund = (
        session.execute(
            text(
                """SELECT id, status, amount_minor, provider_refund_reference, order_id
                   FROM marathon.refunds
                   WHERE organization_id=:o AND event_id=:e AND payment_attempt_id=:a
                     AND (provider_refund_reference=:ref OR id=:rid)
                   FOR UPDATE"""
            ),
            {**keys, "ref": event.provider_refund_reference, "rid": event.refund_id},
        )
        .mappings()
        .first()
    )
    if (
        refund is None
        or refund["provider_refund_reference"] != event.provider_refund_reference
        or (event.refund_id is not None and event.refund_id != refund["id"])
        or event.amount_minor != refund["amount_minor"]
        or event.currency != attempt["currency"]
    ):
        return "rejected", "refund.webhook_rejected"
    if refund["status"] in ("succeeded", "failed"):
        return "processed", "refund.event_repeated"
    refund_keys = {**keys, "r": refund["id"], "order": refund["order_id"]}
    if event.kind == "refund.failed":
        session.execute(
            text("UPDATE marathon.refunds SET status='failed' WHERE organization_id=:o AND id=:r"),
            refund_keys,
        )
        return "processed", "refund.failed"
    session.execute(
        text("UPDATE marathon.refunds SET status='succeeded' WHERE organization_id=:o AND id=:r"),
        refund_keys,
    )
    session.execute(
        text(
            """UPDATE marathon.download_entitlements e SET revoked_at = clock_timestamp()
               FROM marathon.refund_lines l
               WHERE l.organization_id=:o AND l.refund_id=:r
                 AND e.organization_id=l.organization_id AND e.event_id=l.event_id
                 AND e.source_order_item_id=l.order_item_id AND e.grant_reason='purchase'
                 AND e.revoked_at IS NULL"""
        ),
        refund_keys,
    )
    session.execute(
        text(
            """UPDATE marathon.orders o SET status = CASE
                 WHEN t.refunded = o.total_minor THEN 'refunded' ELSE 'partially_refunded' END
               FROM (SELECT coalesce(sum(amount_minor), 0) AS refunded FROM marathon.refunds
                     WHERE organization_id=:o AND event_id=:e AND order_id=:order
                       AND status='succeeded') t
               WHERE o.organization_id=:o AND o.event_id=:e AND o.id=:order
                 AND o.status <> CASE WHEN t.refunded = o.total_minor THEN 'refunded'
                                      ELSE 'partially_refunded' END"""
        ),
        refund_keys,
    )
    return "processed", "refund.succeeded"


def _flag_refund(
    session: Session,
    adapter: PaymentAdapter,
    attempt: Any,
    event: VerifiedEvent,
    reason: str,
) -> None:
    session.execute(
        text(
            """INSERT INTO marathon.payment_captures_to_refund
                 (organization_id, event_id, order_id, payment_attempt_id, merchant_account_id,
                  provider, provider_payment_reference, amount_minor, currency, reason)
               SELECT organization_id, event_id, order_id, id, merchant_account_id, provider,
                      :ref, :amount, :currency, :reason
               FROM marathon.payment_attempts
               WHERE organization_id=:o AND event_id=:e AND id=:a
               ON CONFLICT (merchant_account_id, provider, provider_payment_reference) DO NOTHING"""
        ),
        {
            "o": attempt["organization_id"],
            "e": attempt["event_id"],
            "a": attempt["id"],
            "ref": event.provider_payment_reference,
            "amount": event.amount_minor,
            "currency": event.currency,
            "reason": reason,
        },
    )


def issue_webhook_endpoint(
    context: AppContext, organization_id: UUID, merchant_account_id: UUID, provider: str
) -> str:
    """Create the merchant's live webhook endpoint and return its URL locator (shown once).
    Used by P5-005 onboarding and by tests; revokes any earlier live endpoint."""
    endpoint_id = uuid4()
    token, secret_hash = MerchantLocators(context.config).issue(
        organization_id, merchant_account_id, endpoint_id
    )
    with context.db.tenant(organization_id) as session:
        session.execute(
            text(
                "UPDATE marathon.merchant_webhook_endpoints SET revoked_at=clock_timestamp() "
                "WHERE organization_id=:o AND merchant_account_id=:m AND revoked_at IS NULL"
            ),
            {"o": organization_id, "m": merchant_account_id},
        )
        session.execute(
            text(
                """INSERT INTO marathon.merchant_webhook_endpoints
                     (id, organization_id, merchant_account_id, provider, secret_hash)
                   VALUES (:id, :o, :m, :p, :h)"""
            ),
            {
                "id": endpoint_id,
                "o": organization_id,
                "m": merchant_account_id,
                "p": provider,
                "h": secret_hash,
            },
        )
    return token


IN_PROCESS_LOCK_SECONDS = 3.0


def deliver_in_process(
    context: AppContext,
    adapter: PaymentAdapter,
    organization_id: UUID,
    merchant_account_id: UUID,
    headers: dict[str, str],
    body: bytes,
) -> WebhookStatus:
    """A pretend provider's callback (P5-005 test checkout, P5-012 PayFast simulation): a
    fresh endpoint for this account (earlier test endpoints are revoked), then the same
    verification a real callback gets.

    The collection account is shared by every runner of the organization, so issuing and
    processing are serialized per account (a session advisory lock on its own connection),
    or a concurrent payment could revoke this endpoint before it is used. The lock
    connection runs in AUTOCOMMIT, so an error inside cannot leave it in an aborted
    transaction that would make the unlock fail and mask the real error. The wait is bounded
    and a waiter returns its connection to the (small) pool between tries, so waiters cannot
    starve the holder's work connection; a busy account answers 503."""
    lock_key = {"k": f"p5-test-pay:{merchant_account_id}"}
    deadline = time.monotonic() + IN_PROCESS_LOCK_SECONDS
    while True:
        lock = context.db.app.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            acquired = lock.scalar(
                text("SELECT pg_catalog.pg_try_advisory_lock(pg_catalog.hashtextextended(:k, 0))"),
                lock_key,
            )
        except BaseException:
            lock.close()
            raise
        if acquired:
            break
        lock.close()
        if time.monotonic() >= deadline:
            raise unavailable()
        time.sleep(0.05)
    with lock:
        try:
            locator = issue_webhook_endpoint(
                context, organization_id, merchant_account_id, adapter.provider
            )
            return process_webhook(
                context,
                adapter,
                adapter.provider,
                locator,
                {key.lower(): value for key, value in headers.items()},
                body,
            )
        finally:
            try:
                lock.execute(
                    text(
                        "SELECT pg_catalog.pg_advisory_unlock(pg_catalog.hashtextextended(:k, 0))"
                    ),
                    lock_key,
                )
            except Exception:
                # Closing the connection releases a session lock; keep the original error.
                lock.invalidate()
