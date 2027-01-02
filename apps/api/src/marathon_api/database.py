import re
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction

from marathon_api.errors import unavailable
from marathon_api.mutation_sql import permitted_mutation_statement
from marathon_api.settings import Settings, WorkerSettings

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


# Every API connection resolves names catalog-first for its whole life, whatever its
# DSN options or role/database defaults say. marathon follows pg_catalog because it is
# owned by the migration owner; pg_temp is explicit and last so temporary relations
# never shadow application relations.
RUNTIME_SEARCH_PATH = "pg_catalog, marathon, pg_temp"


def _pin_search_path(dbapi_connection: Any, connection_record: object) -> None:
    # Runs first on each new DBAPI connection, before SQLAlchemy's dialect setup or
    # any application SQL. The qualified call with literal arguments resolves nothing
    # through the inherited path. Session-level (false) and committed, so pool
    # rollbacks keep it; a later ALTER ROLE/DATABASE SET or newly created schema
    # cannot reach connections opened afterwards. RESET search_path, RESET ALL or
    # DISCARD ALL would revert to the configured path, which check_role admits only
    # when catalog-first; application code must not issue them.
    with dbapi_connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_catalog.set_config('search_path', %s, false)", (RUNTIME_SEARCH_PATH,)
        )
    dbapi_connection.commit()


def make_engine(dsn: str) -> Engine:
    engine = create_engine(
        dsn.replace("postgresql://", "postgresql+psycopg://", 1),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=1,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    event.listen(engine, "connect", _pin_search_path, insert=True)
    return engine


@contextmanager
def catalog_connection(engine: Engine) -> Iterator[Connection]:
    """Connection for credential verification with catalog-first name resolution.

    make_engine already pins every connection. Verification additionally pins
    pg_catalog alone for its transaction, so its checks do not depend on that hook.
    """
    with engine.connect() as conn, conn.begin():
        conn.execute(
            text("SELECT pg_catalog.set_config('search_path', 'pg_catalog, pg_temp', true)")
        )
        yield conn


# PostgreSQL's own whitespace for search_path parsing (scanner_isspace) is ASCII only.
_PATH_SPACE = " \t\n\r\f"
_PLAIN_SCHEMA = re.compile(r"[a-z_][a-z0-9_$]*\Z")


def _path_entries(path: str) -> list[str] | None:
    """Schema names from a search_path setting, or None when outside a strict subset.

    Rather than reimplement PostgreSQL's identifier parsing, accept only lowercase
    ASCII identifiers (unquoted, folded from ASCII uppercase, or double-quoted with
    no transformation) and "$user". Anything else, such as quotes inside names,
    whitespace or commas inside quotes, empty or non-ASCII entries, fails closed.
    """
    if not path.strip(_PATH_SPACE):
        return []
    entries: list[str] = []
    for raw in path.split(","):
        entry = raw.strip(_PATH_SPACE)
        if not entry.isascii():
            return None
        if entry.startswith('"') and entry.endswith('"') and len(entry) >= 2:
            name = entry[1:-1]
        else:
            name = entry.lower()
        if name != "$user" and not _PLAIN_SCHEMA.match(name):
            return None
        entries.append(name)
    return entries


def catalog_first(path: str) -> bool:
    """True when a configured search_path lets no other schema precede pg_catalog.

    This inspects the configured value, not current_schemas(), so entries for schemas
    that do not exist yet or are not yet usable (including "$user") still count.
    PostgreSQL puts pg_catalog first implicitly when the path does not name it, and
    never resolves functions or operators from pg_temp, so pg_temp entries are skipped.
    Paths outside the strict subset accepted by _path_entries are rejected.
    """
    parsed = _path_entries(path)
    if parsed is None:
        return False
    entries = [entry for entry in parsed if entry != "pg_temp"]
    return "pg_catalog" not in entries or entries[0] == "pg_catalog"


def _no_direct_read(table: str) -> str:
    # Column grants count (has_any_column_privilege), and both the LOGIN and the
    # effective role are checked: a NOINHERIT LOGIN started with -c role=<group> could
    # otherwise hold a direct grant that SET ROLE NONE restores. Table names are
    # fixed constants from this module.
    return (
        f"NOT pg_catalog.has_any_column_privilege(current_user, '{table}', 'SELECT') "
        f"AND NOT pg_catalog.has_any_column_privilege(session_user, '{table}', 'SELECT')"
    )


def check_role(engine: Engine, group: str) -> None:
    with catalog_connection(engine) as conn:
        # Reject a misconfigured LOGIN even though make_engine pins its connections:
        # reset_val is the session default from DSN options and role/database settings.
        configured = conn.scalar(
            text(
                "SELECT reset_val FROM pg_catalog.pg_settings WHERE name "
                "OPERATOR(pg_catalog.=) "
                "'search_path'"
            )
        )
        if not catalog_first(configured or ""):
            raise RuntimeError("Database search_path must resolve pg_catalog first")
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


class WorkerDatabase:
    """Verified worker LOGIN and transaction-local tenant scope (P3-003).

    P3-005 must revalidate job/event identity under RLS before processing; choosing
    tenant context alone is not authorization to process a queue message.
    """

    def __init__(self, settings: WorkerSettings):
        self.worker = make_engine(settings.worker_dsn.get_secret_value())
        try:
            self.verify()
        except Exception:
            self.close()
            raise

    def verify(self) -> None:
        check_role(self.worker, "marathon_worker_role")
        with catalog_connection(self.worker) as conn:
            if not conn.scalar(
                text("""SELECT pg_catalog.to_regclass('marathon.event_bib_rules') IS NOT NULL
                  AND pg_catalog.to_regclass('marathon.event_upload_windows') IS NOT NULL""")
            ):
                raise RuntimeError("Worker privacy migration is missing or unsafe")
            # Check both LOGIN and effective role, including direct column grants.
            for principal in ("session_user", "current_user"):
                if not conn.scalar(
                    text(f"""SELECT
                      (SELECT count(*) = 3 FROM pg_catalog.pg_class
                        WHERE oid IN ('marathon.registrations'::regclass,
                          'marathon.event_bib_rules'::regclass,
                          'marathon.event_upload_windows'::regclass)
                          AND relrowsecurity AND relforcerowsecurity)
                      AND NOT EXISTS (
                        SELECT 1 FROM pg_catalog.pg_attribute a
                        WHERE a.attrelid='marathon.registrations'::regclass
                          AND a.attnum > 0 AND NOT a.attisdropped
                          AND a.attname NOT IN ('id','event_id','bib_number','status')
                          AND pg_catalog.has_column_privilege(
                            {principal},a.attrelid,a.attnum,'SELECT'))
                      AND NOT pg_catalog.has_table_privilege(
                        {principal},'marathon.registrations','INSERT,UPDATE,DELETE,TRUNCATE')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.registrations','INSERT,UPDATE')
                      AND pg_catalog.has_column_privilege(
                        {principal},'marathon.registrations','id','SELECT')
                      AND pg_catalog.has_column_privilege(
                        {principal},'marathon.registrations','event_id','SELECT')
                      AND pg_catalog.has_column_privilege(
                        {principal},'marathon.registrations','bib_number','SELECT')
                      AND pg_catalog.has_column_privilege(
                        {principal},'marathon.registrations','status','SELECT')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.registration_import_rows','SELECT')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.registration_import_batches','SELECT')
                      AND NOT pg_catalog.has_table_privilege(
                        {principal},'marathon.event_bib_rules','INSERT,UPDATE,DELETE,TRUNCATE')
                      AND NOT pg_catalog.has_table_privilege(
                        {principal},'marathon.event_upload_windows','INSERT,UPDATE,DELETE,TRUNCATE')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.event_bib_rules','INSERT,UPDATE')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.event_upload_windows','INSERT,UPDATE')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.participant_consent_events','SELECT')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.face_enrollments','SELECT')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.photo_registration_matches','INSERT,UPDATE')
                      AND NOT pg_catalog.has_any_column_privilege(
                        {principal},'marathon.photo_match_reviews','INSERT,UPDATE')
                      AND NOT pg_catalog.has_column_privilege(
                        {principal},'marathon.photos','original_object_key','UPDATE')
                      AND NOT pg_catalog.has_column_privilege(
                        {principal},'marathon.photos','publication_status','UPDATE')
                    """)
                ):
                    raise RuntimeError("Worker privacy migration is missing or unsafe")

    def verify_validation(self) -> None:
        """P3-007 startup gate; the legacy worker's 0010-only checks remain available."""
        self.verify()
        with catalog_connection(self.worker) as conn:
            if not conn.scalar(
                text("""SELECT
                to_regclass('marathon.photo_validation_jobs') IS NOT NULL AND
                to_regclass('marathon.job_publications') IS NOT NULL AND
                to_regprocedure('marathon.lock_validation_scope(uuid)') IS NOT NULL""")
            ):
                raise RuntimeError("Validation security migration is missing or unsafe")
            for principal in ("session_user", "current_user"):
                if not conn.scalar(
                    text(f"""SELECT
                    (SELECT count(*)=2 FROM pg_class WHERE oid IN
                      ('marathon.photo_validation_jobs'::regclass,
                      'marathon.job_publications'::regclass)
                      AND relrowsecurity AND relforcerowsecurity)
                    AND has_function_privilege({principal},
                    'marathon.lock_validation_scope(uuid)','EXECUTE')
                    AND NOT has_table_privilege({principal},'marathon.photo_validation_jobs',
                    'INSERT,DELETE,TRUNCATE')
                    AND NOT has_any_column_privilege({principal},
                    'marathon.photo_validation_jobs','INSERT')
                    AND NOT has_column_privilege({principal},'marathon.photo_validation_jobs',
                    'organization_id','UPDATE')
                    AND NOT has_column_privilege({principal},'marathon.photo_validation_jobs',
                    'upload_session_id','UPDATE')
                    AND NOT has_column_privilege({principal},'marathon.photo_validation_jobs',
                    'source_filename','UPDATE')
                    AND NOT has_table_privilege({principal},'marathon.photo_upload_sessions',
                    'INSERT,UPDATE,DELETE,TRUNCATE')
                    AND NOT has_any_column_privilege({principal},
                    'marathon.photo_upload_sessions','INSERT,UPDATE')
                    AND NOT has_column_privilege({principal},'marathon.photo_upload_sessions',
                    'provider_multipart_upload_id','SELECT')
                    AND NOT has_table_privilege({principal},'marathon.photo_upload_batches',
                    'INSERT,UPDATE,DELETE,TRUNCATE')
                    AND NOT has_any_column_privilege({principal},
                    'marathon.photo_upload_batches','INSERT,UPDATE')
                    AND NOT has_any_column_privilege({principal},'marathon.app_users','SELECT')
                    AND NOT has_any_column_privilege({principal},'marathon.organizations','SELECT')
                    AND NOT has_any_column_privilege({principal},
                    'marathon.event_staff_assignments','SELECT')
                    AND NOT has_column_privilege({principal},'marathon.job_publications',
                    'organization_id','UPDATE')
                    AND NOT has_column_privilege({principal},'marathon.job_publications',
                    'purpose','UPDATE')
                    AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE
                    rolname='marathon_validation_authority'
                      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR
                      rolcreaterole OR rolreplication))
                    AND NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE
                      member='marathon_validation_authority'::regrole OR
                      roleid='marathon_validation_authority'::regrole)
                    AND (SELECT count(*)=4 FROM pg_proc WHERE oid IN
                      ('marathon.lock_validation_scope(uuid)'::regprocedure,
                       'marathon.guard_validation_result()'::regprocedure,
                       'marathon.guard_original_reference()'::regprocedure,
                       'marathon.guard_validation_receipt()'::regprocedure)
                      AND prosecdef AND proowner='marathon_validation_authority'::regrole
                      AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp'])
                    AND NOT EXISTS (SELECT 1 FROM pg_proc p, LATERAL aclexplode(p.proacl) a
                      WHERE p.oid IN ('marathon.lock_validation_scope(uuid)'::regprocedure,
                        'marathon.guard_validation_result()'::regprocedure,
                        'marathon.guard_original_reference()'::regprocedure,
                       'marathon.guard_validation_receipt()'::regprocedure)
                      AND a.grantee=0 AND a.privilege_type='EXECUTE')
                    AND (SELECT count(*)=4 FROM pg_trigger WHERE NOT tgisinternal AND tgenabled='O'
                      AND (tgrelid='marathon.photos'::regclass AND tgname='original_reference_guard'
                        OR tgrelid='marathon.photo_validation_jobs'::regclass AND tgname IN
                        ('validation_result_guard','validation_insert_guard')
                        OR tgrelid='marathon.photo_upload_sessions'::regclass AND
                        tgname='validation_receipt_guard'))
                """)
                ):
                    raise RuntimeError("Validation security migration is missing or unsafe")

    def verify_cleanup(self) -> None:
        """0013 adds scoped functions, never direct worker receipt/batch writes."""
        signatures = (
            "prepare_upload_cleanup(uuid,integer)",
            "claim_upload_cleanup(uuid,uuid)",
            "lock_upload_cleanup(uuid,uuid,uuid)",
            "finish_upload_cleanup(uuid,uuid,uuid,text)",
            "retry_upload_cleanup(uuid,uuid)",
            "upload_original_referenced(uuid,uuid)",
        )
        with catalog_connection(self.worker) as conn:
            if not conn.scalar(
                text("SELECT to_regclass('marathon.upload_cleanup_jobs') IS NOT NULL")
            ):
                raise RuntimeError("Upload cleanup security migration is missing or unsafe")
            for principal in ("session_user", "current_user"):
                if not conn.scalar(
                    text(f"""SELECT
                    current_setting('default_transaction_isolation')='read committed'
                    AND current_setting('transaction_isolation')='read committed'
                    AND
                    (SELECT count(*)=5 FROM pg_class WHERE oid IN
                      ('marathon.upload_cleanup_jobs'::regclass,'marathon.upload_batch_cleanup_state'::regclass,
                       'marathon.photo_upload_sessions'::regclass,
                       'marathon.photo_upload_batches'::regclass,'marathon.photos'::regclass)
                      AND relrowsecurity AND relforcerowsecurity)
                    AND EXISTS(SELECT FROM pg_policy WHERE
                      polrelid='marathon.photos'::regclass AND polname='cleanup_reference_safety'
                      AND polroles=ARRAY['marathon_upload_cleanup'::regrole::oid] AND polcmd='r'
                      AND pg_get_expr(polqual,polrelid)='true')
                    AND NOT has_any_column_privilege({principal},
                      'marathon.upload_cleanup_jobs','SELECT,INSERT,UPDATE,REFERENCES')
                    AND NOT has_table_privilege({principal},
                      'marathon.upload_cleanup_jobs','DELETE,TRUNCATE,TRIGGER')
                    AND NOT has_any_column_privilege({principal},
                      'marathon.upload_batch_cleanup_state','SELECT,INSERT,UPDATE,REFERENCES')
                    AND NOT has_table_privilege({principal},
                      'marathon.upload_batch_cleanup_state','DELETE,TRUNCATE,TRIGGER')
                    AND NOT has_schema_privilege('marathon_upload_cleanup','marathon','CREATE')
                    AND NOT EXISTS(SELECT FROM pg_roles WHERE rolname='marathon_upload_cleanup'
                      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole
                        OR rolreplication))
                    AND NOT EXISTS(SELECT FROM pg_auth_members WHERE
                      member='marathon_upload_cleanup'::regrole
                        OR roleid='marathon_upload_cleanup'::regrole)
                    AND NOT has_any_column_privilege('marathon_upload_cleanup',
                      'marathon.registrations','SELECT,INSERT,UPDATE')
                    AND NOT has_table_privilege('marathon_upload_cleanup',
                      'marathon.photo_upload_sessions','DELETE,TRUNCATE')
                    AND NOT has_table_privilege('marathon_upload_cleanup',
                      'marathon.photos','INSERT,UPDATE,DELETE,TRUNCATE')
                    AND NOT EXISTS(SELECT FROM pg_attribute a WHERE
                      a.attrelid='marathon.photos'::regclass AND a.attnum>0 AND NOT a.attisdropped
                      AND a.attname NOT IN ('id','organization_id','event_id','upload_batch_id',
                        'original_object_key') AND has_column_privilege(
                        'marathon_upload_cleanup',a.attrelid,a.attnum,'SELECT'))
                    AND (SELECT count(*)=3 FROM pg_trigger WHERE NOT tgisinternal AND tgenabled='O'
                      AND tgfoid='marathon.guard_upload_cleanup()'::regprocedure
                      AND tgname IN ('upload_cleanup_intent','rejected_cleanup_intent',
                        'upload_batch_reconcile'))
                """)
                ):
                    raise RuntimeError("Upload cleanup security migration is missing or unsafe")
                for signature in (*signatures, "guard_upload_cleanup()"):
                    if not conn.scalar(
                        text(f"""SELECT EXISTS(SELECT 1 FROM pg_proc
                        WHERE oid=to_regprocedure(:signature) AND prosecdef
                          AND proowner='marathon_upload_cleanup'::regrole
                          AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp'])
                        AND NOT EXISTS(SELECT 1 FROM pg_proc p,LATERAL aclexplode(p.proacl) a
                          WHERE p.oid=to_regprocedure(:signature) AND a.privilege_type='EXECUTE'
                            AND (a.grantee NOT IN ('marathon_upload_cleanup'::regrole,
                              'marathon_worker_role'::regrole) OR a.is_grantable
                              AND a.grantee='marathon_worker_role'::regrole))
                        AND (:trigger OR has_function_privilege({principal},:signature,'EXECUTE'))
                    """),
                        {
                            "signature": "marathon." + signature,
                            "trigger": signature == "guard_upload_cleanup()",
                        },
                    ):
                        raise RuntimeError("Upload cleanup security migration is missing or unsafe")

    @contextmanager
    def tenant(self, organization_id: UUID) -> Iterator[Session]:
        with Session(self.worker) as session, session.begin():
            session.execute(
                text("SELECT pg_catalog.set_config('marathon.organization_id', :org, true)"),
                {"org": str(organization_id)},
            )
            yield session

    def close(self) -> None:
        self.worker.dispose()


class Database:
    def __init__(self, settings: Settings):
        self._admission_lock = Lock()
        self._mutations: dict[UUID, int] = {}
        self._uploads: dict[UUID, int] = {}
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
                text(
                    """SELECT
                pg_catalog.to_regprocedure('marathon.list_user_invitations(uuid)') IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                'marathon.list_user_invitations(uuid)', 'EXECUTE')
                AND pg_catalog.to_regprocedure(
                  'marathon.resolve_own_invitation(uuid,uuid)')
                  IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                'marathon.resolve_own_invitation(uuid,uuid)', 'EXECUTE')
                AND """
                    + _no_direct_read("marathon.organization_memberships")
                )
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
                text(
                    """SELECT pg_catalog.to_regprocedure('marathon.admin_list_organizations(uuid)')
                  IS NOT NULL AND pg_catalog.has_function_privilege(current_user,
                  'marathon.admin_list_organizations(uuid)', 'EXECUTE')
                  AND """
                    + _no_direct_read("marathon.platform_admins")
                )
            ):
                raise RuntimeError("Platform admin migration is missing or unsafe")
            if not conn.scalar(
                text(
                    """SELECT
                pg_catalog.to_regprocedure(
                  'marathon.admin_get_fee_contract(uuid,uuid,uuid)')
                  IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                  'marathon.admin_get_fee_contract(uuid,uuid,uuid)', 'EXECUTE')
                AND """
                    + _no_direct_read("marathon.event_fee_contracts")
                )
            ):
                raise RuntimeError("Platform admin contract read migration is missing or unsafe")
            # P6-039: platform inspection is available only through the reviewed definers.
            overview_functions = (
                "admin_overview(uuid,uuid,uuid)",
                "admin_browse_events(uuid,uuid,text,text,integer,uuid)",
                "admin_event_detail(uuid,uuid)",
                "admin_organization_staff(uuid,uuid,integer,uuid)",
                "admin_activity(uuid,uuid,uuid,integer,timestamptz,uuid)",
                "admin_update_event_details(uuid,uuid,text,text,timestamptz,text,text)",
                "admin_statistics(uuid,integer,uuid)",  # P6-065
                # P6-067
                "admin_event_review_queue(uuid)",
                "admin_review_event(uuid,uuid,text,text,boolean,text,text)",
                "admin_set_event_hidden(uuid,uuid,boolean)",
                # P6-069
                "admin_photo_email_settings(uuid)",
                "admin_set_photo_email_limit(uuid,integer)",
            )
            for signature in overview_functions:
                if not conn.scalar(
                    text("""SELECT coalesce(bool_and(p.prosecdef
                      AND pg_catalog.pg_get_userbyid(p.proowner)='marathon_platform_admin_resolver'
                      AND p.proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']::text[]
                      AND pg_catalog.has_function_privilege(current_user,p.oid,'EXECUTE')
                      AND NOT EXISTS(SELECT 1 FROM pg_catalog.aclexplode(coalesce(p.proacl,
                        pg_catalog.acldefault('f',p.proowner))) a WHERE a.grantee=0)),false)
                      FROM pg_catalog.pg_proc p
                      WHERE p.oid=pg_catalog.to_regprocedure(:signature)"""),
                    {"signature": "marathon." + signature},
                ):
                    raise RuntimeError("Platform overview migration is missing or unsafe")
            if not conn.scalar(text("SELECT " + _no_direct_read("marathon.events"))):
                raise RuntimeError("Platform overview credentials expose event tables")
        with catalog_connection(self.app) as conn:
            if not conn.scalar(
                text(
                    """SELECT
                pg_catalog.to_regprocedure('marathon.lock_mutation_identity(uuid)') IS NOT NULL
                AND pg_catalog.has_function_privilege(current_user,
                  'marathon.lock_mutation_identity(uuid)', 'EXECUTE')
                AND """
                    + _no_direct_read("marathon.app_users")
                    + " AND "
                    + _no_direct_read("marathon.mutation_identity_tickets")
                )
            ):
                raise RuntimeError("Mutation identity guard migration is missing or unsafe")
        if self.public is not None:
            check_role(self.public, "marathon_public_role")
            with catalog_connection(self.public) as conn:
                # Migration 0005 (S4/S5): directory functions only; no organizations grant.
                if not conn.scalar(
                    text(
                        """SELECT pg_catalog.to_regprocedure(
                  'marathon.public_visible_event(uuid)')
                  IS NOT NULL
                      AND pg_catalog.has_function_privilege(current_user,
                      'marathon.public_visible_event(uuid)', 'EXECUTE')
                      AND """
                        + _no_direct_read("marathon.organizations")
                    )
                ):
                    raise RuntimeError("Public directory migration is missing or unsafe")

    @contextmanager
    def mutation_admission(self, organization_id: UUID) -> Iterator[None]:
        # Fail fast before pool checkout. At most two contending writes per tenant,
        # four total, leaving capacity in both ten-connection pools for other work.
        with self._admit(self._mutations, organization_id, total=4):
            yield

    @contextmanager
    def upload_admission(self, organization_id: UUID) -> Iterator[None]:
        # Photographer upload transactions can wait on a bounded S3 call. They get a
        # separate pool (two per tenant, three total) so they can never occupy the
        # owner/admin write slots needed to revoke them or close an upload window.
        # Four staff plus three upload connections stay within the ten-connection pool.
        with self._admit(self._uploads, organization_id, total=3):
            yield

    @contextmanager
    def _admit(
        self, counts: dict[UUID, int], organization_id: UUID, *, total: int
    ) -> Iterator[None]:
        with self._admission_lock:
            count = counts.get(organization_id, 0)
            if count >= 2 or sum(counts.values()) >= total:
                raise unavailable()
            counts[organization_id] = count + 1
        try:
            yield
        finally:
            with self._admission_lock:
                count = counts[organization_id] - 1
                if count:
                    counts[organization_id] = count
                else:
                    del counts[organization_id]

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
