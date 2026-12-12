"""P5-001 participant orders, checkout and event gallery mode (FR-PAY-01, FR-PAY-04).

Participant scope comes only from the verified participant session cookie and its live
server session, which binds organization, event and registration. No request field
names a registration, event or price. Prices, currency and the merchant account are read
from the organizer's settings and snapshotted when the order is created.

Gallery modes:
- free: placing an order grants the free all-event entitlement; no order, no payment.
- prepaid: nothing can be bought or granted until vouchers (FR-PAY-08) exist.
- paid: an order is created and checkout can start. Nothing is granted here: only a
  verified provider callback (P5-002) can mark an order paid and grant access.

Exposed to main.py through routers/orders.py (P4-P6 shared contract).
"""

import hashlib
import json
import secrets
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.coupons import (
    HOLD_MINUTES,
    CouponMatch,
    covers,
    discount_for,
    find_coupon,
    normalize_code,
    note_failure,
    too_many_failures,
    unusable,
)
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.gallery_modes import derive
from marathon_api.http import problem
from marathon_api.models import ParticipantSession
from marathon_api.participant import live_session
from marathon_api.payments import (
    PaymentAdapter,
    PaymentInstructions,
    PaymentStart,
    payment_adapter,
)
from marathon_api.schemas_orders import (
    AllEventPhotosItem,
    CatalogPrice,
    CheckoutView,
    GalleryMode,
    GalleryModeUpdate,
    GalleryModeView,
    OrderCoupon,
    OrderCreate,
    OrderCreated,
    OrderItemView,
    OrderList,
    OrderState,
    OrderView,
    SinglePhotoItem,
)

router = APIRouter(prefix="/v1")

PARTICIPANT_COOKIE = "participant_session"

# Fixed client-facing reasons. Never database text, identifiers of other runners or keys.
Reason = Literal[
    "already_owned",
    "in_open_order",
    "prepaid_gallery",
    "gallery_closed",
    "payments_not_ready",
    "price_unavailable",
    "order_id_reused",
    "gallery_mode_changed",
    "item_unavailable",
    # P5-003 refunds
    "order_not_refundable",
    "nothing_to_refund",
    # P5-005 selling: active prices are in another currency
    "currency_mismatch",
    # P5-013 coupons
    "coupon_invalid",
    "coupon_expired",
    "coupon_used_up",
    "coupon_already_used",
    "coupon_not_applicable",
    "coupon_rate_limited",
    "coupon_hold_expired",
    "coupon_full_refund_only",
]


class Refused(Exception):
    """A business refusal the purchase page can explain. Raised inside the transaction so
    it rolls back, and answered as the standard problem body plus a fixed reason code."""

    def __init__(self, reason: Reason):
        super().__init__(reason)
        self.reason: Reason = reason


def refused(reason: Reason) -> Refused:
    return Refused(reason)


def refusal(request: Request, exc: Refused) -> JSONResponse:
    base = problem(request, 409)
    content = json.loads(bytes(base.body))
    content["reason"] = exc.reason
    return JSONResponse(status_code=409, media_type="application/problem+json", content=content)


# ---------------------------------------------------------------------------------------
# Participant scope


@contextmanager
def participant_scope(
    request: Request, context: AppContext, *, mutation: bool
) -> Iterator[tuple[Session, ParticipantSession]]:
    if mutation and request.headers.get("origin") != context.config.allowed_origin:
        raise denied()
    token = request.cookies.get(PARTICIPANT_COOKIE)
    if token is None:
        raise denied(401)
    locator = context.credentials.verify(token)
    with mapped_db_errors(), context.db.tenant(locator.organization_id) as session:
        yield session, live_session(session, locator)


def lock_registration(session: Session, scope: ParticipantSession) -> None:
    """Serialize this runner's order writes (duplicate checks, idempotency, checkout)."""
    session.execute(
        text(
            "SELECT pg_catalog.pg_advisory_xact_lock("
            "pg_catalog.hashtextextended('p5-order:' || :r, 0))"
        ),
        {"r": str(scope.registration_id)},
    )


def _params(scope: ParticipantSession) -> dict[str, UUID]:
    return {"o": scope.organization_id, "e": scope.event_id, "r": scope.registration_id}


# ---------------------------------------------------------------------------------------
# Event settings


# The one derivation rule, shared with staff and public event views (P5-006).
gallery_mode = derive


def event_mode(session: Session, scope: ParticipantSession) -> tuple[GalleryMode, bool]:
    row = (
        session.execute(
            text(
                "SELECT e.gallery_mode, coalesce(g.prepaid, false) AS prepaid, e.status "
                "FROM marathon.events e LEFT JOIN marathon.event_gallery_settings g "
                "ON g.organization_id=e.organization_id AND g.event_id=e.id "
                "WHERE e.organization_id=:o AND e.id=:e"
            ),
            _params(scope),
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(401)
    return gallery_mode(row["gallery_mode"], row["prepaid"]), row["status"] == "published"


def merchant(session: Session, scope: ParticipantSession) -> Any | None:
    return (
        session.execute(
            text(
                """SELECT ps.merchant_account_id, ps.currency, ma.provider,
                          ma.provider_merchant_reference
                   FROM marathon.event_payment_settings ps
                   JOIN marathon.merchant_accounts ma
                     ON ma.organization_id = ps.organization_id AND ma.id = ps.merchant_account_id
                   WHERE ps.organization_id=:o AND ps.event_id=:e
                     AND ps.status='verified' AND ma.status='verified'"""
            ),
            _params(scope),
        )
        .mappings()
        .one_or_none()
    )


def active_prices(session: Session, scope: ParticipantSession) -> dict[str, Any]:
    rows = session.execute(
        text(
            "SELECT id, product_kind, currency, price_minor FROM marathon.photo_products "
            "WHERE organization_id=:o AND event_id=:e AND active ORDER BY product_kind"
        ),
        _params(scope),
    ).mappings()
    return {row["product_kind"]: row for row in rows}


# ---------------------------------------------------------------------------------------
# Ownership


def owned(session: Session, scope: ParticipantSession) -> tuple[bool, set[UUID]]:
    """Live entitlements plus lines of paid orders, so a paid order whose entitlement is
    not yet written still counts as owned."""
    rows = session.execute(
        text(
            """SELECT access_kind AS kind, photo_id FROM marathon.download_entitlements
               WHERE organization_id=:o AND event_id=:e AND registration_id=:r
                 AND revoked_at IS NULL AND valid_from <= now()
                 AND (valid_until IS NULL OR valid_until > now())
               UNION ALL
               SELECT CASE i.product_kind_snapshot WHEN 'all_event_photos' THEN 'event_all'
                      ELSE 'photo' END, i.photo_id
               FROM marathon.order_items i JOIN marathon.orders o
                 ON o.organization_id=i.organization_id AND o.event_id=i.event_id
                AND o.id=i.order_id
               WHERE i.organization_id=:o AND i.event_id=:e AND i.registration_id=:r
                 AND o.registration_id=:r AND o.status IN ('paid','partially_refunded')"""
        ),
        _params(scope),
    ).mappings()
    event_all, photos = False, set()
    for row in rows:
        if row["kind"] == "event_all":
            event_all = True
        else:
            photos.add(row["photo_id"])
    return event_all, photos


OPEN_ITEMS = """SELECT o.id AS order_id, i.product_kind_snapshot AS kind, i.photo_id
   FROM marathon.order_items i
   JOIN marathon.orders o
     ON o.organization_id=i.organization_id AND o.event_id=i.event_id AND o.id=i.order_id
   LEFT JOIN marathon.order_checkouts c
     ON c.organization_id=o.organization_id AND c.event_id=o.event_id AND c.order_id=o.id
   WHERE i.organization_id=:o AND i.event_id=:e AND i.registration_id=:r
     AND o.registration_id=:r AND o.status='pending'"""


def open_items(session: Session, scope: ParticipantSession) -> tuple[bool, set[UUID]]:
    """Items in pending orders whose checkout has started (they may still be paid)."""
    rows = session.execute(
        text(OPEN_ITEMS + " AND c.order_id IS NOT NULL"), _params(scope)
    ).mappings()
    event_all, photos = False, set()
    for row in rows:
        if row["kind"] == "all_event_photos":
            event_all = True
        else:
            photos.add(row["photo_id"])
    return event_all, photos


def overlaps_open_payment(
    session: Session, scope: ParticipantSession, singles: Sequence[UUID], package: bool
) -> bool:
    """Whether paying for these items could charge the runner twice: one of them, or a
    package covering them, is in another order whose payment has started and may still
    succeed."""
    open_all, open_photos = open_items(session, scope)
    if package:
        return open_all or bool(open_photos)
    return bool(singles) and (open_all or bool(open_photos.intersection(singles)))


def supersede_open_orders(
    session: Session,
    scope: ParticipantSession,
    singles: list[UUID],
    package: bool,
    coupon_id: UUID | None = None,
) -> list[UUID]:
    """Cancel this runner's pending orders that never started checkout and contain an item
    of the new order, so an abandoned order cannot block a purchase for ever. P5-013: an
    abandoned order holding the coupon the new order uses is cancelled too, which gives
    its coupon use back."""
    rows = session.execute(text(OPEN_ITEMS + " AND c.order_id IS NULL"), _params(scope)).mappings()
    holding: set[UUID] = set()
    if coupon_id is not None:
        holding = set(
            session.scalars(
                text(
                    """SELECT o.id FROM marathon.orders o
                       JOIN marathon.coupon_redemptions r
                         ON r.organization_id=o.organization_id AND r.event_id=o.event_id
                        AND r.order_id=o.id AND r.released_at IS NULL
                       WHERE o.organization_id=:o AND o.event_id=:e AND o.registration_id=:r
                         AND o.status='pending' AND r.coupon_id=:c
                         AND NOT EXISTS (
                           SELECT 1 FROM marathon.order_checkouts c
                           WHERE c.organization_id=o.organization_id
                             AND c.event_id=o.event_id AND c.order_id=o.id)"""
                ),
                {**_params(scope), "c": coupon_id},
            )
        )
    stale = sorted(
        {
            row["order_id"]
            for row in rows
            if (package and row["kind"] == "all_event_photos") or row["photo_id"] in singles
        }
        | holding,
        key=str,
    )
    for order_id in stale:
        session.execute(
            text(
                "UPDATE marathon.orders SET status='cancelled' "
                "WHERE organization_id=:o AND event_id=:e AND registration_id=:r "
                "AND id=:id AND status='pending'"
            ),
            {**_params(scope), "id": order_id},
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="order.cancelled",
            resource_type="order",
            resource_id=order_id,
            event_id=scope.event_id,
            metadata={"registrationId": scope.registration_id, "reason": "superseded"},
        )
    return stale


# A confirmation already on its way when the provider's payment window ends still counts.
PAYMENT_EXPIRY_MARGIN_SECONDS = 120


def expire_stale_payments(
    session: Session, scope: ParticipantSession, adapter: PaymentAdapter | None
) -> list[UUID]:
    """P5-012: cancel this runner's orders whose payment was started and not finished within
    the provider's payment window (plus a margin), so an abandoned payment stops holding its
    photos. Runs whenever the runner's orders are read or changed; nothing else needs to see
    an abandoned payment end. A provider confirmation that arrives afterwards finds a
    cancelled attempt and is recorded as a capture to refund (P5-002). Call with the
    runner's order lock held."""
    window = None if adapter is None else adapter.payment_window_seconds
    if adapter is None or window is None:
        return []
    stale = (
        session.execute(
            text(
                """SELECT p.id, p.order_id
                   FROM marathon.payment_attempts p
                   JOIN marathon.orders o
                     ON o.organization_id=p.organization_id AND o.event_id=p.event_id
                    AND o.id=p.order_id
                   WHERE o.organization_id=:o AND o.event_id=:e AND o.registration_id=:r
                     AND o.status='pending' AND p.provider=:p
                     AND p.status IN ('initiated', 'pending')
                     AND p.created_at < clock_timestamp() - make_interval(secs => :age)
                   ORDER BY p.created_at, p.id
                   FOR UPDATE OF p, o"""
            ),
            {
                **_params(scope),
                "p": adapter.provider,
                "age": window + PAYMENT_EXPIRY_MARGIN_SECONDS,
            },
        )
        .mappings()
        .all()
    )
    for row in stale:
        keys = {**_params(scope), "a": row["id"], "id": row["order_id"]}
        session.execute(
            text(
                "UPDATE marathon.payment_attempts SET status='cancelled' "
                "WHERE organization_id=:o AND event_id=:e AND id=:a"
            ),
            keys,
        )
        session.execute(
            text(
                "UPDATE marathon.orders SET status='cancelled' "
                "WHERE organization_id=:o AND event_id=:e AND registration_id=:r "
                "AND id=:id AND status='pending'"
            ),
            keys,
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="order.payment_expired",
            resource_type="order",
            resource_id=row["order_id"],
            event_id=scope.event_id,
            metadata={"registrationId": scope.registration_id, "paymentAttemptId": row["id"]},
        )
    return [row["order_id"] for row in stale]


def expire_coupon_holds(
    session: Session, scope: ParticipantSession, adapter: PaymentAdapter | None, coupon_id: UUID
) -> None:
    """P5-013: cancel any runner's order holding this coupon whose payment was started and
    not finished within the provider's payment window (as expire_stale_payments does for
    the caller's own orders), so an abandoned payment page does not keep a capped or
    single-use coupon's use. Rows another transaction holds are skipped, never waited for,
    and keep their use for now. A confirmation arriving afterwards is recorded as a
    capture to refund (P5-002)."""
    window = None if adapter is None else adapter.payment_window_seconds
    if adapter is None or window is None:
        return
    stale = (
        session.execute(
            text(
                """SELECT p.id, p.order_id, o.registration_id
                   FROM marathon.coupon_redemptions r
                   JOIN marathon.orders o
                     ON o.organization_id=r.organization_id AND o.event_id=r.event_id
                    AND o.id=r.order_id
                   JOIN marathon.payment_attempts p
                     ON p.organization_id=o.organization_id AND p.event_id=o.event_id
                    AND p.order_id=o.id
                   WHERE r.organization_id=:o AND r.event_id=:e AND r.coupon_id=:c
                     AND r.released_at IS NULL AND o.status='pending' AND p.provider=:p
                     AND p.status IN ('initiated', 'pending')
                     AND p.created_at < clock_timestamp() - make_interval(secs => :age)
                   ORDER BY p.created_at, p.id
                   FOR UPDATE OF p, o SKIP LOCKED"""
            ),
            {
                "o": scope.organization_id,
                "e": scope.event_id,
                "c": coupon_id,
                "p": adapter.provider,
                "age": window + PAYMENT_EXPIRY_MARGIN_SECONDS,
            },
        )
        .mappings()
        .all()
    )
    for row in stale:
        keys = {
            "o": scope.organization_id,
            "e": scope.event_id,
            "a": row["id"],
            "id": row["order_id"],
        }
        session.execute(
            text(
                "UPDATE marathon.payment_attempts SET status='cancelled' "
                "WHERE organization_id=:o AND event_id=:e AND id=:a"
            ),
            keys,
        )
        session.execute(
            text(
                "UPDATE marathon.orders SET status='cancelled' "
                "WHERE organization_id=:o AND event_id=:e AND id=:id AND status='pending'"
            ),
            keys,
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="order.payment_expired",
            resource_type="order",
            resource_id=row["order_id"],
            event_id=scope.event_id,
            metadata={"registrationId": row["registration_id"], "paymentAttemptId": row["id"]},
        )


def return_url(context: AppContext, order_id: UUID) -> str:
    """Where the payment provider sends the runner's browser afterwards: the website's
    return page for this order. The page reads the order's state from this API and never
    trusts what the provider put in the address."""
    return f"{context.config.allowed_origin}/participant/orders/{order_id}/return"


def unavailable_lines(session: Session, scope: ParticipantSession, photos: list[UUID]) -> bool:
    return any(
        not session.scalar(
            text("SELECT marathon.photo_purchasable(:o, :e, :r, :p)"),
            {**_params(scope), "p": photo_id},
        )
        for photo_id in photos
    )


# ---------------------------------------------------------------------------------------
# Order views


def order_state(status: str, checkout_started: bool) -> OrderState:
    if status == "pending":
        return "awaiting_payment" if checkout_started else "pending"
    state: OrderState = status  # type: ignore[assignment]
    return state


def load_orders(
    session: Session, scope: ParticipantSession, order_id: UUID | None = None
) -> list[OrderView]:
    orders = (
        session.execute(
            text(
                """SELECT o.id, o.order_reference, o.status, o.currency, o.total_minor,
                          o.created_at, o.paid_at, (c.order_id IS NOT NULL) AS checkout_started,
                          coalesce(r.discount_minor, 0) AS discount_minor,
                          cp.name AS coupon_name, r.percent_off
                   FROM marathon.orders o
                   JOIN marathon.order_snapshots s
                     ON s.organization_id=o.organization_id AND s.event_id=o.event_id
                    AND s.order_id=o.id
                   LEFT JOIN marathon.order_checkouts c
                     ON c.organization_id=o.organization_id AND c.event_id=o.event_id
                    AND c.order_id=o.id
                   LEFT JOIN marathon.coupon_redemptions r
                     ON r.organization_id=o.organization_id AND r.event_id=o.event_id
                    AND r.order_id=o.id
                   LEFT JOIN marathon.coupons cp
                     ON cp.organization_id=r.organization_id AND cp.event_id=r.event_id
                    AND cp.id=r.coupon_id
                   WHERE o.organization_id=:o AND o.event_id=:e AND o.registration_id=:r
                     AND (CAST(:id AS uuid) IS NULL OR o.id = :id)
                   ORDER BY o.created_at DESC, o.id
                   LIMIT 100"""
            ),
            {**_params(scope), "id": order_id},
        )
        .mappings()
        .all()
    )
    if not orders:
        return []
    items: dict[UUID, list[OrderItemView]] = {row["id"]: [] for row in orders}
    for item in session.execute(
        text(
            """SELECT id, order_id, product_kind_snapshot AS product_kind, photo_id,
                      unit_price_minor, currency
               FROM marathon.order_items
               WHERE organization_id=:o AND event_id=:e AND registration_id=:r
                 AND order_id = ANY(:ids)
               ORDER BY product_kind_snapshot, photo_id NULLS FIRST, id"""
        ),
        {**_params(scope), "ids": list(items)},
    ).mappings():
        items[item["order_id"]].append(OrderItemView.model_validate(dict(item)))
    return [
        OrderView(
            id=row["id"],
            order_reference=row["order_reference"],
            state=order_state(row["status"], row["checkout_started"]),
            currency=row["currency"],
            total_minor=row["total_minor"],
            created_at=row["created_at"],
            paid_at=row["paid_at"],
            items=items[row["id"]],
            subtotal_minor=row["total_minor"] + row["discount_minor"],
            discount_minor=row["discount_minor"],
            coupon=(
                None
                if row["coupon_name"] is None
                else OrderCoupon(name=row["coupon_name"], percent_off=row["percent_off"])
            ),
        )
        for row in orders
    ]


def request_digest(
    items: Sequence[SinglePhotoItem | AllEventPhotosItem], coupon_code: str | None = None
) -> bytes:
    canonical = sorted(
        [item.product_kind, str(item.photo_id) if isinstance(item, SinglePhotoItem) else ""]
        for item in items
    )
    # P5-013: a retry with another coupon is another request. Orders without a coupon keep
    # their earlier digest.
    if coupon_code is not None:
        canonical.append(["coupon", coupon_code])
    return hashlib.sha256(json.dumps(canonical, separators=(",", ":")).encode()).digest()


# ---------------------------------------------------------------------------------------
# Participant routes


@router.get("/participant/orders", response_model=OrderList)
def list_orders(request: Request, context: ContextDep) -> OrderList:
    with participant_scope(request, context, mutation=False) as (session, scope):
        lock_registration(session, scope)
        expire_stale_payments(session, scope, payment_adapter(request.app, context.config))
        mode, _ = event_mode(session, scope)
        prices = active_prices(session, scope)
        account = merchant(session, scope) if mode == "paid" else None
        owns_all, _ = owned(session, scope)
        return OrderList(
            gallery_mode=mode,
            payments_ready=account is not None,
            owns_all_event_photos=owns_all,
            prices=[
                CatalogPrice(
                    product_kind=row["product_kind"],
                    currency=row["currency"],
                    price_minor=row["price_minor"],
                )
                for row in prices.values()
            ],
            orders=load_orders(session, scope),
        )


@router.get("/participant/orders/{order_id}", response_model=OrderView)
def get_order(order_id: UUID, request: Request, context: ContextDep) -> OrderView:
    with participant_scope(request, context, mutation=False) as (session, scope):
        lock_registration(session, scope)
        expire_stale_payments(session, scope, payment_adapter(request.app, context.config))
        found = load_orders(session, scope, order_id)
        if not found:
            raise denied(404)
        return found[0]


def grant_free_access(session: Session, scope: ParticipantSession) -> OrderCreated:
    granted = session.scalar(
        text(
            """INSERT INTO marathon.download_entitlements
                 (id, organization_id, event_id, registration_id, access_kind, grant_reason)
               VALUES (:id, :o, :e, :r, 'event_all', 'free_event')
               ON CONFLICT (organization_id, event_id, registration_id)
                 WHERE grant_reason = 'free_event' AND revoked_at IS NULL DO NOTHING
               RETURNING id"""
        ),
        {**_params(scope), "id": uuid4()},
    )
    if granted is not None:
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="entitlement.free_granted",
            resource_type="registration",
            resource_id=scope.registration_id,
            event_id=scope.event_id,
            metadata={"entitlementId": granted, "accessKind": "event_all"},
        )
    return OrderCreated(
        gallery_mode="free", order=None, access_granted=True, owned_photo_overlap=[]
    )


@router.post(
    "/participant/orders",
    response_model=OrderCreated,
    status_code=201,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def create_order(
    body: OrderCreate,
    request: Request,
    response: Response,
    context: ContextDep,
) -> OrderCreated | JSONResponse:
    try:
        if body.coupon_code is not None:
            precheck_code(request, context, body.coupon_code, body.order_id)
        return _create_order(body, request, response, context)
    except Refused as exc:
        return refusal(request, exc)


def precheck_code(request: Request, context: AppContext, raw: str, order_id: UUID) -> None:
    """P5-013: before the order's own transaction, check the wrong-code limit and whether
    the code exists, and record a wrong code, all under the runner's order lock in one
    transaction that commits before the lock is released. So parallel orders with guessed
    codes cannot get past coupons.FAILURE_LIMIT. A turned-off coupon counts as unknown.
    A retry of an order already placed replays it, and galleries that are closed or not
    sold are refused as before: neither is checked or counted here."""
    with participant_scope(request, context, mutation=True) as (session, scope):
        lock_registration(session, scope)
        mode, published = event_mode(session, scope)
        if not published or mode != "paid":
            return
        if session.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM marathon.order_snapshots WHERE organization_id=:o "
                "AND event_id=:e AND registration_id=:r AND order_id=:id)"
            ),
            {**_params(scope), "id": order_id},
        ):
            return
        if too_many_failures(session, scope):
            raise refused("coupon_rate_limited")
        code = normalize_code(raw)
        match = None if code is None else find_coupon(session, scope, code, lock=False)
        if match is not None and match.active:
            return
        note_failure(session, scope)
    raise refused("coupon_invalid")


def coupon_for(session: Session, scope: ParticipantSession, raw: str) -> CouponMatch:
    """The event's coupon with this code, its row locked for the order being placed. Only
    whether the code exists is checked here; see coupons.unusable for the rest."""
    if too_many_failures(session, scope):
        raise refused("coupon_rate_limited")
    code = normalize_code(raw)
    match = None if code is None else find_coupon(session, scope, code, lock=True)
    if match is None:
        raise refused("coupon_invalid")
    return match


def grant_order(session: Session, scope: ParticipantSession, order_id: UUID) -> None:
    """Purchase entitlements for every line of a paid order (the webhook's statement)."""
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
               WHERE organization_id=:o AND event_id=:e AND registration_id=:r
                 AND order_id=:order
               ON CONFLICT (source_order_item_id)
                 WHERE grant_reason = 'purchase' DO NOTHING"""
        ),
        {**_params(scope), "order": order_id},
    )


def _create_order(
    body: OrderCreate,
    request: Request,
    response: Response,
    context: AppContext,
) -> OrderCreated:
    singles = [item.photo_id for item in body.items if isinstance(item, SinglePhotoItem)]
    packages = [item for item in body.items if isinstance(item, AllEventPhotosItem)]
    if len(set(singles)) != len(singles) or len(packages) > 1:
        raise denied(422)
    with participant_scope(request, context, mutation=True) as (session, scope):
        lock_registration(session, scope)
        expire_stale_payments(session, scope, payment_adapter(request.app, context.config))
        mode, published = event_mode(session, scope)
        if not published:
            raise refused("gallery_closed")
        if mode == "free":
            response.status_code = 200
            return grant_free_access(session, scope)
        coupon_code = None if body.coupon_code is None else normalize_code(body.coupon_code)
        digest = request_digest(
            body.items, coupon_code if coupon_code is not None else body.coupon_code
        )
        replay = (
            session.execute(
                text(
                    """SELECT order_id, request_digest FROM marathon.order_snapshots
                       WHERE organization_id=:o AND event_id=:e AND registration_id=:r
                         AND order_id=:id"""
                ),
                {**_params(scope), "id": body.order_id},
            )
            .mappings()
            .one_or_none()
        )
        if replay is not None:
            if bytes(replay["request_digest"]) != digest:
                raise refused("order_id_reused")
            response.status_code = 200
            replayed = load_orders(session, scope, replay["order_id"])[0]
            return OrderCreated(
                gallery_mode=mode,
                order=replayed,
                # P5-013: a replayed order a coupon paid in full reports its access again.
                access_granted=(
                    replayed.state == "paid"
                    and replayed.total_minor == 0
                    and replayed.coupon is not None
                ),
                owned_photo_overlap=[],
            )
        if mode == "prepaid":
            raise refused("prepaid_gallery")
        account = merchant(session, scope)
        if account is None:
            raise refused("payments_not_ready")
        prices = active_prices(session, scope)
        kinds = {item.product_kind for item in body.items}
        if any(
            kind not in prices or prices[kind]["currency"] != account["currency"] for kind in kinds
        ):
            raise refused("price_unavailable")

        owns_all, owned_photos = owned(session, scope)
        if owns_all or owned_photos.intersection(singles):
            raise refused("already_owned")
        # P5-012: a package and single photos overlap too (the package covers every photo),
        # so neither can be ordered while a payment for the other is in progress.
        if overlaps_open_payment(session, scope, singles, bool(packages)):
            raise refused("in_open_order")
        if unavailable_lines(session, scope, singles):
            raise denied(404)
        coupon = None if body.coupon_code is None else coupon_for(session, scope, body.coupon_code)
        if coupon is not None:
            expire_coupon_holds(
                session, scope, payment_adapter(request.app, context.config), coupon.coupon_id
            )
        superseded = supersede_open_orders(
            session,
            scope,
            singles,
            bool(packages),
            None if coupon is None else coupon.coupon_id,
        )
        if coupon is not None and (reason := unusable(session, scope, coupon)) is not None:
            raise refused(reason)

        # An id already used by another runner or tenant fails the primary key: 409.
        order_id = body.order_id
        lines: list[tuple[UUID, Any, UUID | None]] = [
            (uuid4(), prices["single_photo"], photo_id) for photo_id in singles
        ] + [(uuid4(), prices["all_event_photos"], None) for _ in packages]
        subtotal = sum(int(price["price_minor"]) for _, price, _ in lines)
        eligible = discount = 0
        if coupon is not None:
            eligible = sum(
                int(price["price_minor"])
                for _, price, _ in lines
                if covers(coupon.applies_to, price["product_kind"])
            )
            if eligible <= 0:
                raise refused("coupon_not_applicable")
            discount = discount_for(eligible, coupon.percent_off)
        total = subtotal - discount
        session.execute(
            text(
                """INSERT INTO marathon.orders (id, organization_id, event_id, registration_id,
                     merchant_account_id, order_reference, currency, total_minor)
                   VALUES (:id, :o, :e, :r, :m, :ref, :cur, :total)"""
            ),
            {
                **_params(scope),
                "id": order_id,
                "m": account["merchant_account_id"],
                "ref": "MP-" + secrets.token_hex(8).upper(),
                "cur": account["currency"],
                "total": total,
            },
        )
        for line_id, price, line_photo in lines:
            session.execute(
                text(
                    """INSERT INTO marathon.order_items (id, organization_id, event_id,
                         registration_id, order_id, product_id, product_kind_snapshot,
                         photo_id, unit_price_minor, currency)
                       VALUES (:id, :o, :e, :r, :order, :product, :kind, :photo, :price, :cur)"""
                ),
                {
                    **_params(scope),
                    "id": line_id,
                    "order": order_id,
                    "product": price["id"],
                    "kind": price["product_kind"],
                    "photo": line_photo,
                    "price": price["price_minor"],
                    "cur": price["currency"],
                },
            )
        if coupon is not None:
            # Before the snapshot, which checks the discount against the lines (0033).
            session.execute(
                text(
                    """INSERT INTO marathon.coupon_redemptions (organization_id, event_id,
                         coupon_id, coupon_code_id, registration_id, order_id, percent_off,
                         applies_to, eligible_minor, discount_minor)
                       VALUES (:o, :e, :c, :k, :r, :order, :pct, :applies, :eligible,
                         :discount)"""
                ),
                {
                    **_params(scope),
                    "c": coupon.coupon_id,
                    "k": coupon.code_id,
                    "order": order_id,
                    "pct": coupon.percent_off,
                    "applies": coupon.applies_to,
                    "eligible": eligible,
                    "discount": discount,
                },
            )
        session.execute(
            text(
                """INSERT INTO marathon.order_snapshots (organization_id, event_id,
                     registration_id, order_id, merchant_account_id, provider,
                     provider_merchant_reference, item_ids, currency, total_minor,
                     request_digest)
                   VALUES (:o, :e, :r, :order, :m, :provider, :reference, :items, :cur,
                     :total, :digest)"""
            ),
            {
                **_params(scope),
                "order": order_id,
                "m": account["merchant_account_id"],
                "provider": account["provider"],
                "reference": account["provider_merchant_reference"],
                "items": [line_id for line_id, _, _ in lines],
                "cur": account["currency"],
                "total": total,
                "digest": digest,
            },
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="order.created",
            resource_type="order",
            resource_id=order_id,
            event_id=scope.event_id,
            metadata={
                "registrationId": scope.registration_id,
                "itemCount": len(lines),
                "totalMinor": total,
                "currency": str(account["currency"]).lower(),
                **(
                    {}
                    if coupon is None
                    else {"couponId": coupon.coupon_id, "discountMinor": discount}
                ),
            },
        )
        # P5-013: a coupon that covers the whole order unlocks it now, with no payment. The
        # database allows a paid order without a payment only in this case (0033).
        granted = False
        if coupon is not None and total == 0:
            granted = True
            session.execute(
                text(
                    "UPDATE marathon.orders SET status='paid', paid_at=clock_timestamp() "
                    "WHERE organization_id=:o AND event_id=:e AND registration_id=:r "
                    "AND id=:id AND status='pending'"
                ),
                {**_params(scope), "id": order_id},
            )
            grant_order(session, scope, order_id)
            record_audit(
                session,
                organization_id=scope.organization_id,
                actor_user_id=None,
                action="order.paid_by_coupon",
                resource_type="order",
                resource_id=order_id,
                event_id=scope.event_id,
                metadata={"registrationId": scope.registration_id, "couponId": coupon.coupon_id},
            )
        overlap = sorted(owned_photos, key=str) if packages else []
        return OrderCreated(
            gallery_mode=mode,
            order=load_orders(session, scope, order_id)[0],
            access_granted=granted,
            owned_photo_overlap=overlap,
            superseded_order_ids=superseded,
        )


@router.post(
    "/participant/orders/{order_id}/checkout",
    response_model=CheckoutView,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def checkout(order_id: UUID, request: Request, context: ContextDep) -> CheckoutView | JSONResponse:
    try:
        return _checkout(order_id, request, context)
    except Refused as exc:
        return refusal(request, exc)


def _resume(
    session: Session,
    scope: ParticipantSession,
    context: AppContext,
    adapter: PaymentAdapter | None,
    order_id: UUID,
) -> PaymentInstructions | None:
    """P5-012: the provider's payment page again for an order that awaits payment, so a
    runner who left it can finish. Nothing is stored or changed here."""
    if adapter is None:
        return None
    attempt = (
        session.execute(
            text(
                """SELECT p.id, p.merchant_account_id, p.amount_minor, p.currency,
                          p.created_at, p.provider_payment_reference,
                          s.provider_merchant_reference
                   FROM marathon.payment_attempts p
                   JOIN marathon.order_snapshots s
                     ON s.organization_id=p.organization_id AND s.event_id=p.event_id
                    AND s.order_id=p.order_id
                   WHERE p.organization_id=:o AND p.event_id=:e AND p.order_id=:id
                     AND s.registration_id=:r AND p.provider=:p
                     AND p.status IN ('initiated', 'pending')
                   ORDER BY p.created_at DESC LIMIT 1"""
            ),
            {**_params(scope), "id": order_id, "p": adapter.provider},
        )
        .mappings()
        .one_or_none()
    )
    if attempt is None:
        return None
    instructions = adapter.resume_payment(
        PaymentStart(
            organization_id=scope.organization_id,
            event_id=scope.event_id,
            order_id=order_id,
            payment_attempt_id=attempt["id"],
            merchant_account_id=attempt["merchant_account_id"],
            provider_merchant_reference=attempt["provider_merchant_reference"],
            amount_minor=attempt["amount_minor"],
            currency=attempt["currency"],
            success_url=return_url(context, order_id),
            failure_url=return_url(context, order_id),
            opened_at=attempt["created_at"],
        )
    )
    # Only the payment this attempt stores can pay the order (P5-002): an attempt opened by
    # another adapter (the free test adapter before P5-012) is not reopened here.
    if (
        instructions is None
        or instructions.provider_payment_reference != attempt["provider_payment_reference"]
    ):
        return None
    return instructions


def _checkout(order_id: UUID, request: Request, context: AppContext) -> CheckoutView:
    adapter = payment_adapter(request.app, context.config)
    with participant_scope(request, context, mutation=True) as (session, scope):
        lock_registration(session, scope)
        expire_stale_payments(session, scope, adapter)
        order = (
            session.execute(
                text(
                    """SELECT o.id, o.status, o.merchant_account_id, o.total_minor, o.currency,
                              s.provider_merchant_reference,
                              (c.order_id IS NOT NULL) AS checkout_started
                       FROM marathon.orders o
                       JOIN marathon.order_snapshots s
                         ON s.organization_id=o.organization_id AND s.event_id=o.event_id
                        AND s.order_id=o.id
                       LEFT JOIN marathon.order_checkouts c
                         ON c.organization_id=o.organization_id AND c.event_id=o.event_id
                        AND c.order_id=o.id
                       WHERE o.organization_id=:o AND o.event_id=:e AND o.registration_id=:r
                         AND o.id=:id
                       FOR UPDATE OF o"""
                ),
                {**_params(scope), "id": order_id},
            )
            .mappings()
            .one_or_none()
        )
        if order is None:
            raise denied(404)
        # Idempotent: a started or finished checkout reports its state and changes nothing.
        # (P5-013: an order a 100% coupon paid is reported as paid here.)
        if order["checkout_started"] or order["status"] != "pending":
            state = order_state(order["status"], order["checkout_started"])
            again = (
                _resume(session, scope, context, adapter, order_id)
                if state == "awaiting_payment"
                else None
            )
            return CheckoutView(
                order_id=order_id,
                state=state,
                payment_url=None if again is None else again.payment_url,
                payment_fields=None if again is None else again.payment_fields,
            )
        mode, published = event_mode(session, scope)
        if not published:
            raise refused("gallery_closed")
        if mode != "paid":
            raise refused("gallery_mode_changed")
        account = merchant(session, scope)
        if account is None or account["merchant_account_id"] != order["merchant_account_id"]:
            raise refused("payments_not_ready")
        if adapter is None or adapter.provider != account["provider"]:
            raise refused("payments_not_ready")
        # P5-013: lock the order's coupon first, as a redemption does, so another runner
        # cannot take this order's use while its checkout is being started.
        session.execute(
            text(
                """SELECT c.id FROM marathon.coupons c
                   JOIN marathon.coupon_redemptions r
                     ON r.organization_id=c.organization_id AND r.event_id=c.event_id
                    AND r.coupon_id=c.id
                   WHERE r.organization_id=:o AND r.event_id=:e AND r.order_id=:id
                     AND r.released_at IS NULL
                   FOR UPDATE OF c"""
            ),
            {**_params(scope), "id": order_id},
        )
        # A coupon order holds its coupon use only for a while before checkout.
        if session.scalar(
            text(
                """SELECT EXISTS (
                     SELECT 1 FROM marathon.coupon_redemptions r
                     JOIN marathon.orders o ON o.organization_id=r.organization_id
                      AND o.event_id=r.event_id AND o.id=r.order_id
                     WHERE r.organization_id=:o AND r.event_id=:e AND r.order_id=:id
                       AND r.released_at IS NULL
                       AND o.created_at < clock_timestamp() - make_interval(mins => :hold))"""
            ),
            {**_params(scope), "id": order_id, "hold": HOLD_MINUTES},
        ):
            raise refused("coupon_hold_expired")
        lines = (
            session.execute(
                text(
                    """SELECT product_kind_snapshot AS kind, photo_id FROM marathon.order_items
                   WHERE organization_id=:o AND event_id=:e AND registration_id=:r
                     AND order_id=:id"""
                ),
                {**_params(scope), "id": order_id},
            )
            .mappings()
            .all()
        )
        owns_all, owned_photos = owned(session, scope)
        if owns_all or any(
            line["kind"] == "single_photo" and line["photo_id"] in owned_photos for line in lines
        ):
            raise refused("already_owned")
        # P5-012: another order of this runner may have started payment since this one
        # was placed; paying both could charge the same photo twice.
        if overlaps_open_payment(
            session,
            scope,
            [line["photo_id"] for line in lines if line["kind"] == "single_photo"],
            any(line["kind"] == "all_event_photos" for line in lines),
        ):
            raise refused("in_open_order")
        # A staff rejection, unpublication or deletion after the order was placed wins.
        if unavailable_lines(
            session, scope, [line["photo_id"] for line in lines if line["kind"] == "single_photo"]
        ):
            raise refused("item_unavailable")
        session.execute(
            text(
                "INSERT INTO marathon.order_checkouts (organization_id, event_id, order_id) "
                "VALUES (:o, :e, :id)"
            ),
            {**_params(scope), "id": order_id},
        )
        # P5-002: open the provider payment under the same lock. The attempt id goes to the
        # provider as metadata; nothing is granted until its verified callback.
        attempt_id = uuid4()
        instructions = adapter.start_payment(
            PaymentStart(
                organization_id=scope.organization_id,
                event_id=scope.event_id,
                order_id=order_id,
                payment_attempt_id=attempt_id,
                merchant_account_id=order["merchant_account_id"],
                provider_merchant_reference=order["provider_merchant_reference"],
                amount_minor=order["total_minor"],
                currency=order["currency"],
                success_url=return_url(context, order_id),
                failure_url=return_url(context, order_id),
            )
        )
        session.execute(
            text(
                """INSERT INTO marathon.payment_attempts
                     (id, organization_id, event_id, order_id, merchant_account_id, provider,
                      provider_payment_reference, amount_minor, currency, status)
                   VALUES (:a, :o, :e, :id, :m, :p, :ref, :amount, :currency, 'pending')"""
            ),
            {
                **_params(scope),
                "a": attempt_id,
                "id": order_id,
                "m": order["merchant_account_id"],
                "p": adapter.provider,
                "ref": instructions.provider_payment_reference,
                "amount": order["total_minor"],
                "currency": order["currency"],
            },
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="order.checkout_started",
            resource_type="order",
            resource_id=order_id,
            event_id=scope.event_id,
            metadata={"registrationId": scope.registration_id},
        )
        return CheckoutView(
            order_id=order_id,
            state="awaiting_payment",
            payment_url=instructions.payment_url,
            payment_fields=instructions.payment_fields,
        )


# ---------------------------------------------------------------------------------------
# Organizer gallery mode (billing capability: owners, admins, assigned billing members)


def _read_mode(session: Session, org: UUID, event_id: UUID) -> GalleryModeView:
    row = (
        session.execute(
            text(
                "SELECT e.gallery_mode, coalesce(g.prepaid, false) AS prepaid "
                "FROM marathon.events e LEFT JOIN marathon.event_gallery_settings g "
                "ON g.organization_id=e.organization_id AND g.event_id=e.id "
                "WHERE e.organization_id=:o AND e.id=:e"
            ),
            {"o": org, "e": event_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404)
    return GalleryModeView(
        event_id=event_id, mode=gallery_mode(row["gallery_mode"], row["prepaid"])
    )


@router.get("/organizer/events/{event_id}/gallery-mode", response_model=GalleryModeView)
def get_gallery_mode(event_id: UUID, actor: StaffDep, context: ContextDep) -> GalleryModeView:
    org, _ = event_scope(context, actor, event_id, "billing")
    with context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        return _read_mode(session, org, event_id)


@router.put("/organizer/events/{event_id}/gallery-mode", response_model=GalleryModeView)
def set_gallery_mode(
    event_id: UUID, body: GalleryModeUpdate, actor: StaffDep, context: ContextDep
) -> GalleryModeView:
    org, _ = event_scope(context, actor, event_id, "billing")
    with mapped_db_errors(), context.db.tenant(org) as session:
        # Re-authorize inside the write transaction.
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        before = _read_mode(session, org, event_id)
        if before.mode == body.mode:
            return before
        values = {"o": org, "e": event_id, "p": body.mode == "prepaid"}
        session.execute(
            text("UPDATE marathon.events SET gallery_mode=:g WHERE organization_id=:o AND id=:e"),
            {**values, "g": "free" if body.mode == "free" else "paid"},
        )
        session.execute(
            text(
                """INSERT INTO marathon.event_gallery_settings (organization_id, event_id, prepaid)
                   VALUES (:o, :e, :p)
                   ON CONFLICT (organization_id, event_id)
                   DO UPDATE SET prepaid = EXCLUDED.prepaid, updated_at = clock_timestamp()"""
            ),
            values,
        )
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="event.gallery_mode_changed",
            resource_type="event",
            resource_id=event_id,
            event_id=event_id,
            metadata={"fromMode": before.mode, "toMode": body.mode},
        )
        return _read_mode(session, org, event_id)
