"""P5-005 platform collection and organizer payouts.

Owner decision (nabilazahraa, 8 December 2026): runners' payments land in the platform's
account (Easypaisa after the demo is approved; the test-mode adapter until then). Every
sale belongs to the organizer and platform photo fees stay a separate invoice (P5-004).
Platform admins pay organizers by bank transfer and record each payout; organizers see
their balance.

Schema v0.2 orders need an organization-owned merchant_accounts row, so each organization
gets one platform collection account (reference 'platform:<organization id>'), created when
an organizer first turns selling on. Registered in main.py by the P4-P6 shared contract;
this module owns its own path prefixes.
"""

import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api import admin
from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope, selected_org
from marathon_api.errors import denied, mapped_db_errors, unavailable
from marathon_api.orders_routes import Refused, participant_scope, refusal, refused
from marathon_api.payment_webhook_routes import issue_webhook_endpoint, process_webhook
from marathon_api.payments import FreeTestModeAdapter, payment_adapter
from marathon_api.schemas_payouts import (
    BalanceView,
    EventPaymentsUpdate,
    EventPaymentsView,
    OrganizerPayouts,
    PayoutCreate,
    PayoutView,
    TestPaymentOutcome,
    TestPaymentResult,
)

router = APIRouter()
BALANCE_ROLES = {"owner", "admin", "billing"}


def collection_reference(organization_id: UUID) -> str:
    return f"platform:{organization_id}"


def _event_payments(
    session: Session, org: UUID, event_id: UUID, provider_ready: bool
) -> EventPaymentsView:
    row = (
        session.execute(
            text(
                "SELECT status, currency FROM marathon.event_payment_settings "
                "WHERE organization_id=:o AND event_id=:e"
            ),
            {"o": org, "e": event_id},
        )
        .mappings()
        .one_or_none()
    )
    return EventPaymentsView(
        event_id=event_id,
        enabled=row is not None and row["status"] == "verified",
        currency=None if row is None else row["currency"],
        provider_ready=provider_ready,
    )


def _collection_account(session: Session, org: UUID, provider: str) -> UUID:
    """The organization's platform collection account for this provider, created once."""
    keys = {"o": org, "p": provider, "r": collection_reference(org)}
    # Two simultaneous enables in one organization: the second waits on the unique key,
    # inserts nothing and reads the row the first one created.
    session.execute(
        text(
            """INSERT INTO marathon.merchant_accounts
                 (organization_id, provider, provider_merchant_reference, status)
               VALUES (:o, :p, :r, 'verified')
               ON CONFLICT (provider, provider_merchant_reference) DO NOTHING"""
        ),
        keys,
    )
    found = session.scalar(
        text(
            "SELECT id FROM marathon.merchant_accounts WHERE organization_id=:o "
            "AND provider=:p AND provider_merchant_reference=:r"
        ),
        keys,
    )
    if found is None:
        raise denied(409)
    return UUID(str(found))


@router.get("/v1/organizer/events/{event_id}/payments", response_model=EventPaymentsView)
def get_event_payments(
    event_id: UUID, request: Request, actor: StaffDep, context: ContextDep
) -> EventPaymentsView:
    org, _ = event_scope(context, actor, event_id, "billing")
    ready = payment_adapter(request.app, context.config) is not None
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        return _event_payments(session, org, event_id, ready)


@router.put(
    "/v1/organizer/events/{event_id}/payments",
    response_model=EventPaymentsView,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def set_event_payments(
    event_id: UUID,
    body: EventPaymentsUpdate,
    request: Request,
    actor: StaffDep,
    context: ContextDep,
) -> EventPaymentsView | JSONResponse:
    try:
        return _set_event_payments(event_id, body, request, actor, context)
    except Refused as exc:
        return refusal(request, exc)


def _set_event_payments(
    event_id: UUID, body: EventPaymentsUpdate, request: Request, actor: Any, context: AppContext
) -> EventPaymentsView:
    org, _ = event_scope(context, actor, event_id, "billing")
    adapter = payment_adapter(request.app, context.config)
    with mapped_db_errors(), context.db.tenant(org) as session:
        # Re-authorize inside the write transaction.
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        keys = {"o": org, "e": event_id}
        if body.enabled:
            if adapter is None:
                raise refused("payments_not_ready")
            # Active prices in another currency could never be bought.
            other = session.scalar(
                text(
                    "SELECT 1 FROM marathon.photo_products WHERE organization_id=:o "
                    "AND event_id=:e AND active AND currency <> :c LIMIT 1"
                ),
                {**keys, "c": body.currency},
            )
            if other is not None:
                raise refused("currency_mismatch")
            account = _collection_account(session, org, adapter.provider)
            session.execute(
                text(
                    """INSERT INTO marathon.event_payment_settings
                         (organization_id, event_id, merchant_account_id, currency, status)
                       VALUES (:o, :e, :m, :c, 'verified')
                       ON CONFLICT (organization_id, event_id) DO UPDATE
                         SET merchant_account_id = EXCLUDED.merchant_account_id,
                             currency = EXCLUDED.currency, status = 'verified'"""
                ),
                {**keys, "m": account, "c": body.currency},
            )
        else:
            session.execute(
                text(
                    "UPDATE marathon.event_payment_settings SET status='disabled' "
                    "WHERE organization_id=:o AND event_id=:e"
                ),
                keys,
            )
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="event.payments_changed",
            resource_type="event",
            resource_id=event_id,
            event_id=event_id,
            # Audit tokens are lowercase by rule (audit.TOKEN).
            metadata={"enabled": body.enabled, "currency": body.currency.lower()},
        )
        return _event_payments(session, org, event_id, adapter is not None)


def _balances(rows: Any) -> list[BalanceView]:
    return [
        BalanceView(
            currency=row["currency"],
            sales_minor=row["sales_minor"],
            refunded_minor=row["refunded_minor"],
            paid_out_minor=row["paid_out_minor"],
            balance_minor=row["balance_minor"],
            pending_refund_minor=row["pending_refund_minor"],
        )
        for row in rows
    ]


@router.get(
    "/v1/organizer/organizations/{organization_id}/payouts", response_model=OrganizerPayouts
)
def organizer_payouts(
    organization_id: UUID, actor: StaffDep, context: ContextDep
) -> OrganizerPayouts:
    org = selected_org(actor, organization_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        if membership(session, actor, org).role not in BALANCE_ROLES:
            raise denied()
        balances = _balances(
            session.execute(
                text("SELECT * FROM marathon.organizer_balance(:o)"), {"o": org}
            ).mappings()
        )
        payouts = session.execute(
            text(
                """SELECT id, currency, amount_minor, paid_on, transfer_reference, created_at
                   FROM marathon.organizer_payouts WHERE organization_id=:o
                   ORDER BY paid_on DESC, created_at DESC LIMIT 200"""
            ),
            {"o": org},
        ).mappings()
        return OrganizerPayouts(
            organization_id=org,
            balances=balances,
            payouts=[PayoutView.model_validate(dict(row)) for row in payouts],
        )


# ---------------------------------------------------------------------------------------
# Platform admin: balances and payouts. The database functions refuse non-admins (403).


@router.get("/v1/admin/organizations/{organization_id}/payouts", response_model=OrganizerPayouts)
def admin_organizer_payouts(
    organization_id: UUID, actor: StaffDep, context: ContextDep
) -> OrganizerPayouts:
    keys = {"actor": actor.user_id, "org": organization_id}
    with admin.admin_session(context.db) as session:
        balances = _balances(
            session.execute(
                text("SELECT * FROM marathon.admin_get_organizer_balance(:actor, :org)"), keys
            ).mappings()
        )
        payouts = session.execute(
            text("SELECT * FROM marathon.admin_list_organizer_payouts(:actor, :org)"), keys
        ).mappings()
        return OrganizerPayouts(
            organization_id=organization_id,
            balances=balances,
            payouts=[PayoutView.model_validate(dict(row)) for row in payouts],
        )


@router.post(
    "/v1/admin/organizations/{organization_id}/payouts",
    response_model=PayoutView,
    status_code=201,
)
def admin_record_payout(
    organization_id: UUID, body: PayoutCreate, actor: StaffDep, context: ContextDep
) -> PayoutView:
    with admin.admin_session(context.db) as session:
        row = (
            session.execute(
                text(
                    """SELECT * FROM marathon.admin_record_organizer_payout(
                         :actor, :org, :currency, :amount, :paid_on, :reference)"""
                ),
                {
                    "actor": actor.user_id,
                    "org": organization_id,
                    "currency": body.currency,
                    "amount": body.amount_minor,
                    "paid_on": body.paid_on,
                    "reference": body.transfer_reference,
                },
            )
            .mappings()
            .one()
        )
        return PayoutView.model_validate(dict(row))


# ---------------------------------------------------------------------------------------
# Test-mode checkout (development stack and tests only)


TEST_PAYMENT_LOCK_SECONDS = 3.0


@router.post("/v1/participant/orders/{order_id}/test-payment", response_model=TestPaymentResult)
def complete_test_payment(
    order_id: UUID, body: TestPaymentOutcome, request: Request, context: ContextDep
) -> TestPaymentResult:
    """The test payment page's Pay or Cancel button. Exists only while the free test-mode
    adapter runs (environment=test, or development with MARATHON_PAYMENT_TEST_MODE; never
    production). The runner's own open payment attempt is finished by a signed provider
    event sent through the normal webhook verification (locator, signature, amount,
    attempt), so entitlements come only from that verified path. No money moves."""
    adapter = payment_adapter(request.app, context.config)
    if not isinstance(adapter, FreeTestModeAdapter):
        raise denied(404)
    with participant_scope(request, context, mutation=True) as (session, scope):
        attempt = (
            session.execute(
                text(
                    """SELECT p.id, p.merchant_account_id, p.provider_payment_reference,
                              p.amount_minor, p.currency, m.provider_merchant_reference
                       FROM marathon.payment_attempts p
                       JOIN marathon.orders o
                         ON o.organization_id = p.organization_id AND o.event_id = p.event_id
                        AND o.id = p.order_id
                       JOIN marathon.merchant_accounts m
                         ON m.organization_id = p.organization_id AND m.id = p.merchant_account_id
                       WHERE p.organization_id=:o AND p.event_id=:e AND p.order_id=:order
                         AND o.registration_id=:r AND p.provider=:p
                         AND p.status IN ('initiated', 'pending')
                       ORDER BY p.created_at DESC LIMIT 1"""
                ),
                {
                    "o": scope.organization_id,
                    "e": scope.event_id,
                    "r": scope.registration_id,
                    "order": order_id,
                    "p": adapter.provider,
                },
            )
            .mappings()
            .one_or_none()
        )
        organization_id = scope.organization_id
    if attempt is None or attempt["provider_payment_reference"] is None:
        raise denied(404)
    payload, headers = adapter.event(
        merchant_account_id=attempt["merchant_account_id"],
        provider_merchant_reference=attempt["provider_merchant_reference"],
        provider_payment_reference=attempt["provider_payment_reference"],
        kind=f"payment.{body.outcome}",
        amount_minor=attempt["amount_minor"],
        currency=attempt["currency"],
        payment_attempt_id=attempt["id"],
    )
    # The test provider's callback URL: a fresh endpoint for this account (earlier test
    # endpoints are revoked), then the same verification a real callback gets. The
    # collection account is shared by every runner of the organization, so issuing and
    # processing are serialized per account (a session advisory lock on its own
    # connection), or a concurrent payment could revoke this endpoint before it is used.
    # The lock connection runs in AUTOCOMMIT, so an error inside cannot leave it in an
    # aborted transaction that would make the unlock fail and mask the real error. The wait
    # is bounded and a waiter returns its connection to the (small) pool between tries, so
    # waiters cannot starve the holder's work connection; a busy account answers 503.
    lock_key = {"k": f"p5-test-pay:{attempt['merchant_account_id']}"}
    deadline = time.monotonic() + TEST_PAYMENT_LOCK_SECONDS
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
                context, organization_id, attempt["merchant_account_id"], adapter.provider
            )
            status = process_webhook(
                context,
                adapter,
                adapter.provider,
                locator,
                {key.lower(): value for key, value in headers.items()},
                payload,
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
    with mapped_db_errors(), context.db.tenant(organization_id) as session:
        state = session.scalar(
            text("SELECT status FROM marathon.orders WHERE organization_id=:o AND id=:order"),
            {"o": organization_id, "order": order_id},
        )
    return TestPaymentResult(status=status, order_state=str(state))
