"""Upgrade populated 0006 data in a second, disposable PostgreSQL database."""

import os
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import SecretStr
from sqlalchemy.engine import make_url
from test_staff import FakeProvisioner, headers, invite

from marathon_api.errors import denied
from marathon_api.main import create_app

ROOT = Path(__file__).resolve().parents[3]
TABLES = (
    "organizations",
    "app_users",
    "organization_memberships",
    "events",
    "event_staff_assignments",
    "platform_admins",
)


def rows(conn):
    return {
        table: conn.execute(
            sql.SQL(
                "SELECT to_jsonb(t)-'invitation_revision' FROM marathon.{} t ORDER BY id"
            ).format(sql.Identifier(table))
            if table != "platform_admins"
            else "SELECT to_jsonb(t) FROM marathon.platform_admins t ORDER BY user_id"
        ).fetchall()
        for table in TABLES
    }


def security(conn):
    """Existing ACLs, role attributes/grants, RLS, policies and resolver stay unchanged."""
    return [
        conn.execute(query).fetchall()
        for query in [
            "SELECT c.relname,c.relowner,c.relacl,c.relrowsecurity,c.relforcerowsecurity "
            "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='marathon' AND c.relkind='r' ORDER BY c.relname",
            "SELECT * FROM pg_policies WHERE schemaname='marathon' ORDER BY tablename,policyname",
            "SELECT * FROM pg_auth_members ORDER BY roleid,member,grantor",
            "SELECT rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolbypassrls "
            "FROM pg_roles WHERE rolname LIKE 'marathon_%' ORDER BY rolname",
            "SELECT pg_get_functiondef(oid),proowner,proacl FROM pg_proc "
            "WHERE oid='marathon.list_user_memberships(uuid)'::regprocedure",
            "SELECT conname,pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid IN ('marathon.organization_memberships'::regclass, "
            "'marathon.event_staff_assignments'::regclass) "
            "AND conname NOT LIKE '%invitation_revision%' ORDER BY conrelid,conname",
        ]
    ]


def populate(conn):
    orgs = [uuid4() for _ in range(3)]
    users = [uuid4() for _ in range(11)]
    members = [uuid4() for _ in users]
    for index, (org, status) in enumerate(
        zip(orgs, ["active", "pending", "suspended"], strict=True)
    ):
        conn.execute(
            "INSERT INTO marathon.organizations(id,name,slug,status) VALUES (%s,%s,%s,%s)",
            (org, "Synthetic migration", f"upgrade-{index}", status),
        )
    roles = [
        "owner",
        "admin",
        "billing",
        "photographer",
        "viewer",
        "owner",
        "viewer",
        "photographer",
        "viewer",
        "photographer",
        "viewer",
    ]
    states = [
        "active",
        "active",
        "active",
        "revoked",
        "invited",
        "invited",
        "invited",
        "invited",
        "revoked",
        "active",
        "active",
    ]
    subjects = ["owner-a", *[str(uuid4()) for _ in users[1:]]]
    for index, (user, member, role, status) in enumerate(
        zip(users, members, roles, states, strict=True)
    ):
        conn.execute(
            "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES (%s,%s,%s)",
            (user, subjects[index], f"migration-{index}@example.invalid"),
        )
        conn.execute(
            "INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s)",
            (member, orgs[index - 4 if index in {5, 6} else 0], user, role, status),
        )
    # A revoke/reissue performed by 0006 had no revision or assignment invalidation.
    for index in [4, 7]:
        conn.execute(
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            (members[index],),
        )
        conn.execute(
            "UPDATE marathon.organization_memberships SET status='invited' WHERE id=%s",
            (members[index],),
        )
    events = [uuid4() for _ in range(3)]
    for index, event in enumerate(events):
        conn.execute(
            "INSERT INTO marathon.events(id,organization_id,name,slug) VALUES (%s,%s,%s,%s)",
            (event, orgs[0], "Synthetic upgrade", f"upgrade-{index}"),
        )
    for member, event_role, status in [
        (members[0], "manager", "active"),
        (members[2], "viewer", "revoked"),
        (members[3], "photographer", "active"),
        (members[4], "viewer", "active"),
        (members[7], "photographer", "active"),
        (members[8], "viewer", "active"),
        (members[9], "photographer", "active"),
        (members[10], "viewer", "active"),
    ]:
        conn.execute(
            "INSERT INTO marathon.event_staff_assignments"
            "(organization_id,event_id,membership_id,event_role,status) VALUES (%s,%s,%s,%s,%s)",
            (orgs[0], events[0], member, event_role, status),
        )
    conn.execute("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (users[0],))
    return orgs, users, members, subjects, events


def verify_event_access(settings, database, org, members, subjects, events):
    """Real HTTP acceptance and event checks on scoped LOGINs in the upgraded database."""

    def dsn(secret):
        return SecretStr(
            make_url(secret.get_secret_value())
            .set(database=database)
            .render_as_string(hide_password=False)
        )

    config = settings.model_copy(
        update={
            "app_dsn": dsn(settings.app_dsn),
            "identity_dsn": dsn(settings.identity_dsn),
            "public_dsn": None,
        }
    )

    class Verifier:
        def verify(self, token):
            if token not in subjects:
                raise denied(401)
            return token

    provider = FakeProvisioner()
    provider.subjects.update(
        {f"migration-{i}@example.invalid": subject for i, subject in enumerate(subjects)}
    )
    with TestClient(
        create_app(config, verifier=Verifier(), provisioner=provider), base_url="https://testserver"
    ) as client:

        def access(event, subject):
            return client.get(f"/v1/organizer/events/{event}", headers=headers(subject)).status_code

        for index in [9, 10]:  # Existing active photographer/viewer retain valid access.
            assert access(events[0], subjects[index]) == 200
        for index, role in [(7, "photographer"), (4, "viewer"), (3, "photographer"), (8, "viewer")]:
            mid, subject = str(members[index]), subjects[index]
            assert access(events[0], subject) == 404
            if index in {3, 8}:
                assert (
                    invite(
                        client, f"migration-{index}@example.invalid", role, "owner-a", org
                    ).status_code
                    == 201
                )
            current = client.get("/v1/staff/invitations", headers=headers(subject)).json()["items"][
                0
            ]
            assert current["membershipId"] == mid
            assert current["invitationRevision"] == (2 if index in {3, 8} else 1)
            # A fresh, explicit assignment to a different event before acceptance survives.
            assert (
                client.put(
                    f"/v1/organizer/events/{events[1]}/staff/{mid}",
                    headers=headers(),
                    json={"eventRole": role},
                ).status_code
                == 200
            )
            path = f"/v1/staff/invitations/{mid}/accept"
            for _ in range(2):
                assert (
                    client.post(
                        path,
                        headers=headers(subject),
                        json={"invitationRevision": current["invitationRevision"]},
                    ).status_code
                    == 200
                )
                assert access(events[0], subject) == 403
                assert access(events[1], subject) == 200
                assert access(events[2], subject) == 403


def test_populated_0006_to_0007_preserves_data_and_security(settings, monkeypatch):
    source = os.environ["MARATHON_TEST_DSN"]
    parts = conninfo_to_dict(source)
    assert parts["dbname"].startswith("marathon_photo_test_")
    assert parts.get("host") in {"localhost", "127.0.0.1", "db"}
    with psycopg.connect(source) as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == parts["dbname"]
    database = f"marathon_photo_test_upgrade_{uuid4().hex}"
    admin = make_conninfo(source, dbname="postgres")
    target = make_conninfo(source, dbname=database)
    config = Config(str(ROOT / "alembic.ini"))
    created = False
    try:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
        with psycopg.connect(target) as conn:
            conn.execute((ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text())
        monkeypatch.setenv("MARATHON_MIGRATION_DSN", target)
        command.upgrade(config, "0006")
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0006",)
            orgs, users, members, subjects, events = populate(conn)
            before_data, before_security = rows(conn), security(conn)
        # Force a real audit INSERT failure: the entire migration, including its new
        # column, cleanup and version stamp, must roll back before a successful retry.
        with psycopg.connect(target) as conn:
            conn.execute("""CREATE FUNCTION public.fail_upgrade_audit() RETURNS trigger
                LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic audit failure'; END $$;
                CREATE TRIGGER fail_upgrade_audit BEFORE INSERT ON marathon.audit_events
                FOR EACH ROW EXECUTE FUNCTION public.fail_upgrade_audit()""")
        import pytest
        from sqlalchemy.exc import DBAPIError

        with pytest.raises(DBAPIError):
            command.upgrade(config, "0007")
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0006",)
            assert rows(conn) == before_data
            assert conn.execute("SELECT count(*) FROM marathon.audit_events").fetchone() == (0,)
            assert not conn.execute(
                "SELECT EXISTS(SELECT FROM information_schema.columns "
                "WHERE table_schema='marathon' AND table_name="
                "'organization_memberships' AND column_name='invitation_revision')"
            ).fetchone()[0]
            conn.execute(
                "DROP TRIGGER fail_upgrade_audit ON marathon.audit_events; "
                "DROP FUNCTION public.fail_upgrade_audit()"
            )
        command.upgrade(config, "0007")
        expected = deepcopy(before_data)
        invalidated = set()
        for (assignment,) in expected["event_staff_assignments"]:
            if assignment["membership_id"] in {str(members[i]) for i in [3, 4, 7, 8]}:
                assignment["status"] = "revoked"
                invalidated.add((assignment["membership_id"], assignment["event_id"]))
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",)
            assert rows(conn) == expected
            assert security(conn) == before_security
            assert conn.execute(
                "SELECT invitation_revision,count(*) FROM marathon.organization_memberships "
                "GROUP BY invitation_revision"
            ).fetchall() == [(1, 11)]
            migration_audits = conn.execute(
                "SELECT resource_id,event_id,actor_user_id,action,"
                "resource_type,safe_metadata FROM marathon.audit_events"
            ).fetchall()
            assert len(migration_audits) == 4
            assert {(str(row[0]), str(row[1])) for row in migration_audits} == invalidated
            assert all(
                row[2:]
                == (
                    None,
                    "staff_assignment.invalidated",
                    "organization_membership",
                    {"source": "migration_0007", "reason": "legacy_inactive_membership"},
                )
                for row in migration_audits
            )
            assert conn.execute(
                "SELECT has_column_privilege('marathon_membership_resolver', "
                "'marathon.app_users','id','SELECT'), "
                "has_column_privilege('marathon_membership_resolver', "
                "'marathon.app_users','status','SELECT'), "
                "has_column_privilege('marathon_membership_resolver', "
                "'marathon.app_users','email_normalized','SELECT')"
            ).fetchone() == (True, True, False)
            conn.execute("SET LOCAL ROLE marathon_identity_role")
            assert conn.execute(
                "SELECT membership_id,organization_id,role,invitation_revision "
                "FROM marathon.list_user_invitations(%s)",
                (users[4],),
            ).fetchall() == [(members[4], orgs[0], "viewer", 1)]
            for index in [0, 3, 5, 6]:
                assert (
                    conn.execute(
                        "SELECT * FROM marathon.list_user_invitations(%s)", (users[index],)
                    ).fetchall()
                    == []
                )
            assert (
                conn.execute(
                    "SELECT * FROM marathon.resolve_own_invitation(%s,%s)", (users[0], members[4])
                ).fetchall()
                == []
            )
            assert not conn.execute(
                "SELECT has_table_privilege(current_user, "
                "'marathon.organization_memberships','SELECT')"
            ).fetchone()[0]
        command.upgrade(config, "0007")  # Already applied: no replay or data alteration.
        with psycopg.connect(target) as conn:
            assert rows(conn) == expected
            assert security(conn) == before_security
            assert conn.execute("SELECT count(*) FROM marathon.audit_events").fetchone() == (4,)
        # Runtime now requires the separately tested 0008 guard. Preserve all 0007
        # data/ACL assertions above before applying that later migration.
        command.upgrade(config, "0008")
        verify_event_access(settings, database, orgs[0], members, subjects, events)
        with psycopg.connect(target) as conn:
            assert conn.execute(
                "SELECT count(*) FROM marathon.audit_events WHERE action='membership.accepted'"
            ).fetchone() == (4,)
            assert conn.execute(
                "SELECT count(*) FROM marathon.audit_events "
                "WHERE safe_metadata->>'source'='migration_0007'"
            ).fetchone() == (4,)
    finally:
        if created:
            assert database.startswith("marathon_photo_test_upgrade_")
            with psycopg.connect(admin, autocommit=True) as conn:
                conn.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                )
