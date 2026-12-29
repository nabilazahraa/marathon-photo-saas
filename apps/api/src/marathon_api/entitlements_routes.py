"""P5-003 entitled downloads, organizer sales and refunds.

Participant routes take scope only from the verified participant session (as P5-001).
Downloads last until the gallery closes (owner decision, 7 December 2026): a link is
issued only while the event is published, and the database download guard (0023) checks
the same. The all-event package covers the runner's photos matched or published later. A
photo that is paid for stays downloadable while its match is being re-checked or selfie search
is paused, and after the runner withdraws face consent; a refund, deletion or rejected match
still stops it, and so does a staff email correction for a photo only the earlier face found
(P6-054, P6-055, migrations 0037 and 0038).

Signed links come from S3Storage.presign_get through a storage scoped to the runner's own
organization and event, whose client is a session of the download role (P5-007) narrowed to
that event's originals. Without S3 storage or the download role, downloads answer 503.
Tests may install a signer in environment=test only. Links and object keys are never
logged, stored or put in audit metadata.

Organizer routes need the billing capability (owners, admins, assigned billing members);
photographers and other roles see no financial data (FR-PAY-07). A refund is requested
here and changes state only when the provider confirms it through the verified webhook.

Exposed to main.py through routers/entitlements.py (P4-P6 shared contract).
"""

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors, unavailable
from marathon_api.orders_routes import Refused, _params, participant_scope, refusal, refused
from marathon_api.payments import RefundStart, payment_adapter
from marathon_api.schemas_entitlements import (
    DownloadLink,
    EntitlementList,
    EntitlementView,
    EventSales,
    PlatformUsage,
    RefundCreate,
    RefundView,
    SalesLineView,
    SalesOrderView,
    SalesTotal,
)
from marathon_api.settings import Settings
from marathon_api.storage import S3Storage, create_storage

router = APIRouter(prefix="/v1")

# Signed original links live at most this long ("a few minutes").
DOWNLOAD_LINK_SECONDS = 120
SALES_ORDER_LIMIT = 500


class DownloadSigner(Protocol):
    def presign_get(
        self, key: str, *, expires_in: int, content_type: str, download_name: str
    ) -> str: ...


def download_name(photo_id: UUID) -> str:
    """P5-010: the saved file's name comes from the photo ID, never the uploader's filename."""
    return f"marathon-photo-{photo_id.hex[:12]}"


def download_signer(
    app: FastAPI, context: AppContext, organization_id: UUID, event_id: UUID
) -> DownloadSigner | None:
    installed: DownloadSigner | None = getattr(app.state, "download_signer", None)
    if installed is not None:
        return installed
    settings = context.config
    if settings.object_storage_backend != "s3" or not settings.download_role_arn:
        return None
    try:
        storage = create_storage(settings, organization_id, event_id, purpose="download")
    except Exception:
        raise unavailable() from None
    if not isinstance(storage, S3Storage):
        return None
    return storage


def install_download_signer(app: FastAPI, settings: Settings, signer: DownloadSigner) -> None:
    """Tests only: sign downloads with this signer."""
    if settings.environment != "test":
        raise RuntimeError("Injected download signers are test-only")
    app.state.download_signer = signer


def _gallery_open(session: Session, organization_id: UUID, event_id: UUID) -> bool:
    return bool(
        session.scalar(
            text(
                "SELECT status = 'published' FROM marathon.events "
                "WHERE organization_id=:o AND id=:e"
            ),
            {"o": organization_id, "e": event_id},
        )
    )


LIVE_ENTITLEMENT = """e.organization_id=:o AND e.event_id=:e AND e.registration_id=:r
    AND e.revoked_at IS NULL AND e.valid_from <= now()
    AND (e.valid_until IS NULL OR e.valid_until > now())"""

# Photos the bought package still covers although the gallery does not show them now.
PACKAGE_KEPT_PHOTOS = f"""SELECT m.photo_id FROM marathon.photo_registration_matches m
    WHERE m.organization_id=:o AND m.event_id=:e AND m.registration_id=:r
      AND NOT marathon.photo_purchasable(:o, :e, :r, m.photo_id)
      AND EXISTS (SELECT 1 FROM marathon.download_entitlements e
        WHERE {LIVE_ENTITLEMENT} AND e.access_kind='event_all'
          AND marathon.photo_downloadable(:o, :e, :r, m.photo_id, e.id))
    ORDER BY m.photo_id"""


# ---------------------------------------------------------------------------------------
# Participant


@router.get("/participant/entitlements", response_model=EntitlementList)
def list_entitlements(request: Request, context: ContextDep) -> EntitlementList:
    with participant_scope(request, context, mutation=False) as (session, scope):
        rows = session.execute(
            text(
                f"""SELECT e.id, e.access_kind, e.photo_id, e.grant_reason, e.valid_until
                    FROM marathon.download_entitlements e WHERE {LIVE_ENTITLEMENT}
                    ORDER BY e.access_kind, e.created_at"""
            ),
            _params(scope),
        ).mappings()
        entitlements = [EntitlementView(**row) for row in rows]
        kept: list[UUID] = []
        if any(e.access_kind == "event_all" for e in entitlements):
            kept = list(session.scalars(text(PACKAGE_KEPT_PHOTOS), _params(scope)))
        return EntitlementList(
            gallery_open=_gallery_open(session, scope.organization_id, scope.event_id),
            entitlements=entitlements,
            package_photo_ids=kept,
        )


@router.post(
    "/participant/photos/{photo_id}/download",
    response_model=DownloadLink,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def download(photo_id: UUID, request: Request, context: ContextDep) -> DownloadLink | JSONResponse:
    try:
        return _download(photo_id, request, context)
    except Refused as exc:
        return refusal(request, exc)


def _download(photo_id: UUID, request: Request, context: AppContext) -> DownloadLink:
    with participant_scope(request, context, mutation=True) as (session, scope):
        params = {**_params(scope), "p": photo_id}
        if not _gallery_open(session, scope.organization_id, scope.event_id):
            raise refused("gallery_closed")
        # Deleted photos are invisible under the 0017 policies; others' matches never count.
        original = (
            session.execute(
                text(
                    f"""SELECT ph.original_object_key, ph.mime_type, e.id AS entitlement_id
                        FROM marathon.download_entitlements e
                        JOIN marathon.photos ph ON ph.organization_id = e.organization_id
                         AND ph.event_id = e.event_id AND ph.id = :p
                        WHERE {LIVE_ENTITLEMENT}
                          AND marathon.photo_downloadable(:o, :e, :r, :p, e.id)
                        ORDER BY (e.access_kind = 'photo') DESC, e.created_at LIMIT 1"""
                ),
                params,
            )
            .mappings()
            .one_or_none()
        )
        if original is None:
            raise denied(404)
        entitlement = original["entitlement_id"]
        signer = download_signer(request.app, context, scope.organization_id, scope.event_id)
        if signer is None:
            raise unavailable()
        issued = datetime.now(UTC)
        expires = issued + timedelta(seconds=DOWNLOAD_LINK_SECONDS)
        try:
            url = signer.presign_get(
                original["original_object_key"],
                expires_in=DOWNLOAD_LINK_SECONDS,
                content_type=original["mime_type"],
                download_name=download_name(photo_id),
            )
        except Exception:
            raise unavailable() from None
        session.execute(
            text(
                """INSERT INTO marathon.download_events
                     (organization_id, event_id, registration_id, photo_id, entitlement_id,
                      issued_at, signed_url_expires_at)
                   VALUES (:o, :e, :r, :p, :ent, :issued, :expires)"""
            ),
            {**params, "ent": entitlement, "issued": issued, "expires": expires},
        )
        record_audit(
            session,
            organization_id=scope.organization_id,
            actor_user_id=None,
            action="photo.download_issued",
            resource_type="photo",
            resource_id=photo_id,
            event_id=scope.event_id,
            metadata={"registrationId": scope.registration_id, "entitlementId": entitlement},
        )
        return DownloadLink(url=url, expires_at=expires)


# ---------------------------------------------------------------------------------------
# Organizer sales and refunds (billing capability)


def _billing(context: AppContext, actor: Any, event_id: UUID) -> UUID:
    org, _ = event_scope(context, actor, event_id, "billing")
    return org


def _refunds(
    session: Session, org: UUID, event_id: UUID, order_ids: list[UUID]
) -> dict[UUID, list[RefundView]]:
    found: dict[UUID, list[RefundView]] = {order_id: [] for order_id in order_ids}
    if not order_ids:
        return found
    rows = session.execute(
        text(
            """SELECT r.id, r.order_id, r.status, r.amount_minor, p.currency, r.created_at,
                      coalesce(array_agg(l.order_item_id ORDER BY l.order_item_id)
                               FILTER (WHERE l.order_item_id IS NOT NULL), '{}') AS items
               FROM marathon.refunds r
               JOIN marathon.payment_attempts p
                 ON p.organization_id=r.organization_id AND p.event_id=r.event_id
                AND p.id=r.payment_attempt_id
               LEFT JOIN marathon.refund_lines l ON l.refund_id=r.id
               WHERE r.organization_id=:o AND r.event_id=:e AND r.order_id = ANY(:ids)
               GROUP BY r.id, p.currency ORDER BY r.created_at"""
        ),
        {"o": org, "e": event_id, "ids": order_ids},
    ).mappings()
    for row in rows:
        found[row["order_id"]].append(
            RefundView(
                id=row["id"],
                order_id=row["order_id"],
                status=row["status"],
                amount_minor=row["amount_minor"],
                currency=row["currency"],
                order_item_ids=list(row["items"]),
                created_at=row["created_at"],
            )
        )
    return found


@router.get("/organizer/events/{event_id}/orders", response_model=EventSales)
def event_sales(event_id: UUID, actor: StaffDep, context: ContextDep) -> EventSales:
    org = _billing(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        rows = (
            session.execute(
                text(
                    """SELECT o.id, o.order_reference, g.bib_number, o.status, o.currency,
                          o.total_minor, o.created_at, o.paid_at,
                          cp.name AS coupon_name, cr.percent_off AS coupon_percent_off,
                          coalesce(cr.discount_minor, 0) AS discount_minor,
                          (SELECT count(*) FROM marathon.order_items i
                            WHERE i.organization_id=o.organization_id AND i.event_id=o.event_id
                              AND i.order_id=o.id) AS item_count,
                          (SELECT coalesce(sum(r.amount_minor), 0) FROM marathon.refunds r
                            WHERE r.organization_id=o.organization_id AND r.event_id=o.event_id
                              AND r.order_id=o.id AND r.status='succeeded') AS refunded_minor
                   FROM marathon.orders o
                   JOIN marathon.registrations g
                     ON g.organization_id=o.organization_id AND g.event_id=o.event_id
                    AND g.id=o.registration_id
                   LEFT JOIN marathon.coupon_redemptions cr
                     ON cr.organization_id=o.organization_id AND cr.event_id=o.event_id
                    AND cr.order_id=o.id
                   LEFT JOIN marathon.coupons cp
                     ON cp.organization_id=cr.organization_id AND cp.event_id=cr.event_id
                    AND cp.id=cr.coupon_id
                   WHERE o.organization_id=:o AND o.event_id=:e
                   ORDER BY o.created_at DESC LIMIT :limit"""
                ),
                {"o": org, "e": event_id, "limit": SALES_ORDER_LIMIT},
            )
            .mappings()
            .all()
        )
        refunds = _refunds(session, org, event_id, [row["id"] for row in rows])
        lines: dict[UUID, list[SalesLineView]] = {row["id"]: [] for row in rows}
        if rows:
            for line in session.execute(
                text(
                    """SELECT i.order_id, i.id, i.product_kind_snapshot AS product_kind,
                              i.unit_price_minor,
                              EXISTS (SELECT 1 FROM marathon.refund_lines l
                                      JOIN marathon.refunds r ON r.id = l.refund_id
                                      WHERE l.organization_id=i.organization_id
                                        AND l.order_item_id=i.id
                                        AND r.status IN ('requested','pending','succeeded'))
                                AS refunded
                       FROM marathon.order_items i
                       WHERE i.organization_id=:o AND i.event_id=:e AND i.order_id = ANY(:ids)
                       ORDER BY i.product_kind_snapshot, i.id"""
                ),
                {"o": org, "e": event_id, "ids": list(lines)},
            ).mappings():
                lines[line["order_id"]].append(
                    SalesLineView(
                        id=line["id"],
                        product_kind=line["product_kind"],
                        unit_price_minor=line["unit_price_minor"],
                        refunded=line["refunded"],
                    )
                )
        # Totals over every paid or refunded order, not just the listed page.
        totals = (
            session.execute(
                text(
                    """SELECT o.currency, count(*) AS paid,
                              coalesce(sum(o.total_minor), 0) AS gross,
                              coalesce(sum((SELECT coalesce(sum(r.amount_minor), 0)
                                FROM marathon.refunds r
                                WHERE r.organization_id=o.organization_id
                                  AND r.event_id=o.event_id AND r.order_id=o.id
                                  AND r.status='succeeded')), 0) AS refunded
                       FROM marathon.orders o
                       WHERE o.organization_id=:o AND o.event_id=:e
                         AND o.status IN ('paid', 'partially_refunded', 'refunded')
                       GROUP BY o.currency ORDER BY o.currency"""
                ),
                {"o": org, "e": event_id},
            )
            .mappings()
            .all()
        )
        order_count = session.scalar(
            text("SELECT count(*) FROM marathon.orders WHERE organization_id=:o AND event_id=:e"),
            {"o": org, "e": event_id},
        )
        accepted = session.scalar(
            text(
                "SELECT coalesce(sum(photo_delta), 0) FROM marathon.photo_usage_events "
                "WHERE organization_id=:o AND event_id=:e"
            ),
            {"o": org, "e": event_id},
        )
        return EventSales(
            event_id=event_id,
            totals=[
                SalesTotal(
                    currency=total["currency"],
                    paid_orders=total["paid"],
                    gross_minor=int(total["gross"]),
                    refunded_minor=int(total["refunded"]),
                    net_minor=int(total["gross"]) - int(total["refunded"]),
                )
                for total in totals
            ],
            orders=[
                SalesOrderView(**row, refunds=refunds[row["id"]], lines=lines[row["id"]])
                for row in rows
            ],
            orders_truncated=int(order_count or 0) > len(rows),
            platform_usage=PlatformUsage(accepted_photos=int(accepted or 0)),
        )


@router.post(
    "/organizer/events/{event_id}/orders/{order_id}/refunds",
    response_model=RefundView,
    status_code=201,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def create_refund(
    event_id: UUID,
    order_id: UUID,
    body: RefundCreate,
    request: Request,
    actor: StaffDep,
    context: ContextDep,
) -> RefundView | JSONResponse:
    try:
        return _create_refund(event_id, order_id, body, request, actor, context)
    except Refused as exc:
        return refusal(request, exc)


def _create_refund(
    event_id: UUID,
    order_id: UUID,
    body: RefundCreate,
    request: Request,
    actor: Any,
    context: AppContext,
) -> RefundView:
    org = _billing(context, actor, event_id)
    adapter = payment_adapter(request.app, context.config)
    with mapped_db_errors(), context.db.tenant(org) as session:
        member = membership(session, actor, org)
        authorize_event(session, member, event_id, "billing")
        keys = {"o": org, "e": event_id, "order": order_id}
        registration = session.scalar(
            text(
                "SELECT registration_id FROM marathon.orders "
                "WHERE organization_id=:o AND event_id=:e AND id=:order"
            ),
            keys,
        )
        if registration is None:
            raise denied(404)
        # The webhook's lock order: per-runner advisory lock, then the attempt and order rows.
        session.execute(
            text(
                "SELECT pg_catalog.pg_advisory_xact_lock("
                "pg_catalog.hashtextextended('p5-order:' || :r, 0))"
            ),
            {"r": str(registration)},
        )
        order = (
            session.execute(
                text(
                    """SELECT o.id, o.status, o.registration_id, o.currency, o.total_minor,
                              EXISTS (SELECT 1 FROM marathon.coupon_redemptions cr
                                      WHERE cr.organization_id=o.organization_id
                                        AND cr.event_id=o.event_id AND cr.order_id=o.id)
                                AS has_coupon,
                              p.id AS attempt_id, p.provider, p.merchant_account_id,
                              p.provider_payment_reference,
                              (SELECT m.provider_merchant_reference
                               FROM marathon.merchant_accounts m
                               WHERE m.organization_id=p.organization_id
                                 AND m.id=p.merchant_account_id) AS merchant_reference
                       FROM marathon.orders o
                       JOIN marathon.payment_attempts p
                         ON p.organization_id=o.organization_id AND p.event_id=o.event_id
                        AND p.order_id=o.id AND p.status='succeeded'
                       WHERE o.organization_id=:o AND o.event_id=:e AND o.id=:order
                       FOR UPDATE OF o, p"""
                ),
                keys,
            )
            .mappings()
            .one_or_none()
        )
        if order is None:
            raise denied(404)
        if order["status"] not in ("paid", "partially_refunded"):
            raise refused("order_not_refundable")
        if adapter is None or adapter.provider != order["provider"]:
            raise refused("payments_not_ready")
        # Lines not covered by a live refund.
        lines = (
            session.execute(
                text(
                    """SELECT i.id, i.unit_price_minor FROM marathon.order_items i
                       WHERE i.organization_id=:o AND i.event_id=:e AND i.order_id=:order
                         AND NOT EXISTS (
                           SELECT 1 FROM marathon.refund_lines l
                           JOIN marathon.refunds r ON r.id = l.refund_id
                           WHERE l.organization_id=i.organization_id AND l.order_item_id=i.id
                             AND r.status IN ('requested', 'pending', 'succeeded'))
                       ORDER BY i.id"""
                ),
                keys,
            )
            .mappings()
            .all()
        )
        available = {line["id"]: line["unit_price_minor"] for line in lines}
        wanted = (
            list(available)
            if body.order_item_ids is None
            else list(dict.fromkeys(body.order_item_ids))
        )
        if not wanted:
            raise refused("nothing_to_refund")
        if any(item not in available for item in wanted):
            # Another order's line, or one already refunded.
            raise refused("nothing_to_refund")
        amount = sum(available[item] for item in wanted)
        if order["has_coupon"]:
            # P5-013: lines carry list prices, not what the coupon order cost, so a coupon
            # order is refunded whole, for what was paid (also enforced by 0033).
            if set(wanted) != set(available) or order["status"] != "paid":
                raise refused("coupon_full_refund_only")
            amount = int(order["total_minor"])
        if amount <= 0:
            raise refused("nothing_to_refund")
        refund_id = uuid4()
        reference = adapter.request_refund(
            RefundStart(
                organization_id=org,
                event_id=event_id,
                refund_id=refund_id,
                merchant_account_id=order["merchant_account_id"],
                provider_payment_reference=order["provider_payment_reference"],
                amount_minor=amount,
                currency=order["currency"],
                provider_merchant_reference=order["merchant_reference"] or "",
            )
        )
        session.execute(
            text(
                """INSERT INTO marathon.refunds
                     (id, organization_id, event_id, order_id, payment_attempt_id,
                      provider_refund_reference, amount_minor, status)
                   VALUES (:id, :o, :e, :order, :a, :ref, :amount, 'pending')"""
            ),
            {**keys, "id": refund_id, "a": order["attempt_id"], "ref": reference, "amount": amount},
        )
        for item in wanted:
            session.execute(
                text(
                    """INSERT INTO marathon.refund_lines
                         (organization_id, event_id, refund_id, order_id, order_item_id,
                          amount_minor)
                       VALUES (:o, :e, :id, :order, :item, :amount)"""
                ),
                {**keys, "id": refund_id, "item": item, "amount": available[item]},
            )
        created = session.scalar(
            text("SELECT created_at FROM marathon.refunds WHERE organization_id=:o AND id=:id"),
            {**keys, "id": refund_id},
        )
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="refund.requested",
            resource_type="order",
            resource_id=order_id,
            event_id=event_id,
            metadata={
                "refundId": refund_id,
                "amountMinor": amount,
                "currency": order["currency"].lower(),
                "lines": len(wanted),
            },
        )
        return RefundView(
            id=refund_id,
            order_id=order_id,
            status="pending",
            amount_minor=amount,
            currency=order["currency"],
            order_item_ids=sorted(wanted),
            created_at=created,
        )
