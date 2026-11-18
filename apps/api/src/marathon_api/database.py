from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from marathon_api.settings import Settings


def make_engine(dsn: str) -> Engine:
    return create_engine(
        dsn.replace("postgresql://", "postgresql+psycopg://", 1),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def check_role(engine: Engine, group: str) -> None:
    with engine.connect() as conn:
        roles = conn.execute(
            text("""
            SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication
            FROM pg_roles WHERE pg_has_role(current_user, oid, 'MEMBER')
        """)
        ).all()
        current = conn.scalar(text("SELECT current_user"))
        if {row.rolname for row in roles} != {current, group}:
            raise RuntimeError("Database principal must have exactly its scoped group")
        if any(any(row[1:]) for row in roles):
            raise RuntimeError("Unsafe database principal attributes")
        if conn.scalar(
            text("""
            SELECT EXISTS (SELECT 1 FROM pg_tables
              WHERE schemaname = 'marathon' AND pg_has_role(current_user, tableowner, 'MEMBER'))
        """)
        ):
            raise RuntimeError("Database owner credentials are forbidden")
        if not conn.scalar(text("SELECT has_schema_privilege(current_user, 'marathon', 'USAGE')")):
            raise RuntimeError("Database baseline is missing")


class Database:
    def __init__(self, settings: Settings):
        self.app = make_engine(settings.app_dsn.get_secret_value())
        self.identity = make_engine(settings.identity_dsn.get_secret_value())
        self.public = (
            make_engine(settings.public_dsn.get_secret_value()) if settings.public_dsn else None
        )

    def verify(self) -> None:
        check_role(self.app, "marathon_app_role")
        check_role(self.identity, "marathon_identity_role")
        with self.identity.connect() as conn:
            if not conn.scalar(
                text("""SELECT
                to_regprocedure('marathon.list_user_invitations(uuid)') IS NOT NULL
                AND has_function_privilege(current_user,
                'marathon.list_user_invitations(uuid)', 'EXECUTE')
                AND to_regprocedure('marathon.resolve_own_invitation(uuid,uuid)') IS NOT NULL
                AND has_function_privilege(current_user,
                'marathon.resolve_own_invitation(uuid,uuid)', 'EXECUTE')
                AND NOT has_table_privilege(current_user,
                'marathon.organization_memberships', 'SELECT')""")
            ):
                raise RuntimeError("Staff onboarding migration is missing or unsafe")
            if not conn.scalar(
                text("""SELECT to_regprocedure(
              'marathon.list_user_memberships(uuid)') IS NOT NULL""")
            ):
                raise RuntimeError("Membership resolver migration is missing")
            # Migration 0002 (S12): the identity principal must be able to run the admin
            # functions and must not reach platform_admins directly.
            if not conn.scalar(
                text("""SELECT to_regprocedure('marathon.admin_list_organizations(uuid)')
                  IS NOT NULL AND has_function_privilege(current_user,
                  'marathon.admin_list_organizations(uuid)', 'EXECUTE')
                  AND NOT has_table_privilege(current_user, 'marathon.platform_admins',
                  'SELECT')""")
            ):
                raise RuntimeError("Platform admin migration is missing or unsafe")
        if self.public is not None:
            check_role(self.public, "marathon_public_role")
            with self.public.connect() as conn:
                # Migration 0005 (S4/S5): directory functions only; no organizations grant.
                if not conn.scalar(
                    text("""SELECT to_regprocedure('marathon.public_get_event(uuid)') IS NOT NULL
                      AND has_function_privilege(current_user,
                      'marathon.public_get_event(uuid)', 'EXECUTE')
                      AND NOT has_table_privilege(current_user, 'marathon.organizations',
                      'SELECT')""")
                ):
                    raise RuntimeError("Public directory migration is missing or unsafe")

    @contextmanager
    def tenant(self, organization_id: UUID) -> Iterator[Session]:
        with Session(self.app) as session, session.begin():
            session.execute(
                text("SELECT set_config('marathon.organization_id', :org, true)"),
                {"org": str(organization_id)},
            )
            yield session

    def close(self) -> None:
        self.app.dispose()
        self.identity.dispose()
        if self.public is not None:
            self.public.dispose()
