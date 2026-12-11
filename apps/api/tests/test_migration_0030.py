"""Migration 0030 (P4-010): one email, one runner per event."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A

SQL = (
    Path(__file__).resolve().parents[3] / "db/migrations/0030_one_email_per_runner.sql"
).read_text()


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


@pytest.mark.parametrize("bypass_rls", [True, False], ids=["superuser", "hosted_owner"])
def test_a_roster_sharing_an_email_stops_the_migration_without_naming_it(seeded, bypass_rls):
    """Also as a NOBYPASSRLS owner, as the hosted migration roles are: registrations has
    FORCE ROW LEVEL SECURITY, so that role sees no rows without a tenant setting."""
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
            if not bypass_rls:
                role = f"mp_0030_owner_{uuid4().hex[:8]}"
                conn.execute(f"CREATE ROLE {role} NOLOGIN NOBYPASSRLS")
                conn.execute(f"GRANT USAGE, CREATE ON SCHEMA marathon TO {role}")
                conn.execute(f"ALTER TABLE marathon.registrations OWNER TO {role}")
                conn.execute(f"SET LOCAL ROLE {role}")
                # The role really sees nothing: a count-first check would pass.
                seen = conn.execute("SELECT count(*) FROM marathon.registrations").fetchone()
                assert seen == (0,)
            with pytest.raises(psycopg.errors.ExclusionViolation) as raised:
                conn.execute(SQL)
            error = raised.value
            text = f"{error} {error.diag.message_detail or ''} {error.diag.context or ''}"
            assert "shared by more than one runner" in text
            assert "example.invalid" not in text and "M1" not in text
        finally:
            conn.rollback()
