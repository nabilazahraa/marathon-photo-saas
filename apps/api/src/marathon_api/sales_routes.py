"""P5-014 organizer sales insights, searchable orders and order details (read only).

Every route needs the billing capability on the event (owners, admins, assigned billing
members); photographers and other roles see no financial data (FR-PAY-07). Runner names and
bibs are shown to everyone with that capability; the runner's email only to owners and
admins (owner decision, nabilazahraa, 13 December 2026), and searching by email likewise.

Dates are days in the event's time zone. Sales figures count orders paid in the range (by
paid time); the order list and the status counts use the time the order was placed. Refunds
count once the provider confirmed them, as on P5-003's sales view. Payment provider
references never leave the server. Refunds are still requested through P5-003's route.

Included by routers/entitlements.py, next to the P5-003 organizer sales routes.
"""

from datetime import date
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.auth import authorize_event, membership
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.entitlements_routes import _refunds
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.schemas_sales import (
    SalesCouponSummary,
    SalesCurrencySummary,
    SalesDay,
    SalesOrderDetail,
    SalesOrderLine,
    SalesOrderPage,
    SalesOrderRow,
    SalesPayment,
    SalesRunner,
    SalesStatusCount,
    SalesStatusFilter,
    SalesSummary,
)

router = APIRouter()

ORDER_PAGE_DEFAULT = 25
ORDER_PAGE_MAX = 100
ORDER_OFFSET_MAX = 100_000
SEARCH_MAX = 100
PAID = ("paid", "partially_refunded", "refunded")
STATUS_GROUPS: dict[str, tuple[str, ...]] = {
    "paid": ("paid",),
    "refunded": ("partially_refunded", "refunded"),
    "unpaid": ("pending", "failed", "cancelled"),
}
EMAIL_ROLES = {"owner", "admin"}
# Dates outside this window are refused: no event sells photos there, and it keeps every
# range small enough to chart.
DATE_MIN = date(2000, 1, 1)
DATE_MAX = date(2100, 12, 31)

DateFrom = Annotated[date | None, Query(alias="from")]
DateTo = Annotated[date | None, Query(alias="to")]

_REFUNDED = """(SELECT coalesce(sum(r.amount_minor), 0) FROM marathon.refunds r
                 WHERE r.organization_id=o.organization_id AND r.event_id=o.event_id
                   AND r.order_id=o.id AND r.status='succeeded')"""
_COUPON_JOIN = """LEFT JOIN marathon.coupon_redemptions cr
                    ON cr.organization_id=o.organization_id AND cr.event_id=o.event_id
                   AND cr.order_id=o.id
                  LEFT JOIN marathon.coupons cp
                    ON cp.organization_id=cr.organization_id AND cp.event_id=cr.event_id
                   AND cp.id=cr.coupon_id"""
# The day an order was paid, in the event's time zone.
_PAID_DAY = "(coalesce(o.paid_at, o.created_at) AT TIME ZONE :tz)::date"
# Orders paid in the range, as a CTE every summary query starts from.
_PAID = f"""WITH paid AS (
    SELECT o.id, o.organization_id, o.event_id, o.currency, o.total_minor, o.registration_id,
           {_PAID_DAY} AS day,
           coalesce(cr.discount_minor, 0) AS discount_minor, cr.coupon_id,
           cr.percent_off AS coupon_percent_off, cp.name AS coupon_name,
           {_REFUNDED} AS refunded_minor
    FROM marathon.orders o
    {_COUPON_JOIN}
    WHERE o.organization_id=:o AND o.event_id=:e
      AND o.status IN ('paid', 'partially_refunded', 'refunded')
      AND (CAST(:date_from AS date) IS NULL OR {_PAID_DAY} >= CAST(:date_from AS date))
      AND (CAST(:date_to AS date) IS NULL OR {_PAID_DAY} <= CAST(:date_to AS date))
)"""
_PLACED_IN_RANGE = """(CAST(:date_from AS date) IS NULL
       OR (o.created_at AT TIME ZONE :tz)::date >= CAST(:date_from AS date))
  AND (CAST(:date_to AS date) IS NULL
       OR (o.created_at AT TIME ZONE :tz)::date <= CAST(:date_to AS date))"""


def _zone(name: str | None) -> str:
    """The event's IANA time zone, or UTC when it is missing or unknown."""
    try:
        return ZoneInfo(name or "UTC").key
    except (ZoneInfoNotFoundError, ValueError):
        return "UTC"


def _range(date_from: date | None, date_to: date | None) -> None:
    for day in (date_from, date_to):
        if day is not None and not DATE_MIN <= day <= DATE_MAX:
            raise denied(422)
    if date_from and date_to and date_from > date_to:
        raise denied(422)


def _open(context: Any, actor: Any, event_id: UUID) -> UUID:
    org, _ = event_scope(context, actor, event_id, "billing")
    return org


def _authorize(session: Session, actor: Any, org: UUID, event_id: UUID) -> tuple[str, bool]:
    member = membership(session, actor, org)
    event = authorize_event(session, member, event_id, "billing")
    return _zone(event.timezone_name), member.role in EMAIL_ROLES


def _like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/organizer/events/{event_id}/sales/summary", response_model=SalesSummary)
def sales_summary(
    event_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    date_from: DateFrom = None,
    date_to: DateTo = None,
) -> SalesSummary:
    _range(date_from, date_to)
    org = _open(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        tz, _ = _authorize(session, actor, org, event_id)
        params = {"o": org, "e": event_id, "tz": tz, "date_from": date_from, "date_to": date_to}
        totals = session.execute(
            text(
                f"""{_PAID}
                SELECT currency, count(*) AS orders, sum(total_minor) AS sales,
                       sum(refunded_minor) AS refunded, sum(discount_minor) AS discount
                FROM paid GROUP BY currency ORDER BY currency"""
            ),
            params,
        ).mappings()
        lines: dict[tuple[str, str], dict[str, int]] = {
            (row["currency"], row["kind"]): {
                "sold": int(row["sold"]),
                "list_minor": int(row["list_minor"]),
            }
            for row in session.execute(
                text(
                    f"""{_PAID}
                    SELECT i.currency, i.product_kind_snapshot AS kind, count(*) AS sold,
                           sum(i.unit_price_minor) AS list_minor
                    FROM paid p JOIN marathon.order_items i
                      ON i.organization_id=p.organization_id AND i.event_id=p.event_id
                     AND i.order_id=p.id
                    GROUP BY i.currency, i.product_kind_snapshot"""
                ),
                params,
            ).mappings()
        }
        days: dict[str, list[SalesDay]] = {}
        for row in session.execute(
            text(
                f"""{_PAID}
                SELECT currency, day, count(*) AS orders, sum(total_minor) AS sales
                FROM paid GROUP BY currency, day ORDER BY currency, day"""
            ),
            params,
        ).mappings():
            days.setdefault(row["currency"], []).append(
                SalesDay(day=row["day"], orders=row["orders"], sales_minor=int(row["sales"]))
            )
        currencies = []
        for row in totals:
            currency, orders = row["currency"], int(row["orders"])
            sales, refunded = int(row["sales"]), int(row["refunded"])
            none = {"sold": 0, "list_minor": 0}
            photo = lines.get((currency, "single_photo"), none)
            package = lines.get((currency, "all_event_photos"), none)
            currencies.append(
                SalesCurrencySummary(
                    currency=currency,
                    paid_orders=orders,
                    sales_minor=sales,
                    refunded_minor=refunded,
                    net_minor=sales - refunded,
                    discount_minor=int(row["discount"]),
                    # Rounded half up to the minor unit.
                    average_order_minor=(2 * sales + orders) // (2 * orders) if orders else 0,
                    photos_sold=photo["sold"],
                    packages_sold=package["sold"],
                    photo_list_minor=photo["list_minor"],
                    package_list_minor=package["list_minor"],
                    days=days.get(currency, []),
                )
            )
        coupons = [
            SalesCouponSummary(
                coupon_id=row["coupon_id"],
                name=row["coupon_name"],
                percent_off=row["percent_off"],
                currency=row["currency"],
                paid_orders=row["orders"],
                discount_minor=int(row["discount"]),
                sales_minor=int(row["sales"]),
            )
            for row in session.execute(
                text(
                    f"""{_PAID}
                    SELECT coupon_id, coupon_name, max(coupon_percent_off) AS percent_off,
                           currency, count(*) AS orders, sum(discount_minor) AS discount,
                           sum(total_minor) AS sales
                    FROM paid WHERE coupon_id IS NOT NULL
                    GROUP BY coupon_id, coupon_name, currency
                    ORDER BY count(*) DESC, coupon_name"""
                ),
                params,
            ).mappings()
        ]
        buyers = session.scalar(
            text(f"{_PAID} SELECT count(DISTINCT registration_id) FROM paid"), params
        )
        registered = session.scalar(
            text(
                "SELECT count(*) FROM marathon.registrations "
                "WHERE organization_id=:o AND event_id=:e AND status='active'"
            ),
            params,
        )
        accepted = session.scalar(
            text(
                "SELECT coalesce(sum(photo_delta), 0) FROM marathon.photo_usage_events "
                "WHERE organization_id=:o AND event_id=:e"
            ),
            params,
        )
        statuses = [
            SalesStatusCount(status=row["status"], orders=row["orders"])
            for row in session.execute(
                text(
                    f"""SELECT o.status, count(*) AS orders FROM marathon.orders o
                    WHERE o.organization_id=:o AND o.event_id=:e AND {_PLACED_IN_RANGE}
                    GROUP BY o.status ORDER BY o.status"""
                ),
                params,
            ).mappings()
        ]
        return SalesSummary(
            event_id=event_id,
            timezone=tz,
            date_from=date_from,
            date_to=date_to,
            currencies=currencies,
            buyers=int(buyers or 0),
            registered_runners=int(registered or 0),
            coupons=coupons,
            statuses=statuses,
            accepted_photos=int(accepted or 0),
        )


_ROW = f"""SELECT o.id, o.order_reference, o.status, o.currency, o.total_minor, o.created_at,
                 o.paid_at, g.bib_number, g.display_name,
                 CASE WHEN :show_email THEN g.email_normalized END AS email,
                 cp.name AS coupon_name, cr.percent_off AS coupon_percent_off,
                 coalesce(cr.discount_minor, 0) AS discount_minor,
                 {_REFUNDED} AS refunded_minor,
                 (SELECT count(*) FROM marathon.order_items i
                   WHERE i.organization_id=o.organization_id AND i.event_id=o.event_id
                     AND i.order_id=o.id AND i.product_kind_snapshot='single_photo') AS photos,
                 (SELECT count(*) FROM marathon.order_items i
                   WHERE i.organization_id=o.organization_id AND i.event_id=o.event_id
                     AND i.order_id=o.id AND i.product_kind_snapshot='all_event_photos')
                   AS packages
          FROM marathon.orders o
          JOIN marathon.registrations g
            ON g.organization_id=o.organization_id AND g.event_id=o.event_id
           AND g.id=o.registration_id
          {_COUPON_JOIN}"""


def _row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "order_reference": row["order_reference"],
        "status": row["status"],
        "currency": row["currency"],
        "total_minor": row["total_minor"],
        "refunded_minor": int(row["refunded_minor"]),
        "discount_minor": int(row["discount_minor"]),
        "coupon_name": row["coupon_name"],
        "coupon_percent_off": row["coupon_percent_off"],
        "created_at": row["created_at"],
        "paid_at": row["paid_at"],
        "photos": int(row["photos"]),
        "packages": int(row["packages"]),
        "runner": SalesRunner(
            bib_number=row["bib_number"], display_name=row["display_name"], email=row["email"]
        ),
    }


@router.get("/organizer/events/{event_id}/sales/orders", response_model=SalesOrderPage)
def sales_orders(
    event_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    q: Annotated[str | None, Query(max_length=SEARCH_MAX)] = None,
    status: SalesStatusFilter = "all",
    date_from: DateFrom = None,
    date_to: DateTo = None,
    limit: Annotated[int, Query(ge=1, le=ORDER_PAGE_MAX)] = ORDER_PAGE_DEFAULT,
    offset: Annotated[int, Query(ge=0, le=ORDER_OFFSET_MAX)] = 0,
) -> SalesOrderPage:
    _range(date_from, date_to)
    org = _open(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        tz, show_email = _authorize(session, actor, org, event_id)
        search = (q or "").strip()
        if any(ord(c) < 32 or ord(c) == 127 for c in search):
            raise denied(422)
        where = [f"o.organization_id=:o AND o.event_id=:e AND {_PLACED_IN_RANGE}"]
        params: dict[str, Any] = {
            "o": org,
            "e": event_id,
            "tz": tz,
            "date_from": date_from,
            "date_to": date_to,
            "show_email": show_email,
            "limit": limit,
            "offset": offset,
        }
        if status != "all":
            where.append("o.status = ANY(:statuses)")
            params["statuses"] = list(STATUS_GROUPS[status])
        if search:
            matches = [
                "o.order_reference ILIKE :prefix ESCAPE '\\'",
                "g.bib_number ILIKE :prefix ESCAPE '\\'",
                "g.display_name ILIKE :contains ESCAPE '\\'",
            ]
            if show_email:
                matches.append("g.email_normalized ILIKE :contains ESCAPE '\\'")
            where.append("(" + " OR ".join(matches) + ")")
            params["prefix"] = _like(search) + "%"
            params["contains"] = "%" + _like(search) + "%"
        clause = " AND ".join(where)
        total = session.scalar(
            text(
                f"""SELECT count(*) FROM marathon.orders o
                JOIN marathon.registrations g
                  ON g.organization_id=o.organization_id AND g.event_id=o.event_id
                 AND g.id=o.registration_id
                WHERE {clause}"""
            ),
            params,
        )
        rows = session.execute(
            text(
                f"""{_ROW} WHERE {clause}
                ORDER BY o.created_at DESC, o.id DESC LIMIT :limit OFFSET :offset"""
            ),
            params,
        ).mappings()
        return SalesOrderPage(
            total=int(total or 0),
            limit=limit,
            offset=offset,
            orders=[SalesOrderRow(**_row(row)) for row in rows],
        )


@router.get("/organizer/events/{event_id}/sales/orders/{order_id}", response_model=SalesOrderDetail)
def sales_order(
    event_id: UUID, order_id: UUID, actor: StaffDep, context: ContextDep
) -> SalesOrderDetail:
    org = _open(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        _, show_email = _authorize(session, actor, org, event_id)
        params = {"o": org, "e": event_id, "order": order_id, "show_email": show_email}
        row = (
            session.execute(
                text(f"{_ROW} WHERE o.organization_id=:o AND o.event_id=:e AND o.id=:order"),
                params,
            )
            .mappings()
            .first()
        )
        if row is None:
            raise denied(404)
        lines = [
            SalesOrderLine(**line)
            for line in session.execute(
                text(
                    """SELECT i.id, i.product_kind_snapshot AS product_kind, i.photo_id,
                              i.unit_price_minor,
                              EXISTS (SELECT 1 FROM marathon.refund_lines l
                                      JOIN marathon.refunds r ON r.id = l.refund_id
                                      WHERE l.organization_id=i.organization_id
                                        AND l.order_item_id=i.id
                                        AND r.status IN ('requested','pending','succeeded'))
                                AS refunded
                       FROM marathon.order_items i
                       WHERE i.organization_id=:o AND i.event_id=:e AND i.order_id=:order
                       ORDER BY i.product_kind_snapshot, i.created_at, i.id"""
                ),
                params,
            ).mappings()
        ]
        payments = [
            SalesPayment(**payment)
            for payment in session.execute(
                text(
                    """SELECT provider, status, amount_minor, captured_minor, currency,
                              created_at
                       FROM marathon.payment_attempts
                       WHERE organization_id=:o AND event_id=:e AND order_id=:order
                       ORDER BY created_at"""
                ),
                params,
            ).mappings()
        ]
        refunds = _refunds(session, org, event_id, [order_id])[order_id]
        return SalesOrderDetail(**_row(row), lines=lines, payments=payments, refunds=refunds)
