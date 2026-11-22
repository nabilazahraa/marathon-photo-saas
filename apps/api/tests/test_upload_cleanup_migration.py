"""Migration 0013 upgrade/backfill/rollback/replay on a disposable PostgreSQL DB."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[3]


def test_upload_cleanup_migration_upgrade_failure_backfill_and_replay():
    source = os.environ["MARATHON_TEST_DSN"]
    admin = make_conninfo(source, dbname="postgres")
    name = "marathon_photo_test_p3010_" + uuid4().hex[:12]
    target = make_conninfo(source, dbname=name)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with psycopg.connect(target) as conn:
            conn.execute((ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text())
        env = {**os.environ, "MARATHON_MIGRATION_DSN": target}

        def migrate(revision):
            return subprocess.run(
                [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", revision],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

        assert migrate("0012").returncode == 0
        org, event, user, member, batch, expired, rejected = [uuid4() for _ in range(7)]
        with psycopg.connect(target) as conn:
            conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(org),))
            conn.execute(
                "INSERT INTO marathon.organizations(id,name,slug) VALUES(%s,'Synthetic',%s)",
                (org, str(org)),
            )
            conn.execute(
                "INSERT INTO marathon.events(id,organization_id,name,slug) VALU"
                "ES(%s,%s,'Synthetic',%s)",
                (event, org, str(event)),
            )
            conn.execute(
                "INSERT INTO marathon.app_users(id,auth_subject,email_normalize"
                "d) VALUES(%s,%s,'synthetic@migration.invalid')",
                (user, str(user)),
            )
            conn.execute(
                "INSERT INTO marathon.organization_memberships(id,organization_"
                "id,user_id,role,status) VALUES(%s,%s,%s,'photographer','active"
                "')",
                (member, org, user),
            )
            conn.execute(
                "INSERT INTO marathon.photo_upload_batches(id,organization_id,e"
                "vent_id,uploader_membership_id) VALUES(%s,%s,%s,%s)",
                (batch, org, event, member),
            )
            for identifier, status in [(expired, "expired"), (rejected, "completed")]:
                key = f"originals/{org}/{event}/{identifier.hex}.bin"
                conn.execute(
                    """INSERT INTO marathon.photo_upload_sessions(id,organization_id,event_id,
                  upload_batch_id,object_key,status,expires_at,completed_at)
                  VALUES(%s,%s,%s,%s,%s,%s,now()+interval '1 hour',now())""",
                    (identifier, org, event, batch, key, status),
                )
            conn.execute(
                "INSERT INTO marathon.photo_validation_jobs(organization_id,eve"
                "nt_id,upload_session_id,status,rejection_code) VALUES(%s,%s,%s"
                ",'rejected','invalid_image')",
                (org, event, rejected),
            )
            old_guard = conn.execute(
                "SELECT pg_get_functiondef('marathon.guard_original_reference()'::regprocedure)"
            ).fetchone()
            conn.execute("""CREATE FUNCTION public.reject_p3010_stamp() RETURNS trigger
              LANGUAGE plpgsql
              AS $$ BEGIN IF NEW.version_num='0013' THEN
                RAISE EXCEPTION 'synthetic late cleanup failure';
              END IF; RETURN NEW; END $$;
              CREATE TRIGGER reject_p3010_stamp BEFORE UPDATE ON public.alembic_version
                FOR EACH ROW EXECUTE FUNCTION public.reject_p3010_stamp()""")
        failed = migrate("head")
        assert failed.returncode != 0 and "synthetic late cleanup failure" in failed.stdout
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0012",
            )
            assert conn.execute(
                "SELECT to_regclass('marathon.upload_cleanup_jobs')"
            ).fetchone() == (None,)
            assert (
                conn.execute(
                    "SELECT pg_get_functiondef('marathon.guard_original_reference()'::regprocedure)"
                ).fetchone()
                == old_guard
            )
            conn.execute(
                "DROP TRIGGER reject_p3010_stamp ON public.alembic_version; DRO"
                "P FUNCTION public.reject_p3010_stamp()"
            )
        assert migrate("0013").returncode == 0
        assert migrate("0013").returncode == 0
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0013",
            )
            assert conn.execute(
                "SELECT reason,count(*) FROM marathon.upload_cleanup_jobs GROUP"
                " BY reason ORDER BY reason"
            ).fetchall() == [("abandoned", 1), ("rejected", 1)]
            assert conn.execute(
                "SELECT original_count FROM marathon.photo_upload_batches"
            ).fetchone() == (0,)
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
