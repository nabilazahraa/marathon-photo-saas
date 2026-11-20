"""P3-003 real-LOGIN regression tests in an owned disposable PostgreSQL database.

Run explicitly in addition to scripts/db.py test; task allowed paths exclude the
shared harness and apps/api/tests. Requires local MARATHON_BOOTSTRAP_DSN.
"""

from __future__ import annotations

import importlib.util
import os
import re
import secrets
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import ValidationError
from sqlalchemy import text

from marathon_api.database import WorkerDatabase
from marathon_api.settings import WorkerSettings

ROOT = Path(__file__).resolve().parents[2]


@dataclass(repr=False)
class Sandbox:
    admin: str = field(repr=False)
    urls: dict[str, str] = field(repr=False)
    logins: dict[str, str]
    org: UUID
    event: UUID
    other_event: UUID
    foreign_org: UUID
    foreign_event: UUID
    users: dict[str, UUID]
    members: dict[str, UUID]
    subjects: dict[str, str]

    def connect(self, component: str) -> psycopg.Connection:
        return psycopg.connect(
            self.urls[component].replace("postgresql+psycopg://", "postgresql://")
        )


@pytest.fixture(scope="module")
def sandbox() -> Iterator[Sandbox]:
    source = os.environ.get("MARATHON_BOOTSTRAP_DSN")
    if not source:
        pytest.fail("P3-003 tests require a local MARATHON_BOOTSTRAP_DSN")
    parts = conninfo_to_dict(source)
    assert parts.get("host") in {"127.0.0.1", "localhost", "db"}
    admin = make_conninfo(source, dbname="postgres")
    suffix = uuid4().hex[:12]
    name = f"marathon_photo_test_p3003_{suffix}"
    assert name.startswith("marathon_photo_test_")
    target = make_conninfo(source, dbname=name)
    urls: dict[str, str] = {}
    logins: dict[str, str] = {}
    spec = importlib.util.spec_from_file_location("p3003_db_harness", ROOT / "scripts/db.py")
    assert spec and spec.loader
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with psycopg.connect(target) as conn:
            conn.execute((ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text())
        migration_env = {**os.environ, "MARATHON_MIGRATION_DSN": target}

        def migrate(revision: str) -> None:
            subprocess.run(
                [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", revision],
                cwd=ROOT,
                env=migration_env,
                check=True,
            )

        migrate("0009")
        org, event, other_event, foreign_org, foreign_event = [uuid4() for _ in range(5)]
        roles = ["owner", "admin", "photographer", "billing", "viewer"]
        users = {role: uuid4() for role in roles}
        members = {role: uuid4() for role in roles}
        subjects = {role: f"synthetic-p3003-{uuid4()}" for role in roles}
        with psycopg.connect(target) as conn:
            for oid in (org, foreign_org):
                conn.execute(
                    "INSERT INTO marathon.organizations(id,name,slug) VALUES (%s,'Synthetic',%s)",
                    (oid, f"p3003-{oid}"),
                )
            for eid, oid in ((event, org), (other_event, org), (foreign_event, foreign_org)):
                conn.execute(
                    "INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at) "
                    "VALUES (%s,%s,'Synthetic',%s,'published',now())",
                    (eid, oid, f"p3003-{eid}"),
                )
                conn.execute(
                    "INSERT INTO marathon.registrations(organization_id,event_id,bib_number,"
                    "email_normalized,display_name) VALUES (%s,%s,'0012',"
                    "'synthetic@runner.invalid','Synthetic')",
                    (oid, eid),
                )
            for role in roles:
                conn.execute(
                    "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) "
                    "VALUES (%s,%s,%s)",
                    (users[role], subjects[role], f"{role}@staff.invalid"),
                )
                conn.execute(
                    "INSERT INTO marathon.organization_memberships"
                    "(id,organization_id,user_id,role,status) VALUES (%s,%s,%s,%s,'active')",
                    (members[role], org, users[role], role),
                )
        for component in ("app", "identity", "worker", "public"):
            login = f"mp_p3003_{suffix}_{component}"
            urls[component] = harness.provision(
                target, login, f"marathon_{component}_role", secrets.token_urlsafe(32)
            )
            logins[component] = login
        with pytest.raises(RuntimeError, match="privacy migration"):
            WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=urls["worker"]))
        # Fail at the last version-stamp write after actual DDL, backfill and ACLs.
        with psycopg.connect(target) as conn:
            prior_match_guards = conn.execute(
                "SELECT oid,pg_get_functiondef(oid),proowner,prosecdef,proacl,proconfig "
                "FROM pg_proc WHERE oid IN ('marathon.validate_photo_match()'::regprocedure,"
                "'marathon.validate_bib_correction()'::regprocedure) ORDER BY oid"
            ).fetchall()
            prior_owner_role = conn.execute(
                "SELECT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_event_controls')"
            ).fetchone()
            conn.execute("""CREATE FUNCTION public.reject_p3003_stamp() RETURNS trigger
                LANGUAGE plpgsql AS $$ BEGIN
                  IF NEW.version_num='0010' THEN
                    IF (SELECT count(*) FROM marathon.event_bib_rules) <> 3
                      OR (SELECT count(*) FROM marathon.event_upload_windows) <> 3
                      OR has_column_privilege('marathon_worker_role',
                        'marathon.registrations','email_normalized','SELECT')
                    THEN RAISE EXCEPTION 'migration changes not reached'; END IF;
                    RAISE EXCEPTION 'synthetic late P3-003 failure';
                  END IF;
                  RETURN NEW;
                END $$;
                CREATE TRIGGER reject_p3003_stamp BEFORE UPDATE ON public.alembic_version
                  FOR EACH ROW EXECUTE FUNCTION public.reject_p3003_stamp()""")
        failed = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=ROOT,
            env=migration_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        assert failed.returncode != 0 and "synthetic late P3-003 failure" in failed.stdout
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                "0009",
            )
            assert conn.execute(
                "SELECT to_regclass('marathon.event_bib_rules'),"
                "to_regclass('marathon.event_upload_windows'),"
                "to_regprocedure('marathon.set_event_upload_window(uuid,uuid,boolean)')"
            ).fetchone() == (None, None, None)
            assert conn.execute(
                "SELECT has_table_privilege('marathon_worker_role',"
                "'marathon.registrations','SELECT')"
            ).fetchone() == (True,)
            assert conn.execute("SELECT count(*) FROM marathon.registrations").fetchone() == (3,)
            assert (
                conn.execute(
                    "SELECT oid,pg_get_functiondef(oid),proowner,prosecdef,proacl,proconfig "
                    "FROM pg_proc WHERE oid IN ('marathon.validate_photo_match()'::regprocedure,"
                    "'marathon.validate_bib_correction()'::regprocedure) ORDER BY oid"
                ).fetchall()
                == prior_match_guards
            )
            assert (
                conn.execute(
                    "SELECT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_event_controls')"
                ).fetchone()
                == prior_owner_role
            )
            conn.execute(
                "DROP TRIGGER reject_p3003_stamp ON public.alembic_version; "
                "DROP FUNCTION public.reject_p3003_stamp()"
            )
        migrate("head")
        migrate("head")  # Already applied: defaults and records must not be duplicated.
        with psycopg.connect(target) as conn:
            # CREATE OR REPLACE must change only the two narrow registration lookups;
            # OIDs, owners, invoker execution, ACLs and all face logic stay intact.
            current_match_guards = conn.execute(
                "SELECT oid,pg_get_functiondef(oid),proowner,prosecdef,proacl,proconfig "
                "FROM pg_proc WHERE oid IN ('marathon.validate_photo_match()'::regprocedure,"
                "'marathon.validate_bib_correction()'::regprocedure) ORDER BY oid"
            ).fetchall()
            for before, after in zip(prior_match_guards, current_match_guards, strict=True):
                expected = (
                    before[1]
                    .replace(
                        "WHERE id = NEW.registration_id AND organization_id = NEW.organization_id\n"
                        "       AND event_id = NEW.event_id;",
                        "WHERE id = NEW.registration_id AND event_id = NEW.event_id;",
                    )
                    .replace(
                        "ON r.organization_id = m.organization_id AND r.event_id = m.event_id\n"
                        "       AND r.id = m.registration_id",
                        "ON r.event_id = m.event_id AND r.id = m.registration_id",
                    )
                )
                if "validate_bib_correction" in after[1]:
                    assert "BEGIN RETURN NEW; END;" in after[1]
                    assert conn.execute(
                        "SELECT to_regclass('marathon.current_photo_registration_matches')"
                    ).fetchone()[0]
                else:
                    assert after[1] == expected
                assert after[0] == before[0] and after[2:] == before[2:]
        yield Sandbox(
            target,
            urls,
            logins,
            org,
            event,
            other_event,
            foreign_org,
            foreign_event,
            users,
            members,
            subjects,
        )
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            for login in logins.values():
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(login)))


def ticket(s: Sandbox, app: psycopg.Connection, role: str = "owner", org: UUID | None = None):
    app.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(org or s.org),))
    pid, xid, login = app.execute(
        "SELECT pg_backend_pid(),pg_current_xact_id(),session_user"
    ).fetchone()
    with s.connect("identity") as issuer:
        return issuer.execute(
            "SELECT marathon.issue_mutation_identity_ticket(%s,%s,%s,%s,%s)",
            (s.subjects[role], org or s.org, pid, xid, login),
        ).fetchone()[0]


def window(app: psycopg.Connection, s: Sandbox):
    return app.execute(
        "SELECT is_open,changed_by_membership_id,changed_at FROM marathon.event_upload_windows "
        "WHERE event_id=%s",
        (s.event,),
    ).fetchone()


@dataclass(repr=False)
class PhotoEvidence:
    photo: UUID
    detection: UUID
    registration: UUID
    corrected_registration: UUID


@pytest.fixture
def evidence(sandbox: Sandbox) -> Iterator[PhotoEvidence]:
    s = sandbox
    batch, photo, detection, corrected_registration = [uuid4() for _ in range(4)]
    with psycopg.connect(s.admin) as admin:
        registration = admin.execute(
            "SELECT id FROM marathon.registrations WHERE event_id=%s AND bib_number='0012'",
            (s.event,),
        ).fetchone()[0]
        admin.execute(
            "INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,"
            "email_normalized) VALUES (%s,%s,%s,'0099','synthetic-correction@runner.invalid')",
            (corrected_registration, s.org, s.event),
        )
        admin.execute(
            "INSERT INTO marathon.photo_upload_batches"
            "(id,organization_id,event_id,uploader_membership_id) VALUES (%s,%s,%s,%s)",
            (batch, s.org, s.event, s.members["owner"]),
        )
        # Runtime-generated opaque synthetic metadata; no files, real object keys,
        # original bytes, provider calls or fixed private identifiers enter fixtures.
        admin.execute(
            "INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,"
            "original_object_key,original_sha256,byte_size,mime_type,width_px,height_px) "
            "VALUES (%s,%s,%s,%s,%s,%s,1,'image/jpeg',1,1)",
            (photo, s.org, s.event, batch, uuid4().hex, secrets.token_bytes(32)),
        )
        admin.execute(
            "INSERT INTO marathon.detected_bibs(id,organization_id,event_id,photo_id,"
            "raw_ocr_text,bib_candidate) VALUES (%s,%s,%s,%s,'0012','0012')",
            (detection, s.org, s.event, photo),
        )
    try:
        yield PhotoEvidence(photo, detection, registration, corrected_registration)
    finally:
        with psycopg.connect(s.admin) as admin:
            assert (
                admin.execute("SELECT current_database()")
                .fetchone()[0]
                .startswith("marathon_photo_test_")
            )
            admin.execute(
                "DELETE FROM marathon.photo_match_reviews WHERE match_id IN "
                "(SELECT id FROM marathon.photo_registration_matches WHERE photo_id=%s)",
                (photo,),
            )
            admin.execute(
                "DELETE FROM marathon.photo_registration_matches WHERE photo_id=%s", (photo,)
            )
            admin.execute("DELETE FROM marathon.detected_bibs WHERE id=%s", (detection,))
            admin.execute("DELETE FROM marathon.photos WHERE id=%s", (photo,))
            admin.execute("DELETE FROM marathon.photo_upload_batches WHERE id=%s", (batch,))
            admin.execute(
                "DELETE FROM marathon.registrations WHERE id=%s", (corrected_registration,)
            )


def insert_match(
    conn: psycopg.Connection,
    s: Sandbox,
    e: PhotoEvidence,
    decision: str = "candidate",
    registration: UUID | None = None,
) -> UUID:
    return conn.execute(
        "INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,"
        "registration_id,source_kind,detected_bib_id,decision) VALUES (%s,%s,%s,%s,'bib',%s,%s) "
        "RETURNING id",
        (s.org, s.event, e.photo, registration or e.registration, e.detection, decision),
    ).fetchone()[0]


def correct_bib(conn: psycopg.Connection, s: Sandbox, e: PhotoEvidence, bib: str = "0099") -> None:
    conn.execute(
        "UPDATE marathon.detected_bibs SET corrected_bib_number=%s,corrected_by_membership_id=%s,"
        "corrected_at=clock_timestamp(),correction_reason='synthetic review' WHERE id=%s",
        (bib, s.members["owner"], e.detection),
    )


@pytest.mark.parametrize("guard", ["validate_photo_match", "validate_bib_correction"])
def test_legacy_trigger_regression_is_reachable_and_fixed(
    sandbox: Sandbox,
    evidence: PhotoEvidence,
    guard: str,
):
    s, e = sandbox, evidence
    baseline = (ROOT / "docs/database/marathon_photo_schema_v0_2.sql").read_text()
    old = re.search(rf"CREATE FUNCTION marathon\.{guard}\(\).*?\$fn\$;", baseline, re.DOTALL)
    assert old
    with psycopg.connect(s.admin) as admin:
        migrated = admin.execute(
            "SELECT pg_get_functiondef(%s::regprocedure)", (f"marathon.{guard}()",)
        ).fetchone()[0]
        admin.execute(old[0].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
    try:
        with s.connect("worker") as worker:
            worker.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                if guard == "validate_photo_match":
                    insert_match(worker, s, e, "approved")
                else:
                    correct_bib(worker, s, e)
    finally:
        with psycopg.connect(s.admin) as admin:
            admin.execute(migrated)
    with s.connect("worker") as worker:
        worker.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
        if guard == "validate_photo_match":
            insert_match(worker, s, e, "approved")
        else:
            correct_bib(worker, s, e)
        worker.rollback()


@pytest.mark.parametrize("component", ["worker", "app"])
def test_match_approval_correction_and_review_history(
    sandbox: Sandbox,
    evidence: PhotoEvidence,
    component: str,
):
    s, e = sandbox, evidence
    with s.connect(component) as conn:
        conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
        match = insert_match(conn, s, e)
        conn.execute(
            "UPDATE marathon.photo_registration_matches SET decision='approved' WHERE id=%s",
            (match,),
        )
        correct_bib(conn, s, e)
        assert conn.execute(
            "SELECT decision FROM marathon.photo_registration_matches WHERE id=%s", (match,)
        ).fetchone() == ("approved",)
        assert not conn.execute(
            "SELECT id FROM marathon.current_photo_registration_matches WHERE id=%s", (match,)
        ).fetchall()
        conn.execute(
            "UPDATE marathon.photo_registration_matches SET decision='rejected' WHERE id=%s",
            (match,),
        )
        correct_bib(conn, s, e)
        with pytest.raises(psycopg.errors.RaiseException, match="approved bib match contradicts"):
            with conn.transaction():
                conn.execute(
                    "UPDATE marathon.photo_registration_matches SET decision='approved' "
                    "WHERE id=%s",
                    (match,),
                )
        with (
            pytest.raises(psycopg.errors.RaiseException, match="identity is immutable"),
            conn.transaction(),
        ):
            conn.execute(
                "UPDATE marathon.photo_registration_matches SET registration_id=%s WHERE id=%s",
                (e.corrected_registration, match),
            )
        corrected = insert_match(conn, s, e, registration=e.corrected_registration)
        conn.execute(
            "UPDATE marathon.photo_registration_matches SET decision='approved' WHERE id=%s",
            (corrected,),
        )
        corrected_reviews = conn.execute(
            "SELECT from_decision,to_decision FROM marathon.photo_match_reviews WHERE match_id=%s",
            (corrected,),
        ).fetchall()
        assert sorted(corrected_reviews, key=str) == sorted(
            [(None, "candidate"), ("candidate", "approved")], key=str
        )

        reviews = conn.execute(
            "SELECT from_decision,to_decision FROM marathon.photo_match_reviews WHERE match_id=%s",
            (match,),
        ).fetchall()
        assert sorted(reviews, key=lambda row: str(row)) == sorted(
            [
                (None, "candidate"),
                ("candidate", "approved"),
                ("approved", "rejected"),
            ],
            key=lambda row: str(row),
        )
        assert conn.execute(
            "SELECT raw_ocr_text,bib_candidate,corrected_bib_number FROM "
            "marathon.detected_bibs WHERE id=%s",
            (e.detection,),
        ).fetchone() == ("0012", "0012", "0099")
        with pytest.raises(psycopg.errors.RaiseException, match="raw OCR evidence is immutable"):
            with conn.transaction():
                conn.execute(
                    "UPDATE marathon.detected_bibs SET raw_ocr_text='0099' WHERE id=%s",
                    (e.detection,),
                )
        conn.rollback()


@pytest.mark.parametrize("scope", ["same_tenant_other_event", "other_tenant", "missing_context"])
def test_worker_match_trigger_preserves_tenant_and_event_isolation(
    sandbox: Sandbox,
    evidence: PhotoEvidence,
    scope: str,
):
    s, e = sandbox, evidence
    with psycopg.connect(s.admin) as admin:
        other_registration = admin.execute(
            "SELECT id FROM marathon.registrations WHERE event_id=%s",
            (s.other_event if scope == "same_tenant_other_event" else s.foreign_event,),
        ).fetchone()[0]
    with s.connect("worker") as conn:
        conn.execute(
            "SELECT set_config('marathon.organization_id',%s,true)",
            ("" if scope == "missing_context" else str(s.org),),
        )
        expected = (
            psycopg.errors.InsufficientPrivilege
            if scope == "missing_context"
            else psycopg.errors.ForeignKeyViolation
        )
        with pytest.raises(expected):
            with conn.transaction():
                insert_match(conn, s, e, registration=other_registration)
        if scope == "other_tenant":
            assert (
                conn.execute(
                    "SELECT id FROM marathon.registrations WHERE id=%s", (other_registration,)
                ).fetchone()
                is None
            )
            with pytest.raises(
                psycopg.errors.RaiseException, match="approved bib match contradicts"
            ):
                with conn.transaction():
                    insert_match(conn, s, e, "approved", other_registration)
        conn.rollback()


def test_upgrade_backfills_existing_events(sandbox: Sandbox):
    s = sandbox
    with s.connect("app") as app:
        app.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
        assert app.execute("SELECT count(*) FROM marathon.event_bib_rules").fetchone()[0] == 2
        assert window(app, s) == (False, None, None)
        assert app.execute(
            "SELECT allowed_characters,min_length,max_length,prefix FROM marathon.event_bib_rules "
            "WHERE event_id=%s",
            (s.event,),
        ).fetchone() == ("0123456789", 1, 6, None)


def test_privileged_event_defaults_restore_context_and_unprivileged_insert_denies(sandbox: Sandbox):
    s = sandbox
    with psycopg.connect(s.admin) as admin:
        admin.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
        event = uuid4()
        admin.execute(
            "INSERT INTO marathon.events(id,organization_id,name,slug) "
            "VALUES (%s,%s,'Synthetic',%s)",
            (event, s.foreign_org, f"p3003-{event}"),
        )
        assert admin.execute("SELECT current_setting('marathon.organization_id')").fetchone() == (
            str(s.org),
        )
        assert admin.execute(
            "SELECT is_open FROM marathon.event_upload_windows WHERE event_id=%s", (event,)
        ).fetchone() == (False,)
        # Configuration belongs to the event. Privileged disposable-fixture cleanup
        # removes it without introducing any service DELETE grant.
        admin.execute("DELETE FROM marathon.events WHERE id=%s", (event,))
        assert admin.execute(
            "SELECT count(*) FROM marathon.event_bib_rules WHERE event_id=%s", (event,)
        ).fetchone() == (0,)
        assert admin.execute(
            "SELECT count(*) FROM marathon.event_upload_windows WHERE event_id=%s", (event,)
        ).fetchone() == (0,)
        admin.rollback()
    with s.connect("app") as app:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "INSERT INTO marathon.events(organization_id,name,slug) VALUES (%s,'Synthetic',%s)",
                (s.org, f"p3003-{uuid4()}"),
            )


def test_worker_login_projection_and_pool_context(sandbox: Sandbox):
    s = sandbox
    db = WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=s.urls["worker"]))
    try:
        for org, expected in ((s.org, 2), (s.foreign_org, 1), (s.org, 2)):
            with db.tenant(org) as session:
                rows = session.execute(
                    text("SELECT id,event_id,bib_number,status FROM marathon.registrations")
                ).all()
                assert len(rows) == expected
                assert all(row.bib_number == "0012" for row in rows)
        with db.worker.connect() as conn:
            assert conn.scalar(text("SELECT count(id) FROM marathon.registrations")) == 0
            assert not conn.scalar(
                text("SELECT nullif(current_setting('marathon.organization_id',true),'')")
            )
        with pytest.raises(RuntimeError, match="rollback probe"):
            with db.tenant(s.org):
                raise RuntimeError("rollback probe")
        with db.worker.connect() as conn:
            assert conn.scalar(text("SELECT count(id) FROM marathon.registrations")) == 0
    finally:
        db.close()


@pytest.mark.parametrize("column", ["email_normalized", "display_name", "organization_id", "*"])
def test_worker_real_login_cannot_read_private_columns(sandbox: Sandbox, column: str):
    with sandbox.connect("worker") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                sql.SQL("SELECT {} FROM marathon.registrations").format(
                    sql.SQL("*") if column == "*" else sql.Identifier(column)
                )
            )


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_window_changes_are_audited_and_event_status_stays_published(sandbox: Sandbox, role: str):
    s = sandbox
    with s.connect("app") as app:
        for opened in (True, True, False):
            app.execute(
                "SELECT marathon.set_event_upload_window(%s,%s,%s)",
                (ticket(s, app, role), s.event, opened),
            )
        opened, member, changed = window(app, s)
        assert not opened and member == s.members[role] and changed is not None
        rows = app.execute(
            "SELECT actor_user_id,safe_metadata,occurred_at FROM marathon.audit_events "
            "WHERE event_id=%s AND action='event.upload_window_changed' ORDER BY occurred_at",
            (s.event,),
        ).fetchall()
        assert [(r[0], r[1]) for r in rows] == [
            (s.users[role], {"is_open": True}),
            (s.users[role], {"is_open": False}),
        ]
        assert rows[-1][2] == changed
        assert (
            app.execute("SELECT status FROM marathon.events WHERE id=%s", (s.event,)).fetchone()[0]
            == "published"
        )
        assert app.execute(
            "SELECT is_open FROM marathon.event_upload_windows WHERE event_id=%s", (s.other_event,)
        ).fetchone() == (False,)
        app.rollback()


@pytest.mark.parametrize("role", ["photographer", "billing", "viewer"])
def test_non_admin_cannot_change_window_or_rules(sandbox: Sandbox, role: str):
    s = sandbox
    for statement, args in (
        ("SELECT marathon.set_event_upload_window(%s,%s,true)", (s.event,)),
        ("SELECT marathon.set_event_bib_rules(%s,%s,'012',1,3,NULL)", (s.event,)),
    ):
        with s.connect("app") as app:
            value = ticket(s, app, role)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                app.execute(statement, (value, *args))


@pytest.mark.parametrize(
    "operation",
    [
        "UPDATE marathon.event_upload_windows SET is_open=true",
        "UPDATE marathon.event_bib_rules SET max_length=99",
        "DELETE FROM marathon.event_upload_windows",
        "INSERT INTO marathon.event_upload_windows(organization_id,event_id) VALUES (%s,%s)",
    ],
)
def test_direct_api_writes_denied(sandbox: Sandbox, operation: str):
    with sandbox.connect("app") as app:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(operation, (sandbox.org, sandbox.event) if "%s" in operation else None)


@pytest.mark.parametrize("change", ["user", "organization", "membership", "role"])
def test_live_authority_rechecked_after_ticket_issuance(sandbox: Sandbox, change: str):
    s = sandbox
    with s.connect("app") as app:
        value = ticket(s, app)
        with psycopg.connect(s.admin) as admin:
            if change == "user":
                admin.execute(
                    "UPDATE marathon.app_users SET status='disabled' WHERE id=%s",
                    (s.users["owner"],),
                )
            elif change == "organization":
                admin.execute(
                    "UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (s.org,)
                )
            else:
                admin.execute(
                    "UPDATE marathon.organization_memberships SET "
                    + ("role='viewer'" if change == "role" else "status='revoked'")
                    + " WHERE id=%s",
                    (s.members["owner"],),
                )
        try:
            with pytest.raises(
                (
                    psycopg.errors.InsufficientPrivilege,
                    psycopg.errors.InvalidAuthorizationSpecification,
                )
            ):
                app.execute("SELECT marathon.set_event_upload_window(%s,%s,true)", (value, s.event))
            app.rollback()
        finally:
            with psycopg.connect(s.admin) as admin:
                admin.execute(
                    "UPDATE marathon.app_users SET status='active' WHERE id=%s", (s.users["owner"],)
                )
                admin.execute(
                    "UPDATE marathon.organizations SET status='active' WHERE id=%s", (s.org,)
                )
                admin.execute(
                    "UPDATE marathon.organization_memberships SET role='owner',"
                    "status='active' WHERE id=%s",
                    (s.members["owner"],),
                )


@pytest.mark.parametrize("scope", ["foreign_event", "foreign_org", "missing", "forged", "replay"])
def test_ticket_and_tenant_boundaries(sandbox: Sandbox, scope: str):
    s = sandbox
    with s.connect("app") as app:
        value = ticket(s, app)
        event = s.event
        if scope == "foreign_event":
            event = s.foreign_event
        elif scope in {"foreign_org", "missing"}:
            app.execute(
                "SELECT set_config('marathon.organization_id',%s,true)",
                (str(s.foreign_org) if scope == "foreign_org" else "",),
            )
        elif scope == "forged":
            value = uuid4()
        else:
            app.execute("SELECT marathon.set_event_upload_window(%s,%s,true)", (value, event))
        with pytest.raises(
            (psycopg.errors.InsufficientPrivilege, psycopg.errors.InvalidAuthorizationSpecification)
        ):
            app.execute("SELECT marathon.set_event_upload_window(%s,%s,true)", (value, event))


def test_bib_rules_are_per_event_and_preserve_registration_bibs(sandbox: Sandbox):
    s = sandbox
    with s.connect("app") as app:
        app.execute(
            "SELECT marathon.set_event_bib_rules(%s,%s,'A-0123456789',4,8,'A-')",
            (ticket(s, app), s.event),
        )
        assert app.execute(
            "SELECT prefix,min_length,max_length FROM marathon.event_bib_rules WHERE event_id=%s",
            (s.event,),
        ).fetchone() == ("A-", 4, 8)
        assert app.execute(
            "SELECT prefix FROM marathon.event_bib_rules WHERE event_id=%s", (s.other_event,)
        ).fetchone() == (None,)
        assert app.execute(
            "SELECT bib_number FROM marathon.registrations WHERE event_id=%s", (s.event,)
        ).fetchone() == ("0012",)
        app.rollback()


@pytest.mark.parametrize(
    "characters,minimum,maximum,prefix",
    [
        ("", 1, 6, None),
        ("01 2", 1, 6, None),
        ("012", 0, 6, None),
        ("012", 4, 3, None),
        ("012", 1, 6, "X"),
        ("012", 1, 6, ""),
        ("012", 1, 2, "012"),
    ],
)
def test_invalid_bib_rules_leave_defaults_unchanged(
    sandbox: Sandbox,
    characters: str,
    minimum: int,
    maximum: int,
    prefix: str | None,
):
    s = sandbox
    with s.connect("app") as app:
        value = ticket(s, app)
        with pytest.raises(psycopg.errors.CheckViolation):
            app.execute(
                "SELECT marathon.set_event_bib_rules(%s,%s,%s,%s,%s,%s)",
                (value, s.event, characters, minimum, maximum, prefix),
            )
        app.rollback()
        app.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
        assert app.execute(
            "SELECT max_length FROM marathon.event_bib_rules WHERE event_id=%s", (s.event,)
        ).fetchone() == (6,)


def test_bib_alphabet_is_literal_and_audit_is_safe(sandbox: Sandbox):
    s = sandbox
    with s.connect("app") as app:
        app.execute(
            "SELECT marathon.set_event_bib_rules(%s,%s,'[0-9]',1,6,'[')", (ticket(s, app), s.event)
        )
        assert app.execute(
            "SELECT allowed_characters,prefix FROM marathon.event_bib_rules WHERE event_id=%s",
            (s.event,),
        ).fetchone() == ("[0-9]", "[")
        assert app.execute(
            "SELECT safe_metadata FROM marathon.audit_events WHERE event_id=%s "
            "AND action='event.bib_rules_changed'",
            (s.event,),
        ).fetchone() == ({},)
        app.rollback()


def test_audit_failure_rolls_back_window_and_ticket(sandbox: Sandbox):
    s = sandbox
    with psycopg.connect(s.admin) as admin:
        admin.execute(
            "CREATE FUNCTION public.p3003_fail_audit() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN RAISE EXCEPTION 'synthetic audit failure'; END $$"
        )
        admin.execute(
            "CREATE TRIGGER p3003_fail_audit BEFORE INSERT ON marathon.audit_events "
            "FOR EACH ROW EXECUTE FUNCTION public.p3003_fail_audit()"
        )
    try:
        with s.connect("app") as app:
            value = ticket(s, app)
            with pytest.raises(psycopg.errors.RaiseException):
                app.execute("SELECT marathon.set_event_upload_window(%s,%s,true)", (value, s.event))
            app.rollback()
            app.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(s.org),))
            assert window(app, s) == (False, None, None)
            assert app.execute(
                "SELECT count(*) FROM marathon.audit_events WHERE event_id=%s", (s.event,)
            ).fetchone() == (0,)
    finally:
        with psycopg.connect(s.admin) as admin:
            admin.execute("DROP TRIGGER p3003_fail_audit ON marathon.audit_events")
            admin.execute("DROP FUNCTION public.p3003_fail_audit()")


@pytest.mark.parametrize(
    "withdrawal",
    [
        "UPDATE marathon.app_users SET status='disabled' WHERE id=%s",
        "UPDATE marathon.organizations SET status='suspended' WHERE id=%s",
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
    ],
)
def test_authority_locks_last_through_transaction(sandbox: Sandbox, withdrawal: str):
    s = sandbox
    key = (
        s.users["owner"]
        if "app_users" in withdrawal
        else s.members["owner"]
        if "memberships" in withdrawal
        else s.org
    )
    with s.connect("app") as app:
        app.execute(
            "SELECT marathon.set_event_upload_window(%s,%s,true)", (ticket(s, app), s.event)
        )

        def revoke():
            with psycopg.connect(s.admin) as admin:
                admin.execute("SET LOCAL lock_timeout='150ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    admin.execute(withdrawal, (key,))
                admin.rollback()

        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(revoke).result(timeout=5)
        app.rollback()


@pytest.mark.parametrize(
    "attribute", ["SUPERUSER", "BYPASSRLS", "CREATEROLE", "CREATEDB", "REPLICATION"]
)
def test_worker_startup_rejects_unsafe_login_attributes(sandbox: Sandbox, attribute: str):
    s = sandbox
    login = sql.Identifier(s.logins["worker"])
    try:
        with psycopg.connect(s.admin) as admin:
            admin.execute(sql.SQL("ALTER ROLE {} " + attribute).format(login))
        with pytest.raises(RuntimeError, match="Unsafe database principal attributes"):
            WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=s.urls["worker"]))
    finally:
        with psycopg.connect(s.admin) as admin:
            admin.execute(sql.SQL("ALTER ROLE {} NO" + attribute).format(login))


@pytest.mark.parametrize(
    "grant",
    [
        "GRANT marathon_public_role TO {} WITH INHERIT FALSE, SET FALSE",
        "GRANT SELECT(email_normalized) ON marathon.registrations TO {}",
        "GRANT UPDATE(status) ON marathon.registrations TO {}",
        "GRANT SELECT ON marathon.registration_import_rows TO {}",
        "GRANT UPDATE(is_open) ON marathon.event_upload_windows TO {}",
        "ALTER TABLE marathon.event_bib_rules OWNER TO {}",
    ],
)
def test_worker_startup_rejects_extra_authority(sandbox: Sandbox, grant: str):
    s = sandbox
    with psycopg.connect(s.admin) as admin:
        owner = admin.execute("SELECT current_user").fetchone()[0]
    try:
        with psycopg.connect(s.admin) as admin:
            admin.execute(sql.SQL(grant).format(sql.Identifier(s.logins["worker"])))
        with pytest.raises(RuntimeError):
            WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=s.urls["worker"]))
    finally:
        with psycopg.connect(s.admin) as admin:
            admin.execute(
                sql.SQL("REVOKE marathon_public_role FROM {}").format(
                    sql.Identifier(s.logins["worker"])
                )
            )
            admin.execute(
                sql.SQL(
                    "REVOKE SELECT(email_normalized),UPDATE(status) ON "
                    "marathon.registrations FROM {}"
                ).format(sql.Identifier(s.logins["worker"]))
            )
            admin.execute(
                sql.SQL("REVOKE SELECT ON marathon.registration_import_rows FROM {}").format(
                    sql.Identifier(s.logins["worker"])
                )
            )
            admin.execute(
                sql.SQL("REVOKE UPDATE(is_open) ON marathon.event_upload_windows FROM {}").format(
                    sql.Identifier(s.logins["worker"])
                )
            )
            admin.execute(
                sql.SQL("ALTER TABLE marathon.event_bib_rules OWNER TO {}").format(
                    sql.Identifier(owner)
                )
            )


def test_api_login_is_not_a_worker(sandbox: Sandbox):
    with pytest.raises(RuntimeError, match="exactly its scoped group"):
        WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=sandbox.urls["app"]))


@pytest.mark.parametrize("dsn", ["sqlite:///local", "postgresql://postgres@localhost/db", ""])
def test_worker_settings_fail_closed_and_redact(dsn: str):
    with pytest.raises(ValidationError) as caught:
        WorkerSettings(_env_file=None, worker_dsn=dsn)
    assert dsn == "" or dsn not in str(caught.value)


def test_missing_privacy_migration_fails_startup(sandbox: Sandbox):
    # A rolled-back temporary grant models the pre-0010 broad registration ACL.
    s = sandbox
    try:
        with psycopg.connect(s.admin) as admin:
            admin.execute(
                sql.SQL("GRANT SELECT ON marathon.registrations TO {}").format(
                    sql.Identifier(s.logins["worker"])
                )
            )
        with pytest.raises(RuntimeError, match="privacy migration"):
            WorkerDatabase(WorkerSettings(_env_file=None, worker_dsn=s.urls["worker"]))
    finally:
        with psycopg.connect(s.admin) as admin:
            admin.execute(
                sql.SQL("REVOKE SELECT ON marathon.registrations FROM {}").format(
                    sql.Identifier(s.logins["worker"])
                )
            )
