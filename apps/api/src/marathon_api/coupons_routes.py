"""P5-013 organizer coupons and the runner's coupon check.

Organizer routes need the billing capability for the event (owners, admins and assigned
billing members, as for prices). Codes are shown to the organizer who made them and are
never written to audit records or logs. The runner's check only reports what a coupon
gives; the order prices it again when it is placed (orders_routes).

Exposed to main.py through routers/orders.py.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.context import AppContext
from marathon_api.coupons import (
    MIN_TYPED_CODE_LENGTH,
    SHARED_CODE_LENGTH,
    SINGLE_USE_CODE_LENGTH,
    find_coupon,
    generate_code,
    normalize_code,
    note_failure,
    too_many_failures,
    unusable,
)
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.orders_routes import (
    Refused,
    event_mode,
    expire_coupon_holds,
    expire_stale_payments,
    lock_registration,
    participant_scope,
    refusal,
)
from marathon_api.payments import payment_adapter
from marathon_api.schemas_coupons import (
    CouponCheck,
    CouponCodeList,
    CouponCodeView,
    CouponCreate,
    CouponList,
    CouponQuote,
    CouponUpdate,
    CouponView,
)

# No prefix: routers/orders.py includes this router into its own /v1 router.
router = APIRouter()

# Counts per coupon: orders paid (or refunded later) and unpaid orders still holding a use.
_COUPONS = """
SELECT c.id, c.name, c.percent_off, c.applies_to, c.single_use, c.max_uses, c.expires_at,
       c.active, c.created_at,
       (SELECT count(*) FROM marathon.coupon_codes k
         WHERE k.organization_id=c.organization_id AND k.coupon_id=c.id) AS code_count,
       (SELECT min(k.code) FROM marathon.coupon_codes k
         WHERE k.organization_id=c.organization_id AND k.coupon_id=c.id
           AND NOT c.single_use) AS code,
       (SELECT count(*) FROM marathon.coupon_redemptions r
          JOIN marathon.orders o ON o.organization_id=r.organization_id
           AND o.event_id=r.event_id AND o.id=r.order_id
         WHERE r.organization_id=c.organization_id AND r.coupon_id=c.id
           AND r.released_at IS NULL
           AND o.status IN ('paid', 'partially_refunded', 'refunded')) AS used,
       (SELECT count(*) FROM marathon.coupon_redemptions r
          JOIN marathon.orders o ON o.organization_id=r.organization_id
           AND o.event_id=r.event_id AND o.id=r.order_id
         WHERE r.organization_id=c.organization_id AND r.coupon_id=c.id
           AND r.released_at IS NULL AND o.status = 'pending'
           AND marathon.coupon_redemption_holds(r.organization_id, r.event_id, r.order_id))
         AS reserved
FROM marathon.coupons c
WHERE c.organization_id=:o AND c.event_id=:e
"""
MAX_LISTED_COUPONS = 200


def _view(row: Any) -> CouponView:
    return CouponView(
        id=row["id"],
        name=row["name"],
        percent_off=row["percent_off"],
        applies_to=row["applies_to"],
        kind="single_use" if row["single_use"] else "shared",
        code=row["code"],
        code_count=row["code_count"],
        max_uses=row["max_uses"],
        expires_at=row["expires_at"],
        active=row["active"],
        used=row["used"],
        reserved=row["reserved"],
        created_at=row["created_at"],
    )


def _one(session: Session, org: UUID, event_id: UUID, coupon_id: UUID) -> CouponView:
    row = (
        session.execute(text(_COUPONS + " AND c.id=:c"), {"o": org, "e": event_id, "c": coupon_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404)
    return _view(row)


def _billing(context: AppContext, actor: Any, event_id: UUID) -> UUID:
    org, _ = event_scope(context, actor, event_id, "billing")
    return org


@router.get("/organizer/events/{event_id}/coupons", response_model=CouponList)
def list_coupons(event_id: UUID, actor: StaffDep, context: ContextDep) -> CouponList:
    org = _billing(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        rows = session.execute(
            text(_COUPONS + " ORDER BY c.created_at DESC, c.id LIMIT :limit"),
            {"o": org, "e": event_id, "limit": MAX_LISTED_COUPONS},
        ).mappings()
        return CouponList(coupons=[_view(row) for row in rows])


@router.post("/organizer/events/{event_id}/coupons", response_model=CouponView, status_code=201)
def create_coupon(
    event_id: UUID, body: CouponCreate, actor: StaffDep, context: ContextDep
) -> CouponView:
    code: str | None = None
    if body.code is not None:
        code = normalize_code(body.code)
        # Typed codes are at least 6 characters, so they are not easily guessed.
        if code is None or len(code) < MIN_TYPED_CODE_LENGTH:
            raise denied(422)
    if body.expires_at is not None and body.expires_at <= datetime.now(UTC):
        raise denied(422)
    org = _billing(context, actor, event_id)
    try:
        with mapped_db_errors(), context.db.tenant(org) as session:
            member = membership(session, actor, org)
            authorize_event(session, member, event_id, "billing")
            coupon_id = uuid4()
            session.execute(
                text(
                    """INSERT INTO marathon.coupons (id, organization_id, event_id, name,
                         percent_off, applies_to, single_use, max_uses, expires_at,
                         created_by_membership_id)
                       VALUES (:id, :o, :e, :name, :pct, :applies, :single, :max, :expires,
                         :member)"""
                ),
                {
                    "id": coupon_id,
                    "o": org,
                    "e": event_id,
                    "name": body.name.strip(),
                    "pct": body.percent_off,
                    "applies": body.applies_to,
                    "single": body.kind == "single_use",
                    "max": body.max_uses,
                    "expires": body.expires_at,
                    "member": member.id,
                },
            )
            single = body.kind == "single_use"
            target = int(body.count or 0) if single else 1
            made = 0
            # Generated codes that collide with another code of the event are drawn again;
            # a typed shared code that is taken is refused.
            for _ in range(5):
                if single:
                    wanted = list(
                        {generate_code(SINGLE_USE_CODE_LENGTH) for _ in range(target - made)}
                    )
                else:
                    wanted = [code or generate_code(SHARED_CODE_LENGTH)]
                inserted = session.scalars(
                    text(
                        """INSERT INTO marathon.coupon_codes (organization_id, event_id,
                             coupon_id, code)
                           SELECT :o, :e, :c, x FROM unnest(CAST(:codes AS text[])) x
                           ON CONFLICT (organization_id, event_id, code) DO NOTHING
                           RETURNING id"""
                    ),
                    {"o": org, "e": event_id, "c": coupon_id, "codes": wanted},
                ).all()
                made += len(inserted)
                if made >= target or code is not None:
                    break
            if made < target:
                raise denied(409)
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="coupon.created",
                resource_type="coupon",
                resource_id=coupon_id,
                event_id=event_id,
                metadata={
                    "percentOff": body.percent_off,
                    "appliesTo": body.applies_to,
                    "kind": body.kind,
                    "codeCount": made,
                },
            )
            return _one(session, org, event_id, coupon_id)
    except IntegrityError:
        raise denied(409) from None


@router.put("/organizer/events/{event_id}/coupons/{coupon_id}", response_model=CouponView)
def update_coupon(
    event_id: UUID, coupon_id: UUID, body: CouponUpdate, actor: StaffDep, context: ContextDep
) -> CouponView:
    org = _billing(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        changed = session.scalar(
            text(
                "UPDATE marathon.coupons SET active=:active, updated_at=clock_timestamp() "
                "WHERE organization_id=:o AND event_id=:e AND id=:c AND active <> :active "
                "RETURNING id"
            ),
            {"o": org, "e": event_id, "c": coupon_id, "active": body.active},
        )
        if changed is not None:
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="coupon.turned_on" if body.active else "coupon.turned_off",
                resource_type="coupon",
                resource_id=coupon_id,
                event_id=event_id,
            )
        return _one(session, org, event_id, coupon_id)


@router.get("/organizer/events/{event_id}/coupons/{coupon_id}/codes", response_model=CouponCodeList)
def list_codes(
    event_id: UUID, coupon_id: UUID, actor: StaffDep, context: ContextDep
) -> CouponCodeList:
    org = _billing(context, actor, event_id)
    with mapped_db_errors(), context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        _one(session, org, event_id, coupon_id)
        rows = session.execute(
            text(
                """SELECT k.code,
                          CASE WHEN bool_or(o.status IN ('paid', 'partially_refunded',
                                                         'refunded')) THEN 'used'
                               WHEN bool_or(o.status = 'pending') THEN 'reserved'
                               ELSE 'unused' END AS status
                   FROM marathon.coupon_codes k
                   LEFT JOIN marathon.coupon_redemptions r
                     ON r.organization_id=k.organization_id AND r.coupon_code_id=k.id
                    AND r.released_at IS NULL
                    AND marathon.coupon_redemption_holds(r.organization_id, r.event_id,
                                                         r.order_id)
                   LEFT JOIN marathon.orders o
                     ON o.organization_id=r.organization_id AND o.event_id=r.event_id
                    AND o.id=r.order_id
                   WHERE k.organization_id=:o AND k.event_id=:e AND k.coupon_id=:c
                   GROUP BY k.code ORDER BY k.code"""
            ),
            {"o": org, "e": event_id, "c": coupon_id},
        ).mappings()
        return CouponCodeList(
            coupon_id=coupon_id,
            codes=[CouponCodeView(code=row["code"], status=row["status"]) for row in rows],
        )


@router.post(
    "/participant/coupons/check",
    response_model=CouponQuote,
    responses={409: {"description": "Refused; the body carries a reason code"}},
)
def check_coupon(
    body: CouponCheck, request: Request, context: ContextDep
) -> CouponQuote | JSONResponse:
    """What a code gives this runner now. A wrong code counts against the runner's limit
    and is committed with the refusal."""
    with participant_scope(request, context, mutation=True) as (session, scope):
        lock_registration(session, scope)
        mode, published = event_mode(session, scope)
        if not published:
            return refusal(request, Refused("gallery_closed"))
        if mode != "paid":
            return refusal(request, Refused("gallery_mode_changed"))
        if too_many_failures(session, scope):
            return refusal(request, Refused("coupon_rate_limited"))
        code = normalize_code(body.code)
        match = None if code is None else find_coupon(session, scope, code, lock=False)
        # Answer as placing the order would: abandoned payments end first, and the runner's
        # own unstarted orders, which the order would replace, do not count.
        adapter = payment_adapter(request.app, context.config)
        expire_stale_payments(session, scope, adapter)
        if match is not None:
            expire_coupon_holds(session, scope, adapter, match.coupon_id)
        reason = (
            "coupon_invalid"
            if match is None
            else unusable(session, scope, match, ignore_own_unstarted=True)
        )
        if reason == "coupon_invalid":
            note_failure(session, scope)
        if reason is not None or match is None:
            return refusal(request, Refused(reason or "coupon_invalid"))
        return CouponQuote(
            name=match.name, percent_off=match.percent_off, applies_to=match.applies_to
        )
