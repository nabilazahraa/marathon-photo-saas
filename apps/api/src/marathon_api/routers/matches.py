"""Human match review; tenant authority and all mutations share one transaction."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from sqlalchemy import RowMapping, select, text
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit
from marathon_api.auth import Staff, authorize_event
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, unavailable
from marathon_api.models import Event, Membership
from marathon_api.onboarding import staff_transaction
from marathon_api.schemas import (
    BibCorrectionRequest,
    BibCorrectionView,
    BibDetectionView,
    ManualMatchRequest,
    MatchDecision,
    MatchHistoryList,
    MatchHistoryView,
    MatchList,
    MatchReviewRequest,
    MatchView,
)
from marathon_api.worker.bib_ocr import BibRules

router = APIRouter(prefix="/events/{event_id}", tags=["Match review"])
SCOPE = "organization_id=:org AND event_id=:event"
PROJECTION = """SELECT m.id,m.event_id,m.photo_id,m.registration_id,m.source_kind,m.detected_bib_id,
    m.decision,m.is_active,m.validity_reason,m.reviewed_at,
    m.evaluated_revision,s.revision AS event_revision,
    (SELECT count(*) FROM marathon.photo_match_reviews h
      WHERE (h.organization_id,h.event_id,h.match_id)=(m.organization_id,m.event_id,m.id))
      AS review_count,
    m.evaluated_revision<>s.revision AS outdated,
    (m.decision='approved' AND (NOT m.is_active OR m.evaluated_revision<>s.revision))
      AS revalidation_required,
    (p.publication_status='published' AND EXISTS(
      SELECT 1 FROM marathon.current_photo_registration_matches c
      WHERE (c.organization_id,c.event_id,c.id)=(m.organization_id,m.event_id,m.id)
        AND c.decision='approved')) AS current_eligibility
    FROM marathon.photo_registration_matches m
    JOIN marathon.bib_rematch_state s USING(organization_id,event_id)
    JOIN marathon.photos p ON (p.organization_id,p.event_id,p.id)=
      (m.organization_id,m.event_id,m.photo_id)
    WHERE m.organization_id=:org AND m.event_id=:event"""


@contextmanager
def _transaction(
    context: AppContext, actor: Staff, event_id: UUID
) -> Iterator[tuple[Session, Membership, dict[str, Any]]]:
    org, _ = event_scope(context, actor, event_id, "review")
    with staff_transaction(context.db, actor, org) as (session, member):
        session.scalar(
            select(Event)
            .where(Event.organization_id == org, Event.id == event_id)
            .with_for_update(read=True)
        )
        authorize_event(session, member, event_id, "review")
        # Same key as 0012's lock_bib_event. No definer EXECUTE or worker credentials.
        # Take this before photo/detection/match locks, as the recognition writer does.
        session.execute(
            text("""SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
                'bib-event:'||CAST(:org AS text)||':'||CAST(:event AS text),0))"""),
            {"org": org, "event": event_id},
        )
        # Fresh snapshots after lock waits are essential to revision/revocation safety.
        if (
            session.scalar(text("SELECT current_setting('transaction_isolation')"))
            != "read committed"
        ):
            raise unavailable()
        yield session, member, dict(org=org, event=event_id)


def _token(values: RowMapping) -> str:
    return hashlib.sha256(
        json.dumps(dict(values), sort_keys=True, default=str).encode()
    ).hexdigest()


def _match_view(value: RowMapping) -> MatchView:
    # Append-only review count detects an intervening reject/reset (including ABA).
    # Revision/validity changes also invalidate a displayed review token.
    return MatchView.model_validate({**value, "review_token": _token(value)})


def _view(session: Session, params: dict[str, Any], identifier: UUID) -> MatchView:
    row = session.execute(text(PROJECTION + " AND m.id=:id"), {**params, "id": identifier})
    value = row.mappings().one_or_none()
    if value is None:
        raise denied(404)
    return _match_view(value)


def _detection(session: Session, params: dict[str, Any], identifier: UUID) -> BibDetectionView:
    row = (
        session.execute(
            text(
                "SELECT id,photo_id,raw_ocr_text,bib_candidate,detection_confidence,"
                "corrected_bib_number,corrected_at,correction_reason,corrected_by_membership_id "
                "FROM marathon.detected_bibs WHERE " + SCOPE + " AND id=:id"
            ),
            {**params, "id": identifier},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404)
    return BibDetectionView.model_validate({**row, "correction_token": _token(row)})


def _match(session: Session, params: dict[str, Any], identifier: UUID) -> RowMapping:
    row = (
        session.execute(
            text(
                "SELECT * FROM marathon.photo_registration_matches WHERE "
                + SCOPE
                + " AND id=:id FOR UPDATE"
            ),
            {**params, "id": identifier},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise denied(404)
    return row


def _audit(
    session: Session,
    params: dict[str, Any],
    actor: Staff,
    action: str,
    identifier: UUID,
    *,
    resource_type: str = "photo_match",
    registration_id: UUID | None = None,
) -> None:
    # Reasons/bibs/evidence and participant values stay in protected domain history.
    record_audit(
        session,
        organization_id=params["org"],
        event_id=params["event"],
        actor_user_id=actor.user_id,
        action=action,
        resource_type=resource_type,
        resource_id=identifier,
        metadata={"registrationId": registration_id} if registration_id is not None else None,
    )


def _registration(session: Session, params: dict[str, Any], identifier: UUID) -> RowMapping:
    # No row lock: roster triggers acquire the advisory lock after taking their row lock.
    # A later roster commit invalidates our revision rather than cycling lock order.
    row = (
        session.execute(
            text(
                "SELECT id,bib_number,status FROM marathon.registrations WHERE "
                + SCOPE
                + " AND id=:id"
            ),
            {**params, "id": identifier},
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["status"] != "active":
        raise denied(404)
    return row


def _photo(session: Session, params: dict[str, Any], identifier: UUID) -> None:
    if (
        session.scalar(
            text("SELECT id FROM marathon.photos WHERE " + SCOPE + " AND id=:id FOR UPDATE"),
            {**params, "id": identifier},
        )
        is None
    ):
        raise denied(404)


def _discovery_current(session: Session, params: dict[str, Any], photo_id: UUID) -> bool:
    # Caller holds the 0012 event lock. Only a worker's full discovery may advance
    # a stale/missing marker; an existing-evidence refresh is not full discovery.
    return bool(
        session.scalar(
            text(
                "SELECT EXISTS(SELECT 1 FROM marathon.photo_bib_evaluations e "
                "JOIN marathon.bib_rematch_state s USING(organization_id,event_id) "
                "WHERE e.organization_id=:org AND e.event_id=:event AND e.photo_id=:photo "
                "AND e.revision=s.revision)"
            ),
            {**params, "photo": photo_id},
        )
    )


def _refresh(session: Session, params: dict[str, Any], identifier: UUID, photo_id: UUID) -> None:
    # capture_source_evidence also stamps photo_bib_evaluations. Never invoke it
    # while discovery is pending: schedule_bib_rematch_page would skip the photo.
    # At a current revision this idempotent refresh cannot advance that marker.
    if not _discovery_current(session, params, photo_id):
        return
    session.execute(
        text(
            "UPDATE marathon.photo_registration_matches SET source_kind=source_kind WHERE "
            + SCOPE
            + " AND id=:id"
        ),
        {**params, "id": identifier},
    )


@router.get("/matches", response_model=MatchList)
def list_matches(
    event_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
    photo_id: Annotated[UUID | None, Query(alias="photoId")] = None,
    registration_id: Annotated[UUID | None, Query(alias="registrationId")] = None,
) -> MatchList:
    with _transaction(context, actor, event_id) as (session, _, params):
        clauses = ""
        if cursor is not None:
            clauses += " AND m.id>:cursor"
        if photo_id is not None:
            clauses += " AND m.photo_id=:photo"
        if registration_id is not None:
            # Lets reviewers search by bib: the dashboard resolves the bib to a registration.
            clauses += " AND m.registration_id=:registration"
        rows = list(
            session.execute(
                text(PROJECTION + clauses + " ORDER BY m.id LIMIT :limit"),
                {
                    **params,
                    "cursor": cursor,
                    "photo": photo_id,
                    "registration": registration_id,
                    "limit": limit + 1,
                },
            ).mappings()
        )
        return MatchList(
            items=[_match_view(row) for row in rows[:limit]],
            next_cursor=str(rows[limit - 1]["id"]) if len(rows) > limit else None,
        )


@router.get("/matches/{match_id}/history", response_model=MatchHistoryList)
def match_history(
    event_id: UUID,
    match_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
) -> MatchHistoryList:
    with _transaction(context, actor, event_id) as (session, _, params):
        _view(session, params, match_id)
        rows = list(
            session.execute(
                text(
                    "SELECT id,from_decision,to_decision,reason,recorded_at "
                    "FROM marathon.photo_match_reviews WHERE "
                    + SCOPE
                    + " AND match_id=:id"
                    + (" AND id>:cursor" if cursor is not None else "")
                    + " ORDER BY id LIMIT :limit"
                ),
                {**params, "id": match_id, "cursor": cursor, "limit": limit + 1},
            ).mappings()
        )
        return MatchHistoryList(
            items=[MatchHistoryView.model_validate(row) for row in rows[:limit]],
            next_cursor=str(rows[limit - 1]["id"]) if len(rows) > limit else None,
        )


def _review(
    event_id: UUID,
    match_id: UUID,
    body: MatchReviewRequest,
    actor: Staff,
    context: AppContext,
    decision: MatchDecision,
) -> MatchView:
    with _transaction(context, actor, event_id) as (session, member, params):
        row = _match(session, params, match_id)
        if row["decision"] == decision:
            if (
                row["reviewed_by_membership_id"] == member.id
                and row["review_reason"] == body.reason
            ):
                # An old approval is never refreshed by a repeated approve request.
                return _view(session, params, match_id)
            raise denied(409)
        if (
            row["decision"] != body.expected_decision
            or _view(session, params, match_id).review_token != body.review_token
        ):
            raise denied(409)
        if decision == "approved":
            if row["decision"] != "candidate":
                raise denied(409)
            registration = _registration(session, params, row["registration_id"])
            if not _discovery_current(session, params, row["photo_id"]):
                raise denied(409)
            if row["source_kind"] == "bib":
                bib = session.scalar(
                    text(
                        "SELECT COALESCE(corrected_bib_number,bib_candidate) "
                        "FROM marathon.detected_bibs WHERE " + SCOPE + " AND id=:id"
                    ),
                    {**params, "id": row["detected_bib_id"]},
                )
                if bib != registration["bib_number"]:
                    raise denied(409)
            _refresh(session, params, match_id, row["photo_id"])
            view = _view(session, params, match_id)
            if not view.is_active or view.outdated or row["source_kind"] == "face":
                raise denied(409)
        session.execute(
            text(
                "UPDATE marathon.photo_registration_matches SET decision=:decision, "
                "reviewed_by_membership_id=:reviewer,reviewed_at=clock_timestamp(),"
                "review_reason=:reason "
                "WHERE " + SCOPE + " AND id=:id"
            ),
            {
                **params,
                "id": match_id,
                "decision": decision,
                "reviewer": member.id,
                "reason": body.reason,
            },
        )
        if decision == "candidate":
            _refresh(session, params, match_id, row["photo_id"])
        _audit(
            session,
            params,
            actor,
            "match."
            + {"candidate": "reset", "approved": "approved", "rejected": "rejected"}[decision],
            match_id,
        )
        return _view(session, params, match_id)


@router.post("/matches/{match_id}/approve", response_model=MatchView)
def approve(
    event_id: UUID, match_id: UUID, body: MatchReviewRequest, actor: StaffDep, context: ContextDep
) -> MatchView:
    return _review(event_id, match_id, body, actor, context, "approved")


@router.post("/matches/{match_id}/reject", response_model=MatchView)
def reject(
    event_id: UUID, match_id: UUID, body: MatchReviewRequest, actor: StaffDep, context: ContextDep
) -> MatchView:
    return _review(event_id, match_id, body, actor, context, "rejected")


@router.post("/matches/{match_id}/reset", response_model=MatchView)
def reset(
    event_id: UUID, match_id: UUID, body: MatchReviewRequest, actor: StaffDep, context: ContextDep
) -> MatchView:
    return _review(event_id, match_id, body, actor, context, "candidate")


@router.post("/matches/manual", response_model=MatchView, status_code=201)
def manual_match(
    event_id: UUID, body: ManualMatchRequest, actor: StaffDep, context: ContextDep
) -> MatchView:
    with _transaction(context, actor, event_id) as (session, member, params):
        _photo(session, params, body.photo_id)
        _registration(session, params, body.registration_id)
        # The mandatory INSERT trigger stamps the whole photograph as evaluated.
        # Defer rather than consume work that the existing worker still must do.
        if not _discovery_current(session, params, body.photo_id):
            raise denied(409)
        identifier = uuid4()
        # Logical uniqueness rejects a duplicate of ANY source, preserving its decision.
        session.execute(
            text(
                "INSERT INTO marathon.photo_registration_matches "
                "(id,organization_id,event_id,photo_id,registration_id,source_kind,decision,"
                "reviewed_by_membership_id,reviewed_at,review_reason) "
                "VALUES (:id,:org,:event,:photo,:registration,'manual','candidate',:reviewer,"
                "clock_timestamp(),:reason)"
            ),
            {
                **params,
                "id": identifier,
                "photo": body.photo_id,
                "registration": body.registration_id,
                "reviewer": member.id,
                "reason": body.reason,
            },
        )
        _audit(session, params, actor, "match.manual_created", identifier)
        return _view(session, params, identifier)


@router.post("/detected-bibs/{detected_bib_id}/correction", response_model=BibCorrectionView)
def correct_bib(
    event_id: UUID,
    detected_bib_id: UUID,
    body: BibCorrectionRequest,
    actor: StaffDep,
    context: ContextDep,
) -> BibCorrectionView:
    with _transaction(context, actor, event_id) as (session, member, params):
        detection = (
            session.execute(
                text(
                    "SELECT id,photo_id,corrected_bib_number,corrected_at "
                    "FROM marathon.detected_bibs WHERE " + SCOPE + " AND id=:id FOR UPDATE"
                ),
                {**params, "id": detected_bib_id},
            )
            .mappings()
            .one_or_none()
        )
        if detection is None:
            raise denied(404)
        if (
            detection["corrected_bib_number"] != body.expected_corrected_bib_number
            or _detection(session, params, detected_bib_id).correction_token
            != body.correction_token
        ):
            raise denied(409)
        target = _registration(session, params, body.registration_id)
        rule = (
            session.execute(
                text(
                    "SELECT allowed_characters,min_length,max_length,prefix "
                    "FROM marathon.event_bib_rules WHERE " + SCOPE
                ),
                params,
            )
            .mappings()
            .one_or_none()
        )
        if rule is None:
            raise unavailable()
        if (
            not BibRules(**rule).accepts(body.corrected_bib_number)
            or target["bib_number"] != body.corrected_bib_number
        ):
            raise denied(422)
        # Includes secondary evidence attached to another primary recognition source.
        # The shared event lock prevents any concurrent approval/contribution/rematch.
        conflicting = session.scalar(
            text(
                "SELECT EXISTS(SELECT 1 FROM marathon.photo_registration_matches m "
                "JOIN marathon.photo_match_evidence x ON (x.organization_id,x.event_id,x.match_id)="
                "(m.organization_id,m.event_id,m.id) WHERE m.organization_id=:org "
                "AND m.event_id=:event AND x.detected_bib_id=:bib AND m.decision='approved' "
                "AND m.registration_id<>:registration)"
            ),
            {**params, "bib": detected_bib_id, "registration": body.registration_id},
        )
        if conflicting:
            raise denied(409)
        # Correction's revision trigger queues full discovery. Do not INSERT a match
        # here: its evidence trigger would mark that pending discovery complete.
        session.execute(
            text(
                "UPDATE marathon.detected_bibs SET corrected_bib_number=:value,"
                "corrected_by_membership_id=:reviewer,corrected_at=clock_timestamp(),"
                "correction_reason=:reason "
                "WHERE " + SCOPE + " AND id=:id"
            ),
            {
                **params,
                "id": detected_bib_id,
                "value": body.corrected_bib_number,
                "reviewer": member.id,
                "reason": body.reason,
            },
        )
        existing = session.execute(
            text(
                "SELECT id FROM marathon.photo_registration_matches WHERE "
                + SCOPE
                + " AND photo_id=:photo AND registration_id=:registration"
            ),
            {**params, "photo": detection["photo_id"], "registration": body.registration_id},
        ).scalar_one_or_none()
        # An existing target retains its identity/source/review. A new target is
        # discovered by the worker; correction attribution remains on detected_bibs.
        _audit(
            session,
            params,
            actor,
            "match.bib_corrected",
            detected_bib_id,
            resource_type="detected_bib",
            registration_id=body.registration_id,
        )
        corrected_at: datetime = session.execute(
            text("SELECT corrected_at FROM marathon.detected_bibs WHERE " + SCOPE + " AND id=:id"),
            {**params, "id": detected_bib_id},
        ).scalar_one()
        return BibCorrectionView(
            detected_bib_id=detected_bib_id,
            match=_view(session, params, existing) if existing is not None else None,
            rematch_pending=not _discovery_current(session, params, detection["photo_id"]),
            corrected_at=corrected_at,
        )


@router.get("/detected-bibs/{detected_bib_id}", response_model=BibDetectionView)
def get_detection(
    event_id: UUID, detected_bib_id: UUID, actor: StaffDep, context: ContextDep
) -> BibDetectionView:
    with _transaction(context, actor, event_id) as (session, _, params):
        return _detection(session, params, detected_bib_id)
