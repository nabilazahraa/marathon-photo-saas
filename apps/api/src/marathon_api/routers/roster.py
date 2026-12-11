"""Roster import and roster listing (P2-010, decision S7). Owners and admins only.

Upload parses and validates the whole file, storing a preview and a code-only error
report. Any error fails the batch and nothing is committed. Commit applies every row in
one transaction. After commit, failure or discard, personal fields in the staged rows
are purged; row numbers, statuses and error codes remain as the report.

P4-009 (Shaheer Tariq, 11 Dec 2026): a row whose bib is already on the roster updates that
registration (email and status replaced; a blank name or race keeps the current value)
instead of failing the file. A privacy-deleted registration is never updated. An email
change does exactly what the staff email correction does (privacy_staff.apply_email_change:
sign-in codes voided, sessions revoked, face data cleared), and the preview counts new runners,
updates and email changes before commit. Owners and admins can also add one runner by hand,
and the roster lists in bib order (numeric bibs by value) with a search.
"""

import hashlib
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from sqlalchemy import (
    CursorResult,
    and_,
    case,
    func,
    insert,
    literal,
    select,
    text,
    tuple_,
    update,
)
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
    Event,
    EventRace,
    Registration,
    RegistrationImportBatch,
    RegistrationImportRow,
)
from marathon_api.routers.privacy_staff import apply_email_change, lock_bib_event, lock_runner
from marathon_api.schemas import (
    ImportPreviewRow,
    ImportRowError,
    ImportView,
    RegistrationCreate,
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
    counts: dict[str, Any] = {}
    if batch.status == "uploaded":
        params: dict[str, object] = {
            "o": batch.organization_id,
            "e": batch.event_id,
            "b": batch.id,
        }
        impact = session.execute(_IMPACT, params).one()
        changing = _changing(session, params)
        counts = {
            "new_count": int(impact[0]),
            "update_count": int(impact[1]),
            "email_change_count": int(impact[2]),
            "sign_in_end_count": int(impact[3]),
            "too_many_changes": len(changing) > MAX_IMPORT_CHANGES,
            "impact": _impact_token(changing),
        }
    return ImportView(
        id=batch.id,
        event_id=batch.event_id,
        status=batch.status,
        accepted_count=batch.accepted_count,
        rejected_count=batch.rejected_count,
        errors=[ImportRowError(row_number=n, codes=list(c)) for n, c in errors],
        preview=preview,
        **counts,
    )


# Staged rows matched to the live roster by bib (P4-009).
_STAGED_JOIN = """FROM marathon.registration_import_rows r
    LEFT JOIN marathon.registrations g ON g.organization_id = r.organization_id
     AND g.event_id = r.event_id AND g.bib_number = r.bib_number
    WHERE r.organization_id=:o AND r.event_id=:e AND r.import_batch_id=:b"""
# The status an import gives a registration: a disputed one keeps its status.
_NEW_STATUS = "CASE WHEN g.status = 'disputed' THEN g.status ELSE r.registration_status END"
_EMAIL_CHANGES = "g.email_normalized <> r.email_normalized"
# Signed-in runners lose their session and enrolled face when no longer active.
_ENDS_SIGN_IN = f"g.status = 'active' AND {_NEW_STATUS} <> 'active'"
_DIFFERS = f"""ROW(g.email_normalized, g.display_name, g.race_category, g.status) IS DISTINCT FROM
      ROW(r.email_normalized, COALESCE(r.display_name, g.display_name),
          COALESCE(r.race_category, g.race_category), {_NEW_STATUS})"""
_IMPACT = text(
    "SELECT count(*) FILTER (WHERE g.id IS NULL), "
    f"count(g.id) FILTER (WHERE g.status <> 'deleted' AND {_DIFFERS}), "
    f"count(g.id) FILTER (WHERE g.status <> 'deleted' AND {_EMAIL_CHANGES}), "
    f"count(g.id) FILTER (WHERE {_ENDS_SIGN_IN}) " + _STAGED_JOIN
)
# A commit locks and signs out each runner whose email or status changes, in one transaction;
# more than this is refused (split the file, or correct the column that changed).
MAX_IMPORT_CHANGES = 1000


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
            deleted = set(
                session.scalars(
                    text(
                        "SELECT bib_number FROM marathon.registrations WHERE organization_id=:o "
                        "AND event_id=:e AND bib_number = ANY(:bibs) AND status = 'deleted'"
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
            # P4-010: an email another runner keeps after this file (a runner whose bib is
            # in the file takes the file's email instead, so emails can move between them).
            emails = [r.email for r in rows if r.email is not None]
            taken = set(
                session.scalars(
                    text(
                        "SELECT email_normalized FROM marathon.registrations "
                        "WHERE organization_id=:o AND event_id=:e AND status <> 'deleted' "
                        "AND email_normalized = ANY(:emails) AND NOT (bib_number = ANY(:bibs))"
                    ),
                    {"o": org, "e": event_id, "emails": emails, "bibs": bibs},
                )
            )
            roster.apply_event_rules(rows, deleted, races, taken)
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
    event_id: UUID,
    import_id: UUID,
    actor: StaffDep,
    context: ContextDep,
    impact: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
) -> ImportView:
    """impact (P4-009): the preview's token; the web always sends it. If the registrations
    the commit would change differ from the ones previewed, it is refused (409) unchanged."""
    org, _ = event_scope(context, actor, event_id, "roster")
    conflict = False
    with mapped_db_errors(), context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        batch = _locked_batch(session, org, event_id, import_id)
        if batch.status != "uploaded":
            raise denied(409)
        params: dict[str, object] = {"o": org, "e": event_id, "b": batch.id}
        session.scalar(
            select(Event)
            .where(Event.organization_id == org, Event.id == event_id)
            .with_for_update(read=True)
        )
        changing = _lock_roster(session, org, event_id, params)
        # Authority may have changed while the locks were awaited.
        require_org_admin(membership(session, actor, org))
        # Re-check against the live roster: a registration may have been privacy-deleted,
        # or (P4-010) another runner given one of the file's emails since the upload.
        # This fails the batch whatever the preview showed, since nothing is applied.
        found = {
            "bib_number.deleted_in_event": list(
                session.scalars(
                    text("SELECT r.row_number " + _STAGED_JOIN + " AND g.status = 'deleted'"),
                    params,
                )
            ),
            "email.exists_in_event": list(session.scalars(_EMAIL_TAKEN, params)),
        }
        conflicts = sorted({n for numbers in found.values() for n in numbers})
        if conflicts:
            for code, numbers in found.items():
                if numbers:
                    session.execute(
                        update(Row)
                        .where(_rows_of(org, event_id, batch.id), Row.row_number.in_(numbers))
                        .values(error_codes=func.array_append(Row.error_codes, code))
                    )
            batch.status = "failed"
            batch.rejected_count = len(conflicts)
            batch.accepted_count -= len(conflicts)
            _purge(session, batch)
            _audit(session, batch, actor, "roster_import.failed", rejected=len(conflicts))
            conflict = True
        elif impact is not None and impact != _impact_token(changing):
            raise denied(409)  # the roster changed since the preview; nothing is changed
        else:
            inserted, updated, emails = _apply_import(
                session, actor, org, event_id, params, changing
            )
            batch.status = "completed"
            _purge(session, batch)
            _audit(
                session,
                batch,
                actor,
                "roster_import.committed",
                rows=inserted + updated,
                inserted=inserted,
                updated=updated,
                emails_changed=emails,
            )
        session.flush()
        view = _view(session, batch)
    if conflict:
        raise denied(409)
    publish_roster_change(context, org, event_id)
    return view


# P4-010: staged rows whose email a runner outside the file holds (one email, one runner).
_EMAIL_TAKEN = text("""
SELECT r.row_number FROM marathon.registration_import_rows r
WHERE r.organization_id=:o AND r.event_id=:e AND r.import_batch_id=:b
  AND EXISTS (SELECT 1 FROM marathon.registrations x
    WHERE x.organization_id = r.organization_id AND x.event_id = r.event_id
      AND x.email_normalized = r.email_normalized AND x.status <> 'deleted'
      AND NOT EXISTS (SELECT 1 FROM marathon.registration_import_rows s
        WHERE s.organization_id = r.organization_id AND s.event_id = r.event_id
          AND s.import_batch_id = r.import_batch_id AND s.bib_number = x.bib_number))
ORDER BY r.row_number
""")


# Registrations whose email or status the import changes: they need the runner's consent
# lock before the row lock (the 0012 inactive-registration trigger takes it after).
_CHANGING = text(
    f"SELECT g.id, {_EMAIL_CHANGES} "
    + _STAGED_JOIN
    + " AND g.id IS NOT NULL AND g.status <> 'deleted' "
    f"AND ({_EMAIL_CHANGES} OR g.status <> {_NEW_STATUS}) ORDER BY g.id"
)
_UPDATE = text(f"""
UPDATE marathon.registrations g
SET email_normalized = r.email_normalized,
    display_name = COALESCE(r.display_name, g.display_name),
    race_category = COALESCE(r.race_category, g.race_category),
    status = {_NEW_STATUS},
    import_batch_id = r.import_batch_id,
    updated_at = now()
FROM marathon.registration_import_rows r
WHERE r.organization_id = :o AND r.event_id = :e AND r.import_batch_id = :b
  AND g.organization_id = r.organization_id AND g.event_id = r.event_id
  AND g.bib_number = r.bib_number AND g.status <> 'deleted'
  AND {_DIFFERS}
""")
_INSERT = text("""
INSERT INTO marathon.registrations (organization_id, event_id, bib_number, email_normalized,
  display_name, race_category, import_batch_id, status)
SELECT r.organization_id, r.event_id, r.bib_number, r.email_normalized, r.display_name,
  r.race_category, r.import_batch_id, r.registration_status
FROM marathon.registration_import_rows r
WHERE r.organization_id = :o AND r.event_id = :e AND r.import_batch_id = :b
  AND NOT EXISTS (SELECT 1 FROM marathon.registrations g
    WHERE g.organization_id = r.organization_id AND g.event_id = r.event_id
      AND g.bib_number = r.bib_number)
ORDER BY r.row_number
""")


def _changing(session: Session, params: dict[str, object]) -> dict[UUID, bool]:
    return {row[0]: bool(row[1]) for row in session.execute(_CHANGING, params)}


def _impact_token(changing: dict[UUID, bool]) -> str:
    """Names the registrations a commit would change (ids and email flags only): the preview
    sends it back, so a commit never makes changes the staff member was not shown."""
    entries = sorted(
        f"{registration_id}:{int(email)}" for registration_id, email in changing.items()
    )
    return hashlib.sha256("\n".join(entries).encode()).hexdigest()[:32]


def _lock_roster(
    session: Session, org: UUID, event_id: UUID, params: dict[str, object]
) -> dict[UUID, bool]:
    """Take the staff email correction's locks, in its order (the caller holds the event row):
    the runner lock of each registration whose email or status changes, then the event's bib
    lock (P4-009). Returns those registrations, each with whether its email changes."""
    changing = _changing(session, params)
    if len(changing) > MAX_IMPORT_CHANGES:
        raise denied(422)
    for registration_id in changing:
        lock_runner(session, org, event_id, registration_id)
    # Every registration change takes this lock (the bib trigger), so from here the roster
    # holds still. A runner lock cannot be taken after it, so a registration that started
    # changing in between fails the commit instead; the staff member commits again.
    lock_bib_event(session, org, event_id)
    now = _changing(session, params)
    if not now.keys() <= changing.keys():
        raise denied(409)
    return now


def _apply_import(
    session: Session,
    actor: Staff,
    org: UUID,
    event_id: UUID,
    params: dict[str, object],
    changing: dict[UUID, bool],
) -> tuple[int, int, int]:
    """Update the runners already on the roster, then add the new ones (P4-009). The caller
    holds _lock_roster's locks."""
    updated = cast(CursorResult[Any], session.execute(_UPDATE, params)).rowcount
    emails = [
        registration_id for registration_id, email_changed in changing.items() if email_changed
    ]
    for registration_id in emails:
        apply_email_change(
            session, org, event_id, registration_id, actor.user_id, source="roster_import"
        )
    inserted = cast(CursorResult[Any], session.execute(_INSERT, params)).rowcount
    return inserted, updated, len(emails)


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


# Bib order: numeric bibs by value (2 before 10), then the others as text; leading zeros
# sort with their value and the bib text breaks ties (P4-009).
_NUMERIC = Registration.bib_number.op("~")("^[0-9]+$")
# Collation "C" with lower() makes the order the same on every database: a2 before B1.
_SORT = (
    case((_NUMERIC, 0), else_=1),
    case(
        (_NUMERIC, func.lpad(Registration.bib_number, 32, "0")),
        else_=func.lower(Registration.bib_number),
    ).collate("C"),
    Registration.bib_number.collate("C"),
    Registration.id,
)


def _registration_view(r: Registration) -> RegistrationView:
    return RegistrationView(
        id=r.id,
        bib_number=r.bib_number,
        email=r.email_normalized,
        display_name=r.display_name,
        race_category=r.race_category,
        status=r.status,
    )


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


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
    search: Annotated[str | None, Query(alias="q", max_length=100)] = None,
) -> RegistrationList:
    org, _ = event_scope(context, actor, event_id, "roster")
    with context.db.tenant(org) as session:
        require_org_admin(membership(session, actor, org))
        scope = (Registration.organization_id == org) & (Registration.event_id == event_id)
        query = select(Registration).where(scope)
        if cursor is not None:
            # Keyset paging in bib order: rows after the cursor's row.
            key = session.execute(select(*_SORT).where(scope, Registration.id == cursor)).first()
            if key is None:
                raise denied(404)
            query = query.where(tuple_(*_SORT) > tuple_(*(literal(v) for v in key)))
        if bib_number is not None:
            # Exact text match: bibs keep leading zeros (P3-009).
            query = query.where(Registration.bib_number == bib_number)
        term = (search or "").strip()
        if any(ord(c) < 32 or ord(c) == 127 for c in term):
            raise denied(422)
        if term:
            pattern = _like(term.lower())
            query = query.where(
                func.lower(Registration.bib_number).like(pattern, escape="\\")
                | Registration.email_normalized.like(pattern, escape="\\")
                | func.lower(Registration.display_name).like(pattern, escape="\\")
            )
        rows = list(session.scalars(query.order_by(*_SORT).limit(101)))
        return RegistrationList(
            items=[_registration_view(r) for r in rows[:100]],
            next_cursor=str(rows[99].id) if len(rows) > 100 else None,
        )


@router.post("/events/{event_id}/registrations", status_code=201, response_model=RegistrationView)
def create_registration(
    event_id: UUID, body: RegistrationCreate, actor: StaffDep, context: ContextDep
) -> RegistrationView:
    """P4-009: add one runner by hand. A bib already on the roster is refused (409); change
    that runner with Correct email or a roster import instead. So is (P4-010) an email
    another runner of the event has: one email, one runner."""
    org, _ = event_scope(context, actor, event_id, "roster")
    row = roster.check_entry(
        body.bib_number, body.email, body.status, body.display_name, body.race_category
    )
    if row.errors:
        raise denied(422)
    with mapped_db_errors(), context.db.tenant(org) as session:
        require_org_admin(member := membership(session, actor, org))
        races = set(
            session.scalars(
                select(EventRace.code).where(
                    EventRace.organization_id == org,
                    EventRace.event_id == event_id,
                    EventRace.status == "active",
                )
            )
        )
        roster.apply_event_rules([row], set(), races)
        if row.errors:
            raise denied(422)
        lock_bib_event(session, org, event_id)
        require_org_admin(membership(session, actor, org))  # rechecked after the lock wait
        taken = session.scalar(
            select(Registration.id)
            .where(
                Registration.organization_id == org,
                Registration.event_id == event_id,
                (Registration.bib_number == row.bib_number)
                | (
                    (Registration.email_normalized == row.email)
                    & (Registration.status != "deleted")
                ),
            )
            .limit(1)
        )
        if taken is not None:
            raise denied(409)
        registration = Registration(
            id=uuid4(),
            organization_id=org,
            event_id=event_id,
            bib_number=row.bib_number,
            email_normalized=row.email,
            display_name=row.display_name,
            race_category=row.race_category,
            status=row.status,
            # The ORM sends every mapped column, so the table's defaults do not apply.
            created_at=(now := datetime.now(UTC)),
            updated_at=now,
        )
        session.add(registration)
        session.flush()
        record_audit(
            session,
            organization_id=org,
            actor_user_id=actor.user_id,
            action="registration.created",
            resource_type="registration",
            resource_id=registration.id,
            event_id=event_id,
            metadata={"source": "manual", "membership_id": str(member.id)},
        )
        view = _registration_view(registration)
    publish_roster_change(context, org, event_id)
    return view
