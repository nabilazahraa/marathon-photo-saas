"""Migration 0030 (P4-010): one email, one runner per event."""

import os
from pathlib import Path

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A

SQL = (
    Path(__file__).resolve().parents[3] / "db/migrations/0030_one_email_per_runner.sql"
).read_text()
CHECK = SQL[: SQL.index("ALTER TABLE")]


def test_constraint_is_deferrable_and_ignores_deleted_runners(seeded):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        row = conn.execute(
            "SELECT contype, condeferrable, condeferred, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE conname = 'registrations_one_email_per_event'"
        ).fetchone()
    assert row is not None
    kind, deferrable, deferred, definition = row
    assert (kind, deferrable, deferred) == ("x", True, False)
    assert "status <> 'deleted'" in definition


def test_a_roster_sharing_an_email_stops_the_migration_without_naming_it(seeded):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        try:
            conn.execute(
                "ALTER TABLE marathon.registrations "
                "DROP CONSTRAINT registrations_one_email_per_event"
            )
            conn.execute(
                "INSERT INTO marathon.registrations(organization_id, event_id, bib_number, "
                "email_normalized) VALUES (%s, %s, 'M1', 'shared@example.invalid'), "
                "(%s, %s, 'M2', 'shared@example.invalid'), "
                "(%s, %s, 'M1', 'shared@example.invalid')",
                (ORG_A, EVENT_OTHER, ORG_A, EVENT_OTHER, ORG_A, EVENT_A),
            )
            with pytest.raises(psycopg.errors.ExclusionViolation) as raised:
                conn.execute(CHECK)
            message = str(raised.value)
            assert "1 roster email(s)" in message and "example.invalid" not in message
        finally:
            conn.rollback()
