from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from threading import Lock
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction

from marathon_api.errors import unavailable
from marathon_api.mutation_sql import permitted_mutation_statement
from marathon_api.settings import Settings

MUTATION_LOCK_TIMEOUT_MS = 2000
MUTATION_STATEMENT_TIMEOUT_MS = 5000


def mutation_timeouts(session: Session) -> None:
    session.execute(
        text(
            "SELECT pg_catalog.set_config('lock_timeout',:lock,true), "
            "pg_catalog.set_config('statement_timeout',:statement,true), "
            "pg_catalog.set_config('idle_in_transaction_session_timeout','10000ms',true)"
        ),
        {
            "lock": f"{MUTATION_LOCK_TIMEOUT_MS}ms",
            "statement": f"{MUTATION_STATEMENT_TIMEOUT_MS}ms",
        },
    )


@contextmanager
def root_mutation_transaction(session: Session) -> Iterator[None]:
    """Authorization cannot be recovered after transaction/savepoint control.

    Guarded application code uses one root transaction, owned by Database.tenant.
    Reject nested transactions and manual control even if the caller catches the
    rejection. Cleanup rollback remains possible; subsequent SQL/commit does not.
    """
    connection = session.connection()
    root = connection.get_transaction()
    if root is None or session.in_nested_transaction() or connection.in_nested_transaction():
        raise unavailable()
    invalid = False

    def reject(*args: object) -> None:
        nonlocal invalid
        invalid = True
        raise unavailable()

    def rollback(*args: object) -> None:
        nonlocal invalid
        invalid = True

    def transaction_created(sess: Session, transaction: SessionTransaction) -> None:
        if transaction.nested:
            reject()

    def check_statement(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        # Validate the complete lexical envelope, including PostgreSQL's nested
        # comments. Rejection poisons this root even when application code catches it.
        if invalid or not permitted_mutation_statement(statement):
            reject()

    listeners = (
        ("savepoint", reject),
        ("rollback_savepoint", reject),
        ("release_savepoint", reject),
        ("commit", reject),
        ("rollback", rollback),
        ("before_cursor_execute", check_statement),
    )
    for name, callback in listeners:
        event.listen(connection, name, callback)
    event.listen(session, "after_transaction_create", transaction_created)
    try:
        yield
        if invalid or connection.get_transaction() is not root or not root.is_active:
            raise unavailable()
    finally:
        # Database.tenant, outside this context, owns the final commit/rollback.
        for name, callback in listeners:
            event.remove(connection, name, callback)
        event.remove(session, "after_transaction_create", transaction_created)


def make_engine(dsn: str) -> Engine:
    return create_engine(
        dsn.replace("postgresql://", "postgresql+psycopg://", 1),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=1,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


@contextmanager
def catalog_connection(engine: Engine) -> Iterator[Connection]:
    """Connection for credential verification with catalog-first name resolution.

    Functions and operators, not only relations, resolve through search_path, and a
    LOGIN's startup options or role defaults choose that path. A schema listed before
    pg_catalog would win exact-signature lookups such as has_table_privilege or
    name = name. Pin the path for this transaction before any check; it reverts when
    the connection's transaction ends, so pooled connections keep their own settings.
    """
    with engine.connect() as conn, conn.begin():
        conn.execute(
            text("SELECT pg_catalog.set_config('search_path', 'pg_catalog, pg_temp', true)")
        )
        yield conn


def catalog_first(schemas: Sequence[str]) -> bool:
    """True when built-in functions and operators win name resolution.

    `current_schemas(true)` lists the effective path, with pg_catalog implicitly first
    unless the path names it later. PostgreSQL never resolves functions or operators
    from the session temporary schema, so leading pg_temp entries are skipped.
    """
    rest = [schema for schema in schemas if not schema.startswith("pg_temp")]
    return bool(rest) and rest[0] == "pg_catalog"


def check_role(engine: Engine, group: str) -> None:
    # Pooled application connections keep the session path that the DSN options and
    # role/database defaults choose; only verification is pinned. Reject a session
    # path that lets any other schema shadow built-ins used by runtime SQL, such as
    # set_config for tenant context. Only the qualified function runs before the check.
    with engine.connect() as conn:
        schemas = conn.scalar(text("SELECT pg_catalog.current_schemas(true)"))
    if not catalog_first(schemas or []):
        raise RuntimeError("Database search_path must resolve pg_catalog first")
    with catalog_connection(engine) as conn:
        # Startup options can change current_user before the first query. Authority
        # restored by SET ROLE NONE belongs to session_user, so inspect that LOGIN
        # and every membership edge, including NOINHERIT / SET FALSE grants.
        principal, effective = conn.execute(text("SELECT session_user, current_user")).one()
        roles = conn.execute(
            text("""
            WITH RECURSIVE authority(oid) AS (
              SELECT oid FROM pg_catalog.pg_roles WHERE rolname = session_user
              UNION
              SELECT m.roleid FROM pg_catalog.pg_auth_members m JOIN authority a ON m.member = a.oid
            )
            SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolcreaterole,
              r.rolcreatedb, r.rolreplication, r.rolcanlogin
            FROM pg_catalog.pg_roles r JOIN authority a ON a.oid = r.oid
            """)
        ).all()
        if (
            principal == group
            or effective not in {principal, group}
            or {row.rolname for row in roles} != {principal, group}
        ):
            raise RuntimeError("Database principal must have exactly its scoped group")
        if any(any(row[1:6]) or row.rolcanlogin != (row.rolname == principal) for row in roles):
            raise RuntimeError("Unsafe database principal attributes")
        if conn.scalar(
            text("""SELECT EXISTS (
              SELECT 1 FROM pg_catalog.pg_auth_members m
              JOIN pg_catalog.pg_roles member ON member.oid=m.member
              JOIN pg_catalog.pg_roles granted ON granted.oid=m.roleid
              WHERE member.rolname IN (session_user, :group)
                AND (member.rolname != session_user OR granted.rolname != :group
                     OR m.admin_option))"""),
            {"group": group},
        ):
            raise RuntimeError("Unsafe database role relationships")
        if conn.scalar(
            text("""
            SELECT EXISTS (
              SELECT 1 FROM (
                SELECT c.relowner AS owner FROM pg_catalog.pg_class c
                  JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='marathon'
                UNION SELECT p.proowner FROM pg_catalog.pg_proc p
                  JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='marathon'
                UNION SELECT nspowner FROM pg_catalog.pg_namespace WHERE nspname='marathon'
                UNION SELECT datdba FROM pg_catalog.pg_database
                  WHERE datname=pg_catalog.current_database()
              ) owned JOIN pg_catalog.pg_roles r ON r.oid=owned.owner
              WHERE r.rolname IN (session_user, :group))
            """),
            {"group": group},
        ):
            raise RuntimeError("Database owner credentials are forbidden")
        if not conn.scalar(
            text("SELECT pg_catalog.has_schema_privilege(current_user, 'marathon', 'USAGE')")
        ):
            raise RuntimeError("Database baseline is missing")


class Database:
    def __init__(self, settings: Settings):
        self._admission_lock = Lock()
        self._mutations: dict[UUID, int] = {}
        self.app = make_engine(settings.app_dsn.get_secret_value())
        self.identity = make_engine(settings.identity_dsn.get_secret_value())
        self.public = (
            make_engine(settings.public_dsn.get_secret_value()) if settings.public_dsn else None
        )

    def verify(self) -> None:
        check_role(self.app, "marathon_app_role")
        check_role(self.identity, "marathon_identity_role")
        with catalog_connection(self.identity) as conn:
            if not conn.scalar(
                text("""SELECT
                pg_catalog.to_regprocedure('marathon.list_user_invitations(uuid)') IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                'marathon.list_user_invitations(uuid)', 'EXECUTE')
                AND pg_catalog.to_regprocedure(
                  'marathon.resolve_own_invitation(uuid,uuid)')
                  IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                'marathon.resolve_own_invitation(uuid,uuid)', 'EXECUTE')
                AND NOT pg_catalog.has_table_privilege(current_user,
                'marathon.organization_memberships', 'SELECT')""")
            ):
                raise RuntimeError("Staff onboarding migration is missing or unsafe")
            if not conn.scalar(
                text("""SELECT pg_catalog.to_regprocedure(
              'marathon.list_user_memberships(uuid)') IS NOT NULL""")
            ):
                raise RuntimeError("Membership resolver migration is missing")
            # Migration 0002 (S12): the identity principal must be able to run the admin
            # functions and must not reach platform_admins directly.
            if not conn.scalar(
                text("""SELECT pg_catalog.to_regprocedure('marathon.admin_list_organizations(uuid)')
                  IS NOT NULL AND pg_catalog.has_function_privilege(current_user,
                  'marathon.admin_list_organizations(uuid)', 'EXECUTE')
                  AND NOT pg_catalog.has_table_privilege(current_user, 'marathon.platform_admins',
                  'SELECT')""")
            ):
                raise RuntimeError("Platform admin migration is missing or unsafe")
            if not conn.scalar(
                text("""SELECT
                pg_catalog.to_regprocedure(
                  'marathon.admin_get_fee_contract(uuid,uuid,uuid)')
                  IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                  'marathon.admin_get_fee_contract(uuid,uuid,uuid)', 'EXECUTE')
                AND NOT pg_catalog.has_table_privilege(current_user,
                  'marathon.event_fee_contracts', 'SELECT')""")
            ):
                raise RuntimeError("Platform admin contract read migration is missing or unsafe")
        with catalog_connection(self.app) as conn:
            if not conn.scalar(
                text("""SELECT
                pg_catalog.to_regprocedure('marathon.lock_mutation_identity(uuid)') IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                  'marathon.lock_mutation_identity(uuid)', 'EXECUTE')
                AND NOT pg_catalog.has_table_privilege(current_user,'marathon.app_users','SELECT')
                AND NOT pg_catalog.has_table_privilege(current_user,
                  'marathon.mutation_identity_tickets','SELECT')""")
            ):
                raise RuntimeError("Mutation identity guard migration is missing or unsafe")
        if self.public is not None:
            check_role(self.public, "marathon_public_role")
            with catalog_connection(self.public) as conn:
                # Migration 0005 (S4/S5): directory functions only; no organizations grant.
                if not conn.scalar(
                    text("""SELECT pg_catalog.to_regprocedure(
                  'marathon.public_get_event(uuid)')
                  IS NOT NULL
                      AND pg_catalog.has_function_privilege(current_user,
                      'marathon.public_get_event(uuid)', 'EXECUTE')
                      AND NOT pg_catalog.has_table_privilege(current_user, 'marathon.organizations',
                      'SELECT')""")
                ):
                    raise RuntimeError("Public directory migration is missing or unsafe")

    @contextmanager
    def mutation_admission(self, organization_id: UUID) -> Iterator[None]:
        # Fail fast before pool checkout. At most two contending writes per tenant,
        # four total, leaving capacity in both ten-connection pools for other work.
        with self._admission_lock:
            count = self._mutations.get(organization_id, 0)
            if count >= 2 or sum(self._mutations.values()) >= 4:
                raise unavailable()
            self._mutations[organization_id] = count + 1
        try:
            yield
        finally:
            with self._admission_lock:
                count = self._mutations[organization_id] - 1
                if count:
                    self._mutations[organization_id] = count
                else:
                    del self._mutations[organization_id]

    @contextmanager
    def tenant(self, organization_id: UUID) -> Iterator[Session]:
        with Session(self.app) as session, session.begin():
            session.execute(
                text("SELECT pg_catalog.set_config('marathon.organization_id', :org, true)"),
                {"org": str(organization_id)},
            )
            yield session

    def close(self) -> None:
        self.app.dispose()
        self.identity.dispose()
        if self.public is not None:
            self.public.dispose()
