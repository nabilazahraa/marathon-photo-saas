"""Roster CSV parsing and validation (P2-010, SRS 6.2, decision S7).

Row numbers are spreadsheet line numbers: the header is row 1, so header problems are
reported as row 1. Error codes are `field.reason` tokens and never contain cell values.
Bibs are trimmed text; leading zeros and letters are preserved.

P4-009: a row whose bib is already on the event's roster updates that registration on
commit instead of failing, except a privacy-deleted one. A runner added by hand is checked
by the same rules (check_entry).
"""

import csv
import io
import re
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from uuid import UUID

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000
BIB = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")
STATUSES = {"active", "withdrawn"}

ALIASES = {
    "bib": "bib_number",
    "bib_number": "bib_number",
    "bib_no": "bib_number",
    "email": "email",
    "registered_email": "email",
    "email_address": "email",
    "registration_status": "status",
    "status": "status",
    "display_name": "display_name",
    "participant_name": "display_name",
    "participant_display_name": "display_name",
    "race_category": "race_category",
    "category": "race_category",
    "event_id": "event_id",
}
# SRS 6.2 recommended fields with no storage yet. Accepted and ignored: consent flags are
# never inferred from a roster, and nothing is recorded for them.
IGNORED = {"registration_id", "guardian_reference", "voucher_code", "purchase_voucher_code"}
REQUIRED = {"bib_number", "email", "status"}


@dataclass
class Row:
    row_number: int
    bib_number: str | None = None
    email: str | None = None
    display_name: str | None = None
    race_category: str | None = None
    status: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass
class Parsed:
    rows: list[Row]
    file_errors: list[str]


def _header_key(raw: str) -> str:
    return re.sub(r"[\s-]+", "_", raw.strip().lower())


def parse(data: bytes, event_id: UUID) -> Parsed:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return Parsed([], ["file.encoding"])
    try:
        records = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        return Parsed([], ["file.malformed"])
    if not records or not any(cell.strip() for cell in records[0]):
        return Parsed([], ["file.empty"])
    header = [_header_key(cell) for cell in records[0]]
    columns: dict[str, int] = {}
    errors: list[str] = []
    for index, key in enumerate(header):
        if key in IGNORED or key.startswith("consent"):
            continue
        canonical = ALIASES.get(key)
        if canonical is None:
            errors.append("file.unknown_column")
        elif canonical in columns:
            errors.append("file.duplicate_column")
        else:
            columns[canonical] = index
    if REQUIRED - columns.keys():
        errors.append("file.missing_column")
    body = [(n, r) for n, r in enumerate(records[1:], start=2) if any(c.strip() for c in r)]
    if not body:
        errors.append("file.no_rows")
    if len(body) > MAX_ROWS:
        errors.append("file.too_many_rows")
    if errors:
        return Parsed([], sorted(set(errors)))

    rows: list[Row] = []
    for number, record in body:
        row = Row(row_number=number)
        if len(record) != len(header):
            row.errors.append("row.malformed")
            rows.append(row)
            continue

        def cell(name: str, record: list[str] = record) -> str:
            index = columns.get(name)
            return record[index].strip() if index is not None else ""

        _check(row, cell("bib_number"), cell("email"), cell("status"))
        _check_optional(row, cell("display_name"), cell("race_category"))
        declared_event = cell("event_id")
        if declared_event and declared_event.lower() != str(event_id):
            row.errors.append("event_id.mismatch")
        rows.append(row)

    seen: set[str] = set()
    emails: set[str] = set()
    for row in rows:
        if row.bib_number is not None:
            if row.bib_number in seen:
                row.errors.append("bib_number.duplicate_in_file")
            seen.add(row.bib_number)
        # P4-010: one email, one runner. Runners sign in with their email alone.
        if row.email is not None:
            if row.email in emails:
                row.errors.append("email.duplicate_in_file")
            emails.add(row.email)
    return Parsed(rows, [])


def _check(row: Row, bib: str, email: str, status: str) -> None:
    bib = bib.strip()
    if not bib:
        row.errors.append("bib_number.missing")
    elif not BIB.fullmatch(bib):
        row.errors.append("bib_number.invalid")
    else:
        row.bib_number = bib
    email = email.strip().lower()
    if not email:
        row.errors.append("email.missing")
    elif len(email) > 320 or not EMAIL.fullmatch(email):
        row.errors.append("email.invalid")
    else:
        row.email = email
    status = status.strip().lower()
    if not status:
        row.errors.append("status.missing")
    elif status not in STATUSES:
        row.errors.append("status.invalid")
    else:
        row.status = status


def _check_optional(row: Row, name: str, category: str) -> None:
    name, category = name.strip(), category.strip()
    if len(name) > 200:
        row.errors.append("display_name.too_long")
    else:
        row.display_name = name or None
    if len(category) > 120:
        row.errors.append("race_category.too_long")
    else:
        row.race_category = category or None


def check_entry(
    bib: str, email: str, status: str, display_name: str | None, race_category: str | None
) -> Row:
    """P4-009: one runner added by hand, checked like an imported row (row number 0)."""
    row = Row(row_number=0)
    _check(row, bib, email, status)
    _check_optional(row, display_name or "", race_category or "")
    return row


def apply_event_rules(
    rows: list[Row],
    deleted_bibs: set[str],
    race_codes: set[str],
    taken_emails: AbstractSet[str] = frozenset(),
) -> None:
    """Checks that need the event's current roster and races.

    A bib already on the roster is an update (P4-009), but a privacy-deleted registration
    is never given personal data again, so its bib cannot be imported. taken_emails
    (P4-010): emails that another runner of the event keeps after this file is applied."""
    for row in rows:
        if row.bib_number is not None and row.bib_number in deleted_bibs:
            row.errors.append("bib_number.deleted_in_event")
        if row.email is not None and row.email in taken_emails:
            row.errors.append("email.exists_in_event")
        if race_codes and row.race_category is not None:
            code = row.race_category.lower()
            if code in race_codes:
                row.race_category = code
            else:
                row.errors.append("race_category.unknown")
