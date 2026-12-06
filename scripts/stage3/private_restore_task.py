"""SELECT-only source/restore comparison inside the existing private ECS task."""

import hashlib
import json
import os

import psycopg

from marathon_api.hosted_runtime import database_url

CATALOG_SQL = """
SELECT jsonb_build_object(
 'roles', (SELECT jsonb_agg(to_jsonb(r) ORDER BY r.rolname) FROM
   (SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,
      rolreplication,rolbypassrls,rolconnlimit,rolconfig FROM pg_roles
      WHERE rolname LIKE 'marathon_%') r),
 'memberships', (SELECT jsonb_agg(to_jsonb(m) ORDER BY m.member,m.granted,m.grantor)
   FROM (SELECT a.rolname AS member,b.rolname AS granted,g.rolname AS grantor,
       x.admin_option,x.inherit_option,x.set_option
     FROM pg_auth_members x JOIN pg_roles a ON a.oid=x.member
       JOIN pg_roles b ON b.oid=x.roleid JOIN pg_roles g ON g.oid=x.grantor
     WHERE a.rolname LIKE 'marathon_%' OR b.rolname LIKE 'marathon_%') m),
 'schema', (SELECT jsonb_build_array(pg_get_userbyid(nspowner),nspacl::text)
   FROM pg_namespace WHERE nspname='marathon'),
 'relations', (SELECT jsonb_agg(to_jsonb(t) ORDER BY t.relname) FROM
   (SELECT c.relname,c.relkind,c.relrowsecurity,c.relforcerowsecurity,
       pg_get_userbyid(c.relowner) AS owner,c.relacl::text
     FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE n.nspname='marathon') t),
 'columns', (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.relname,a.attnum) FROM
   (SELECT c.relname,a.attnum,a.attname,format_type(a.atttypid,a.atttypmod) AS type,
       a.attnotnull,a.attacl::text,pg_get_expr(d.adbin,d.adrelid) AS expression
     FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
       JOIN pg_namespace n ON n.oid=c.relnamespace
       LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
     WHERE n.nspname='marathon' AND a.attnum>0 AND NOT a.attisdropped) a),
 'policies', (SELECT jsonb_agg(to_jsonb(p) ORDER BY p.tablename,p.policyname)
     FROM pg_policies p WHERE schemaname='marathon'),
 'functions', (SELECT jsonb_agg(to_jsonb(f) ORDER BY f.signature) FROM
   (SELECT p.oid::regprocedure::text AS signature,pg_get_userbyid(p.proowner) AS owner,
       p.prosecdef,p.proconfig,p.proacl::text,pg_get_functiondef(p.oid) AS definition
     FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
     WHERE n.nspname='marathon') f),
 'defaults', (SELECT jsonb_agg(to_jsonb(d) ORDER BY d.owner,d.schema,d.kind) FROM
   (SELECT pg_get_userbyid(x.defaclrole) AS owner,n.nspname AS schema,
       x.defaclobjtype AS kind,x.defaclacl::text AS acl FROM pg_default_acl x
       LEFT JOIN pg_namespace n ON n.oid=x.defaclnamespace
     WHERE n.nspname='marathon' OR pg_get_userbyid(x.defaclrole) LIKE 'marathon_%') d)
)
"""


class CheckError(Exception):
    """Only fixed diagnostic labels can enter this exception."""


def require(condition: object, label: str) -> None:
    if not condition:
        raise CheckError(label)


def catalog_digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def connect(secret: dict[str, str], host: str) -> psycopg.Connection:
    dsn = database_url(secret, host, os.environ["MARATHON_DB_SSLROOTCERT"])
    connection = psycopg.connect(
        dsn.replace("postgresql+psycopg://", "postgresql://", 1),
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=5000 "
        "-c lock_timeout=2000 -c idle_in_transaction_session_timeout=10000 "
        "-c search_path=pg_catalog,marathon,pg_temp",
    )
    try:
        require(
            connection.execute("SELECT current_setting('transaction_read_only')").fetchone()
            == ("on",),
            "readonly_session",
        )
        require(
            connection.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()
            == (True,),
            "tls_session",
        )
        require(connection.info.server_version == 170011, "postgres_version")
        return connection
    except Exception:
        connection.close()
        raise


def verify_login(connection: psycopg.Connection, component: str) -> None:
    require(
        connection.execute("SELECT current_user,session_user").fetchone()
        == (f"marathon_{component}", f"marathon_{component}"),
        "runtime_login_binding",
    )
    roles = connection.execute("""WITH RECURSIVE a(oid) AS (
      SELECT oid FROM pg_roles WHERE rolname=session_user UNION
      SELECT m.roleid FROM pg_auth_members m JOIN a ON a.oid=m.member)
      SELECT rolname,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,rolreplication,rolcanlogin
      FROM pg_roles JOIN a USING(oid) ORDER BY rolname""").fetchall()
    require(
        roles
        == [
            (f"marathon_{component}", False, False, False, False, False, True),
            (f"marathon_{component}_role", False, False, False, False, False, False),
        ],
        "runtime_role_authority",
    )

    require(
        connection.execute(
            """SELECT NOT EXISTS(SELECT 1 FROM (
      SELECT c.relowner AS owner FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='marathon'
      UNION SELECT p.proowner FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='marathon'
      UNION SELECT nspowner FROM pg_namespace WHERE nspname='marathon'
      UNION SELECT datdba FROM pg_database WHERE datname=current_database()
      ) owned WHERE pg_get_userbyid(owner) IN (current_user,%s))""",
            (f"marathon_{component}_role",),
        ).fetchone()
        == (True,),
        "runtime_not_owner",
    )
    require(
        connection.execute(
            """SELECT NOT EXISTS(SELECT 1 FROM pg_auth_members m
              JOIN pg_roles a ON a.oid=m.member JOIN pg_roles b ON b.oid=m.roleid
              WHERE a.rolname IN (session_user,%s) AND
                (a.rolname<>session_user OR b.rolname<>%s OR m.admin_option))""",
            (f"marathon_{component}_role", f"marathon_{component}_role"),
        ).fetchone()
        == (True,),
        "runtime_role_authority",
    )


def read_catalog(connection: psycopg.Connection) -> tuple[str, bool, bool]:
    require(
        connection.execute("SELECT current_user,session_user").fetchone()
        == ("marathon_bootstrap", "marathon_bootstrap"),
        "bootstrap_login_binding",
    )
    require(
        connection.execute(
            "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        == (False, False),
        "bootstrap_authority",
    )
    require(
        connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
        == [("0016",)],
        "schema_0016",
    )
    require(
        connection.execute(
            "SELECT NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer')"
        ).fetchone()
        == (True,),
        "no_temporary_initializer",
    )
    grant_options = connection.execute(
        "SELECT has_function_privilege('marathon_schema_owner', p.oid, "
        "'EXECUTE WITH GRANT OPTION'), has_function_privilege(current_user, p.oid, "
        "'EXECUTE WITH GRANT OPTION') FROM pg_catalog.pg_proc p "
        "JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace "
        "WHERE n.nspname='marathon' AND p.proname='assert_platform_admin' "
        "AND p.proargtypes='2950'::oidvector"
    ).fetchone()
    return (
        catalog_digest(connection.execute(CATALOG_SQL).fetchone()[0]),
        grant_options[0],
        grant_options[1],
    )


def read_fixtures(connection: psycopg.Connection, payload: dict[str, object]) -> str:
    require(
        connection.execute("SELECT count(*) FROM marathon.events").fetchone() == (0,),
        "missing_tenant_denied",
    )
    org, event = payload["organization_id"], payload["event_id"]
    connection.execute("SELECT set_config('marathon.organization_id',%s,true)", (org,))
    require(
        connection.execute(
            "SELECT count(*) FROM marathon.organizations "
            "WHERE id=%s AND name='Demo Sports Pakistan' AND status='active'",
            (org,),
        ).fetchone()
        == (1,),
        "synthetic_organization",
    )
    require(
        connection.execute(
            "SELECT count(*) FROM marathon.events WHERE id=%s AND organization_id=%s "
            "AND name='Demo Karachi Marathon 2027'",
            (event, org),
        ).fetchone()
        == (1,),
        "synthetic_event_restored",
    )
    batches = connection.execute(
        "SELECT b.id,b.status,b.original_count,b.uploader_membership_id,m.user_id "
        "FROM marathon.photo_upload_batches b "
        "JOIN marathon.organization_memberships m ON "
        "(m.organization_id,m.id)=(b.organization_id,b.uploader_membership_id) "
        "JOIN marathon.event_staff_assignments a ON "
        "(a.organization_id,a.event_id,a.membership_id)="
        "(b.organization_id,b.event_id,b.uploader_membership_id) "
        "WHERE b.organization_id=%s AND b.event_id=%s AND m.role='photographer' "
        "AND m.status='active' AND a.event_role='photographer' AND a.status='active' "
        "ORDER BY b.id",
        (org, event),
    ).fetchall()
    require(len(batches) == 1 and batches[0][1:3] == ("processing", 0), "synthetic_batch_restored")
    rows = connection.execute(
        "SELECT s.id,s.status,s.completed_at IS NOT NULL,v.id,v.status,v.attempt_count "
        "FROM marathon.photo_upload_sessions s JOIN marathon.photo_validation_jobs v "
        "ON (v.organization_id,v.event_id,v.upload_session_id)="
        "(s.organization_id,s.event_id,s.id) WHERE s.organization_id=%s "
        "AND s.event_id=%s AND s.upload_batch_id=%s ORDER BY s.id",
        (org, event, batches[0][0]),
    ).fetchall()
    require(
        len(rows) == 5
        and all(row[1:3] == ("completed", True) and row[4:6] == ("queued", 0) for row in rows),
        "five_unattempted_jobs_restored",
    )
    # UUIDs stay in process memory; only equality booleans leave the task.
    return catalog_digest([[str(value) for value in row] for row in batches + rows])


def run(
    payload: dict[str, object],
    bootstrap: dict[str, str],
    credentials: dict[str, dict[str, str]],
    source_host: str,
    restore_host: str,
    connector=connect,
) -> dict[str, bool]:
    """Real database comparison; connector injection exists solely for local TLS QA."""
    fingerprints = []
    for host in (source_host, restore_host, source_host):
        with connector(bootstrap, host) as connection:
            catalog = read_catalog(connection)
        fixture = None
        for component, credential in credentials.items():
            with connector(credential, host) as connection:
                verify_login(connection, component)
                if component == "app":
                    fixture = read_fixtures(connection, payload)
        require(fixture is not None, "runtime_logins_verified")
        fingerprints.append((catalog, fixture))
    require(fingerprints[0] == fingerprints[1], "source_restore_catalog_fixtures_match")
    require(fingerprints[0] == fingerprints[2], "source_unchanged_during_verification")
    return {
        "restore_verified": True,
        "schema_0016": True,
        "source_roles_rls_grants_preserved": True,
        "runtime_logins_verified": True,
        "synthetic_fixtures_restored": True,
        "select_only_sessions": True,
        "source_unchanged_during_verification": True,
        "schema_owner_migration_grant_option": fingerprints[0][0][1],
        "bootstrap_migration_grant_option": fingerprints[0][0][2],
    }
