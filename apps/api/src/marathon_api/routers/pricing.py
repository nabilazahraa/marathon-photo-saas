"""Pricing and usage/allowance visibility (P2-011; FR-PAY-02, FR-ORG-07, FR-BIL-01..03).

Uses the `billing` capability: owners, admins, and billing members assigned to the
event. Photographers and viewers are refused. Organizers keep all photo sales; the
platform fee comes only from the admin-managed fee contract. No rate is defaulted here.
"""

from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import authorize_event, membership
from marathon_api.database import mutation_timeouts
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import PhotoProduct
from marathon_api.onboarding import _lock_identity
from marathon_api.schemas import (
    FeeContractSummary,
    PriceList,
    PriceView,
    PricingUpdate,
    UsageView,
)

router = APIRouter(prefix="/v1/organizer")
KINDS = {"single_photo": "single_photo", "all_event_photos": "all_event_photos"}

# Ledger, registrations, contract and live billing authority share one statement
# snapshot. A concurrent fee edit/reversal cannot mix two different usage views.
USAGE_SQL = """SELECT
  (SELECT coalesce(sum(photo_delta),0) FROM marathon.photo_usage_events
    WHERE organization_id=:o AND event_id=:e) AS photos,
  (SELECT count(*) FROM marathon.registrations
    WHERE organization_id=:o AND event_id=:e AND status='active') AS runners,
  c.id AS contract_id,c.status,c.participant_tier_limit,c.registered_participant_count,
  c.fixed_fee_minor,c.included_unique_photo_count,c.per_extra_photo_minor,c.currency
FROM marathon.events e
JOIN marathon.organizations o ON o.id=e.organization_id AND o.status='active'
JOIN marathon.organization_memberships m ON m.organization_id=o.id
LEFT JOIN marathon.event_fee_contracts c ON c.organization_id=e.organization_id AND c.event_id=e.id
WHERE e.organization_id=:o AND e.id=:e AND m.user_id=:actor AND m.status='active'
  AND (m.role IN ('owner','admin') OR (m.role='billing' AND EXISTS (
    SELECT 1 FROM marathon.event_staff_assignments a
    WHERE a.organization_id=:o AND a.event_id=:e AND a.membership_id=m.id AND a.status='active')))
"""


def allowance_warning(
    photos: int, included: int
) -> Literal["none", "warning", "notice", "exceeded"]:
    # Owner decision (21 Nov 2026): zero/zero has no notice, positive/zero
    # is exceeded, and reversals clear it. No percentage or float division.
    if photos > included:
        return "exceeded"
    if included > 0 and photos == included:
        return "notice"
    if included > 0 and photos * 5 >= included * 4:
        return "warning"
    return "none"


def _active_prices(session: Session, org: UUID, event_id: UUID) -> PriceList:
    rows = session.scalars(
        select(PhotoProduct)
        .where(
            PhotoProduct.organization_id == org,
            PhotoProduct.event_id == event_id,
            PhotoProduct.active.is_(True),
        )
        .order_by(PhotoProduct.product_kind)
    )
    return PriceList(items=[PriceView.model_validate(row) for row in rows])


@router.get("/events/{event_id}/pricing", response_model=PriceList)
def get_pricing(event_id: UUID, actor: StaffDep, context: ContextDep) -> PriceList:
    org, _ = event_scope(context, actor, event_id, "billing")
    with context.db.tenant(org) as session:
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        return _active_prices(session, org, event_id)


@router.put("/events/{event_id}/pricing", response_model=PriceList)
def set_pricing(
    event_id: UUID, body: PricingUpdate, actor: StaffDep, context: ContextDep
) -> PriceList:
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise denied(422)
    org, _ = event_scope(context, actor, event_id, "billing")
    with mapped_db_errors(), context.db.tenant(org) as session:
        # Re-authorize inside the write transaction.
        authorize_event(session, membership(session, actor, org), event_id, "billing")
        for field, value in changes.items():
            kind = KINDS[field]
            current = session.scalar(
                select(PhotoProduct)
                .where(
                    PhotoProduct.organization_id == org,
                    PhotoProduct.event_id == event_id,
                    PhotoProduct.product_kind == kind,
                    PhotoProduct.active.is_(True),
                )
                .with_for_update()
            )
            if (
                current is not None
                and value is not None
                and (current.price_minor, current.currency)
                == (value["price_minor"], value["currency"])
            ):
                continue
            # Deactivate first, then insert: keeps one active price per kind and full history.
            if current is not None:
                session.execute(
                    update(PhotoProduct).where(PhotoProduct.id == current.id).values(active=False)
                )
            metadata: dict[str, bool | int | UUID | str] = {
                "kind": kind,
                "active": value is not None,
            }
            if value is not None:
                session.execute(
                    insert(PhotoProduct).values(
                        id=uuid4(),
                        organization_id=org,
                        event_id=event_id,
                        product_kind=kind,
                        currency=value["currency"],
                        price_minor=value["price_minor"],
                        active=True,
                    )
                )
                metadata |= {
                    "priceMinor": value["price_minor"],
                    "currency": value["currency"].lower(),
                }
            record_audit(
                session,
                organization_id=org,
                actor_user_id=actor.user_id,
                action="price.changed",
                resource_type="event",
                resource_id=event_id,
                event_id=event_id,
                metadata=metadata,
            )
        session.expire_all()
        return _active_prices(session, org, event_id)


@router.get("/events/{event_id}/usage", response_model=UsageView)
def get_usage(event_id: UUID, actor: StaffDep, context: ContextDep) -> UsageView:
    org, _ = event_scope(context, actor, event_id, "billing")
    # Read-only: verified identity SHARE lock and timeouts, but no mutation
    # admission slot, so polling usage cannot starve staff writes.
    with mapped_db_errors(), context.db.tenant(org) as session:
        mutation_timeouts(session)
        _lock_identity(context.db, session, actor, org)
        counts = (
            session.execute(text(USAGE_SQL), {"o": org, "e": event_id, "actor": actor.user_id})
            .mappings()
            .one_or_none()
        )
        if counts is None:
            raise denied(404)
        contract = FeeContractSummary.model_validate(counts) if counts["contract_id"] else None
        photos, runners = int(counts["photos"]), int(counts["runners"])
        if contract is None:
            return UsageView(
                event_id=event_id,
                accepted_photo_count=photos,
                registered_participant_count=runners,
                fee_contract=None,
                included_photos_remaining=None,
                overage_photo_count=None,
                estimated_overage_minor=None,
                allowance_warning=None,
            )
        overage = max(0, photos - contract.included_unique_photo_count)
        return UsageView(
            event_id=event_id,
            accepted_photo_count=photos,
            registered_participant_count=runners,
            fee_contract=FeeContractSummary.model_validate(contract),
            included_photos_remaining=max(0, contract.included_unique_photo_count - photos),
            overage_photo_count=overage,
            estimated_overage_minor=overage * contract.per_extra_photo_minor,
            allowance_warning=allowance_warning(photos, contract.included_unique_photo_count),
        )
