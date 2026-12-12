"""P5-013 coupon rules shared by the runner's order routes and the organizer's coupon routes.

Codes are case-insensitive: spaces and hyphens are dropped and letters upper-cased before a
code is stored or looked up. A code is never written to logs, audit records or error
bodies. The database (migration 0033) enforces every rule again under the coupon's row
lock; the checks here give the runner a precise reason first.
"""

import secrets
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from marathon_api.models import ParticipantSession

AppliesTo = Literal["single_photo", "all_event_photos", "any"]
CouponReason = Literal[
    "coupon_invalid",
    "coupon_expired",
    "coupon_used_up",
    "coupon_already_used",
    "coupon_not_applicable",
    "coupon_rate_limited",
]

PERCENTS = frozenset(range(10, 101, 10))
# No 0/O or 1/I, so a code read aloud or from paper is not mistyped.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SHARED_CODE_LENGTH = 8
SINGLE_USE_CODE_LENGTH = 10
MIN_TYPED_CODE_LENGTH = 6
MAX_SINGLE_USE_CODES = 1000
# Wrong codes a runner may try per window before code checks stop for a while.
FAILURE_LIMIT = 10
FAILURE_WINDOW_MINUTES = 60
# An order that never started checkout stops holding its coupon use after this long
# (the same interval as marathon.coupon_redemption_holds).
HOLD_MINUTES = 30


def normalize_code(raw: str) -> str | None:
    code = "".join(raw.split()).replace("-", "").upper()
    if 4 <= len(code) <= 32 and code.isascii() and code.isalnum():
        return code
    return None


def generate_code(length: int) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def discount_for(eligible_minor: int, percent_off: int) -> int:
    """The runner pays the rest, so the discount rounds down."""
    return eligible_minor * percent_off // 100


def covers(applies_to: str, product_kind: str) -> bool:
    return applies_to == "any" or applies_to == product_kind


@dataclass(frozen=True)
class CouponMatch:
    coupon_id: UUID
    code_id: UUID
    name: str
    percent_off: int
    applies_to: AppliesTo
    single_use: bool
    max_uses: int | None
    active: bool
    expired: bool


def _scope(scope: ParticipantSession) -> dict[str, UUID]:
    return {"o": scope.organization_id, "e": scope.event_id, "r": scope.registration_id}


def too_many_failures(session: Session, scope: ParticipantSession) -> bool:
    count = session.scalar(
        text(
            "SELECT count(*) FROM marathon.coupon_code_failures "
            "WHERE organization_id=:o AND event_id=:e AND registration_id=:r "
            "AND failed_at > clock_timestamp() - make_interval(mins => :window)"
        ),
        {**_scope(scope), "window": FAILURE_WINDOW_MINUTES},
    )
    return int(count or 0) >= FAILURE_LIMIT


def note_failure(session: Session, scope: ParticipantSession) -> None:
    """Record a wrong code for the runner. The code itself is not stored."""
    session.execute(
        text(
            "INSERT INTO marathon.coupon_code_failures (organization_id, event_id, "
            "registration_id) VALUES (:o, :e, :r)"
        ),
        _scope(scope),
    )


def find_coupon(
    session: Session, scope: ParticipantSession, code: str, *, lock: bool
) -> CouponMatch | None:
    """The coupon of this event with this (normalized) code. With lock, the coupon row is
    locked, so the use checks below hold until the order is written."""
    row = (
        session.execute(
            text(
                """SELECT c.id AS coupon_id, k.id AS code_id, c.name, c.percent_off,
                          c.applies_to, c.single_use, c.max_uses, c.active,
                          (c.expires_at IS NOT NULL AND c.expires_at <= clock_timestamp())
                            AS expired
                   FROM marathon.coupon_codes k
                   JOIN marathon.coupons c
                     ON c.organization_id=k.organization_id AND c.event_id=k.event_id
                    AND c.id=k.coupon_id
                   WHERE k.organization_id=:o AND k.event_id=:e AND k.code=:code"""
                + (" FOR UPDATE OF c" if lock else "")
            ),
            {**_scope(scope), "code": code},
        )
        .mappings()
        .one_or_none()
    )
    return None if row is None else CouponMatch(**row)


_HOLDS = (
    "r.released_at IS NULL "
    "AND marathon.coupon_redemption_holds(r.organization_id, r.event_id, r.order_id)"
)
_NOT_OWN_UNSTARTED = (
    " AND NOT (r.registration_id=:r AND EXISTS (SELECT 1 FROM marathon.orders o "
    "WHERE o.organization_id=r.organization_id AND o.event_id=r.event_id AND o.id=r.order_id "
    "AND o.status='pending' AND NOT EXISTS (SELECT 1 FROM marathon.order_checkouts c "
    "WHERE c.organization_id=o.organization_id AND c.event_id=o.event_id "
    "AND c.order_id=o.id)))"
)


def unusable(
    session: Session,
    scope: ParticipantSession,
    match: CouponMatch,
    *,
    ignore_own_unstarted: bool = False,
) -> CouponReason | None:
    """Why this runner cannot use the coupon now, or None. An inactive coupon reads as an
    unknown code. With ignore_own_unstarted, the runner's own orders that never started
    checkout do not count: placing an order with the coupon cancels them first."""
    if not match.active:
        return "coupon_invalid"
    if match.expired:
        return "coupon_expired"
    keys = {**_scope(scope), "c": match.coupon_id, "k": match.code_id}
    holds = _HOLDS + (_NOT_OWN_UNSTARTED if ignore_own_unstarted else "")
    if session.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM marathon.coupon_redemptions r "
            "WHERE r.organization_id=:o AND r.event_id=:e AND r.coupon_id=:c "
            f"AND r.registration_id=:r AND {holds})"
        ),
        keys,
    ):
        return "coupon_already_used"
    if match.single_use and session.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM marathon.coupon_redemptions r "
            f"WHERE r.organization_id=:o AND r.event_id=:e AND r.coupon_code_id=:k AND {holds})"
        ),
        keys,
    ):
        return "coupon_used_up"
    if match.max_uses is not None:
        held = session.scalar(
            text(
                "SELECT count(*) FROM marathon.coupon_redemptions r "
                f"WHERE r.organization_id=:o AND r.event_id=:e AND r.coupon_id=:c AND {holds}"
            ),
            keys,
        )
        if int(held or 0) >= match.max_uses:
            return "coupon_used_up"
    return None
