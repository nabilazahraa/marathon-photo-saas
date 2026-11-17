"""Operator-only initial admin grant in a local development database (S12).

No AWS calls, email lookup, invitation activation, or API authorization bypass.
Run with the API Python environment from the repository root. Inputs are hidden;
database errors are suppressed. Migration credentials must not be given to the API.
"""

from __future__ import annotations

import os
import re
from getpass import getpass
from pathlib import Path
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import conninfo_to_dict


def grant_initial_admin(dsn: str, subject: str, email_normalized: str | None = None) -> None:
    """Grant by independently verified subject; optional email is metadata, never a lookup."""
    if str(UUID(subject)) != subject:
        raise ValueError("Use the exact Cognito UUID subject")
    if email_normalized is not None and (
        email_normalized != email_normalized.strip().lower()
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email_normalized)
    ):
        raise ValueError("Normalized staff email metadata is required")
    parts = conninfo_to_dict(dsn)
    database = parts.get("dbname", "")
    if (
        parts.get("hostaddr", "127.0.0.1") not in {"127.0.0.1", "::1"}
        or parts.get("host") not in {"localhost", "127.0.0.1", "::1"}
        or not (database == "marathon_photo_dev" or database.startswith("marathon_photo_test_"))
    ):
        raise ValueError("Only local development or disposable test databases are allowed")
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        # Serialize simultaneous first-grant attempts; never reactivate revoked grants.
        conn.execute("LOCK TABLE marathon.platform_admins IN EXCLUSIVE MODE")
        if conn.execute("SELECT 1 FROM marathon.platform_admins LIMIT 1").fetchone():
            raise ValueError("An admin grant already exists; use the reviewed operator process")
        user = conn.execute(
            "SELECT id, status FROM marathon.app_users WHERE auth_subject=%s FOR UPDATE",
            (subject,),
        ).fetchone()
        if user is None:
            if email_normalized is None:
                raise ValueError("Verified staff email metadata is required for a new identity")
            user = conn.execute(
                "INSERT INTO marathon.app_users(auth_subject,email_normalized) "
                "VALUES (%s,%s) RETURNING id,status",
                (subject, email_normalized),
            ).fetchone()
        if user is None or user[1] != "active":
            raise ValueError("An active identity with the exact verified subject is required")
        conn.execute("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (user[0],))
        conn.execute(
            "INSERT INTO marathon.platform_audit_events "
            "(actor_user_id, action, resource_type, resource_id) "
            "VALUES (%s, 'platform_admin.initial_grant', 'app_user', %s)",
            (user[0], user[0]),
        )


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    if os.environ.get("MARATHON_ENVIRONMENT") != "development":
        print("Initial grant requires explicit development mode.")
        return 1
    dsn = os.environ.get("MARATHON_MIGRATION_DSN", "")
    if not dsn:
        print("Set a separate local MARATHON_MIGRATION_DSN for this operator process.")
        return 1
    print("Verify the user pool and exact user sub in Cognito before granting initial access.")
    subject = getpass("Verified Cognito sub (hidden): ").strip()
    confirmation = getpass("Repeat that sub to approve the local grant (hidden): ").strip()
    if not subject or subject != confirmation:
        print("Confirmation did not match; nothing changed.")
        return 1
    email = (
        getpass("Staff email metadata, only needed for a new identity (hidden): ").strip().lower()
    )
    try:
        grant_initial_admin(dsn, subject, email or None)
    except (ValueError, psycopg.Error):
        print(
            "Grant refused; check local credentials, migrations, active identity and prior grants."
        )
        return 1
    print("Initial local admin grant and audit committed. No tenant membership was created.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
