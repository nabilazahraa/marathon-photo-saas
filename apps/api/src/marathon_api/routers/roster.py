"""Roster import and roster listing (P2-010, decision S7). Owners and admins only.

Upload parses and validates the whole file, storing a preview and a code-only error
report. Any error fails the batch and nothing is committed. Commit inserts every row in
one transaction. After commit, failure or discard, personal fields in the staged rows
are purged; row numbers, statuses and error codes remain as the report.
"""

from typing import Annotated, Any, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from sqlalchemy import CursorResult, and_, func, insert, select, text, update
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement
from starlette.concurrency import run_in_threadpool

from marathon_api import roster
from marathon_api.audit import record_audit
from marathon_api.auth import Staff, membership, require_org_admin
from marathon_api.context import AppContext
from marathon_api.deps import ContextDep, StaffDep, event_scope
from marathon_api.errors import denied, mapped_db_errors
from marathon_api.models import (
    EventRace,
    Registration,
    RegistrationImportBatch,
    RegistrationImportRow,
)
from marathon_api.schemas import (
    ImportPreviewRow,
    ImportRowError,
    ImportView,
    RegistrationList,
    RegistrationView,
)
from marathon_api.worker.bib_rematch import publish_roster_change

router = APIRouter(prefix="/v1/organizer")
CSV_TYPES = {"text/csv", "application/csv"}
MAX_REPORTED_ERRORS = 1000
PREVIEW_ROWS = 50
Row = RegistrationImportRow


def _rows_of(org: UUID, event_id: UUID, batch_id: UUID) -> ColumnElement[bool]:
    return and_(
        Row.organization_id == org, Row.event_id == event_id, Row.import_batch_id == batch_id
    )


def _view(session: Session, batch: RegistrationImportBatch) -> ImportView:
    where = _rows_of(batch.organization_id, batch.event_id, batch.id)
    errors = session.execute(
        select(Row.row_number, Row.error_codes)
        .where(where, func.cardinality(Row.error_codes) > 0)
        .order_by(Row.row_number)
        .limit(MAX_REPORTED_ERRORS)
    )
    preview = []
    if batch.status == "uploaded":
        preview = [
            ImportPreviewRow(
                row_number=r.row_number,
                bib_number=r.bib_number,
                email=r.email_normalized,
                display_name=r.display_name,
                race_category=r.race_category,
                status=r.registration_status,
            )
            for r in session.scalars(
                select(Row).where(where).order_by(Row.row_number).limit(PREVIEW_ROWS)
            )
        ]
    return ImportView(
        id=batch.id,
        event_id=batch.event_id,
        status=batch.status,
        accepted_count=batch.accepted_count,
        rejected_count=batch.rejected_count,
        errors=[ImportRowError(row_number=n, codes=list(c)) for n, c in errors],
        preview=preview,
    )


def _purge(session: Session, batch: RegistrationImportBatch) -> None:
    session.execute(
        update(Row)
        .where(_rows_of(batch.organization_id, batch.event_id, batch.id), Row.purged_at.is_(None))
        .values(
            bib_number=None,
            email_normalized=None,
            display_name=None,
            race_category=None,
            purged_at=func.now(),
        )
    )


def _locked_batch(
    session: Session, org: UUID, event_id: UUID, import_id: UUID, lock: bool = True
) -> RegistrationImportBatch:
    query = select(RegistrationImportBatch).where(
        RegistrationImportBatch.id == import_id,
        RegistrationImportBatch.organization_id == org,
        RegistrationImportBatch.event_id == event_id,
    )
    batch = session.scalar(query.with_for_update() if lock else query)
    if batch is None:
        raise denied(404)
    return batch


def _audit(
    session: Session, batch: RegistrationImportBatch, actor: Staff, action: str, **meta: int | str
) -> None:
    record_audit(
        session,
        organization_id=batch.organization_id,
        actor_user_id=actor.user_id,
        action=action,
        resource_type="registration_import",
        resource_id=batch.id,
        event_id=batch.event_id,
        metadata=dict(meta),
    )


def _store_import(
    context: AppContext, actor: Staff, org: UUID, event_id: UUID, parsed: roster.Parsed
) -> ImportView:
    with mapped_db_errors(), context.db.tenant(org) as session:
        member = membership(session, actor, org)
        require_org_admin(member)
        rows = parsed.rows
        if not parsed.file_errors:
            bibs = [r.bib_number for r in rows if r.bib_number is not None]
            existing = set(
                session.scalars(
                    text(
                        "SELECT bib_number FROM marathon.registrations WHERE organization_id=:o "
                        "AND event_id=:e AND bib_number = ANY(:bibs)"
                    ),
                    {"o": org, "e": event_id, "bibs": bibs},
                )
            )
            races = set(
                session.scalars(
                    select(EventRace.code).where(
                        EventRace.organization_id == org,
                        EventRace.event_id == event_id,
                        EventRace.status == "active",
                    )
                )
            )
            roster.apply_event_rules(rows, existing, races)
        rejected = sum(1 for r in rows if r.errors)
        failed = bool(parsed.file_errors) or rejected > 0
        batch_id = uuid4()
        session.execute(
            insert(RegistrationImportBatch).values(
                id=batch_id,
                organization_id=org,
                event_id=event_id,
                uploaded_by_membership_id=member.id,
                status="failed" if failed else "uploaded",
                accepted_count=len(rows) - rejected,
                rejected_count=rejected,
            )
        )
        base = {"organization_id": org, "event_id": event_id, "import_batch_id": batch_id}
        if parsed.file_errors:
            values = [{**base, "row_number": 1, "error_codes": parsed.file_errors}]
        else:
            values = [
                {
                    **base,
                    "row_number": r.row_number,
                    "registration_status": r.status,
                    "error_codes": r.errors,
                    # A failed batch never stores personal values, only the report.
                    "bib_number": None if failed else r.bib_number,
                    "email_normalized": None if failed else r.email,
                    "display_name": None if failed else r.display_name,
                    "race_category": None if failed else r.race_category,
                }
                for r in rows
            ]
        session.execute(insert(Row), values)
        batch = _locked_batch(session, org, event_id, batch_id)
        if failed:
            _purge(session, batch)
        _audit(
            session,
            batch,
            actor,
            "roster_import.uploaded",
            rows=len(rows),
            rejected=rejected,
            status=batch.status,
        )
        return _view(session, batch)


@router.post("/events/{event_id}/registrations/imports", status_code=201, response_model=ImportView)
async def create_roster_import(
    event_id: UUID, request: Request, actor: StaffDep, context: ContextDep
) -> ImportView:
    # Authorize before reading or parsing any roster data.
    org, _ = await run_in_threadpool(event_scope, context, actor, event_id, "roster")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in CSV_TYPES:
        raise denied(415)
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > roster.MAX_BYTES):
        raise denied(413)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > roster.MAX_BYTES:
            raise denied(413)
    parsed = await run_in_threadpool(roster.parse, bytes(data), event_id)
    return await run_in_threadpool(_store_import, context, actor, org, event_id, parsed)


@router.get("/events/{event_id}/registrations/imports/{import_id}", response_model=ImportView)
def get_roster_import(
    event_id: UUID, import_id: UUID, actor: StaffDep, context: ContextDep
) -> ImportView:
    org, _ = event_scope(context, actor, event_id, "roster")
    with context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        return _view(session, _locked_batch(session, org, event_id, import_id, lock=False))


@router.post(
    "/events/{event_id}/registrations/imports/{import_id}/commit", response_model=ImportView
)
def commit_roster_import(
    event_id: UUID, import_id: UUID, actor: StaffDep, context: ContextDep
) -> ImportView:
    org, _ = event_scope(context, actor, event_id, "roster")
    conflict = False
    with mapped_db_errors(), context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        batch = _locked_batch(session, org, event_id, import_id)
        if batch.status != "uploaded":
            raise denied(409)
        params = {"o": org, "e": event_id, "b": batch.id}
        # Re-check against the live roster: another import may have committed meanwhile.
        conflicts = list(
            session.scalars(
                text(
                    "SELECT r.row_number FROM marathon.registration_import_rows r "
                    "JOIN marathon.registrations g ON g.organization_id = r.organization_id "
                    "AND g.event_id = r.event_id AND g.bib_number = r.bib_number "
                    "WHERE r.organization_id=:o AND r.event_id=:e AND r.import_batch_id=:b"
                ),
                params,
            )
        )
        if conflicts:
            session.execute(
                update(Row)
                .where(_rows_of(org, event_id, batch.id), Row.row_number.in_(conflicts))
                .values(
                    error_codes=func.array_append(Row.error_codes, "bib_number.exists_in_event")
                )
            )
            batch.status = "failed"
            batch.rejected_count = len(conflicts)
            batch.accepted_count -= len(conflicts)
            _purge(session, batch)
            _audit(session, batch, actor, "roster_import.failed", rejected=len(conflicts))
            conflict = True
        else:
            inserted = cast(
                CursorResult[Any],
                session.execute(
                    text(
                        "INSERT INTO marathon.registrations (organization_id, event_id, "
                        "bib_number, email_normalized, display_name, race_category, "
                        "import_batch_id, status) "
                        "SELECT organization_id, event_id, bib_number, email_normalized, "
                        "display_name, race_category, import_batch_id, registration_status "
                        "FROM marathon.registration_import_rows "
                        "WHERE organization_id=:o AND event_id=:e AND import_batch_id=:b "
                        "ORDER BY row_number"
                    ),
                    params,
                ),
            ).rowcount
            batch.status = "completed"
            _purge(session, batch)
            _audit(session, batch, actor, "roster_import.committed", rows=inserted)
        session.flush()
        view = _view(session, batch)
    if conflict:
        raise denied(409)
    publish_roster_change(context, org, event_id)
    return view


@router.post(
    "/events/{event_id}/registrations/imports/{import_id}/discard", response_model=ImportView
)
def discard_roster_import(
    event_id: UUID, import_id: UUID, actor: StaffDep, context: ContextDep
) -> ImportView:
    org, _ = event_scope(context, actor, event_id, "roster")
    with mapped_db_errors(), context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        batch = _locked_batch(session, org, event_id, import_id)
        if batch.status != "uploaded":
            raise denied(409)
        batch.status = "failed"
        _purge(session, batch)
        _audit(session, batch, actor, "roster_import.discarded")
        session.flush()
        return _view(session, batch)


@router.get("/events/{event_id}/registrations", response_model=RegistrationList)
def list_registrations(
    event_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    cursor: UUID | None = None,
    bib_number: Annotated[
        str | None,
        Query(alias="bibNumber", max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$"),
    ] = None,
) -> RegistrationList:
    org, _ = event_scope(context, actor, event_id, "roster")
    with context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        query = select(Registration).where(
            Registration.organization_id == org, Registration.event_id == event_id
        )
        if cursor is not None:
            query = query.where(Registration.id > cursor)
        if bib_number is not None:
            # Exact text match: bibs keep leading zeros (P3-009).
            query = query.where(Registration.bib_number == bib_number)
        rows = list(session.scalars(query.order_by(Registration.id).limit(101)))
        return RegistrationList(
            items=[
                RegistrationView(
                    id=r.id,
                    bib_number=r.bib_number,
                    email=r.email_normalized,
                    display_name=r.display_name,
                    race_category=r.race_category,
                    status=r.status,
                )
                for r in rows[:100]
            ],
            next_cursor=str(rows[99].id) if len(rows) > 100 else None,
        )
