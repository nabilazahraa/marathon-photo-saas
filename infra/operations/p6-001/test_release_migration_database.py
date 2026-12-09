"""Focused PG17 tests of the combined-release operator, never a development database.

Each case builds a fresh loopback cluster at the Phase 3 baseline (0017), applies the
Phase 4 operator exactly as it ran live (to 0026), then runs the release operator.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

import phase4_migration
import rehearse_phase4 as fixture
import release_migration as migration

RELEASE = "28a392117776ff6a83c3d9caaa7ff0c12abb0658"


def pinned_core():
    source = subprocess.run(
        ["git", "show", fixture.SOURCE + ":scripts/stage3/migrate_0017.py"],
        cwd=fixture.ROOT,
        check=True,
        capture_output=True,
    ).stdout
    core = types.ModuleType("reviewed_phase3_core")
    exec(compile(source, "<pinned-phase3-core>", "exec"), core.__dict__)
    return core


def head(connection):
    return connection.execute("SELECT version_num FROM public.alembic_version").fetchall()


def reach_phase4_state(connection, supervisor, root, dsn):
    """The Phase 4 operator's own success path, with its local RDS ADMIN emulation."""
    supervisor.execute(
        "GRANT marathon_public_directory_resolver TO marathon_bootstrap"
        " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
    )
    supervisor.execute(
        "GRANT marathon_bib_matching TO marathon_bootstrap"
        " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
    )

    def hook(phase):
        if phase == "after_setup":
            supervisor.execute(
                "GRANT marathon_public_directory_resolver TO marathon_initializer"
                " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
            )
            supervisor.execute(
                "REVOKE marathon_public_directory_resolver FROM marathon_bootstrap CASCADE"
            )
        if phase == "before_authority_restore":
            supervisor.execute(
                "GRANT marathon_public_directory_resolver TO marathon_bootstrap"
                " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
            )

    result = phase4_migration.migrate(
        pinned_core(),
        connection,
        root,
        dsn,
        phase4_migration.inventory(root),
        local_test=True,
        failure_hook=hook,
    )
    assert all(result.values()) and head(connection) == [("0026",)]
    # The bib-matching emulation row is not part of the live state the release sees.
    supervisor.execute("REVOKE marathon_bib_matching FROM marathon_bootstrap CASCADE")


@unittest.skipUnless(
    os.environ.get("MARATHON_PHASE4_PG_BIN"), "explicit disposable PG17 binary path required"
)
class ReleaseMigrationOperatorTests(unittest.TestCase):
    def run_case(self, mode):
        def exercise(connection, supervisor, phase4_root, dsn, database):
            reach_phase4_state(connection, supervisor, phase4_root, dsn)
            with tempfile.TemporaryDirectory(dir=fixture.ROOT / "infra/.tools") as scratch:
                root = Path(scratch) / "release"
                fixture.extract_source(RELEASE, root)
                inventory = migration.inventory(root)
                # The live operator runs inside the release image: use its application
                # package (expected head 0024), not the Phase 4 source loaded above.
                for name in [n for n in sys.modules if n.split(".")[0] == "marathon_api"]:
                    del sys.modules[name]
                sys.path.insert(0, str(root / "apps/api/src"))
                if mode != "no_authority":
                    # Local emulation of the RDS master's ADMIN on the second definer.
                    supervisor.execute(
                        "GRANT marathon_platform_admin_resolver TO marathon_bootstrap"
                        " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                    )
                if mode == "ddl_rollback":
                    # A conflicting object makes 0029 fail after 0027/0023/0028 ran in the
                    # same transaction; the whole upgrade must roll back to 0026.
                    with fixture.psycopg.connect(
                        host=connection.info.host,
                        port=connection.info.port,
                        user="phase4_qa_supervisor",
                        dbname=database,
                        autocommit=True,
                    ) as owner:
                        owner.execute(
                            "CREATE FUNCTION marathon.public_event_prepaid(uuid[]) RETURNS"
                            " SETOF uuid LANGUAGE sql AS 'SELECT NULL::uuid WHERE false'"
                        )
                if mode == "preexisting_role":
                    supervisor.execute("CREATE ROLE marathon_face_settings NOLOGIN")
                if mode == "definer_membership":
                    supervisor.execute(
                        "GRANT marathon_platform_admin_resolver TO marathon_app_role"
                        " WITH INHERIT FALSE, SET FALSE"
                    )
                if mode == "source_tamper":
                    path = root / "db/migrations/0027_event_face_settings.sql"
                    path.write_bytes(path.read_bytes() + b"\n-- tamper\n")

                def hook(phase):
                    if mode == "after_setup" and phase == "after_setup":
                        raise ValueError("injected_setup_failure")
                    if mode == "public_execute" and phase == "before_cleanup":
                        # After the migration commits: a new definer function opened to
                        # PUBLIC must fail the final catalog check.
                        with fixture.psycopg.connect(
                            host=connection.info.host,
                            port=connection.info.port,
                            user="phase4_qa_supervisor",
                            dbname=database,
                            autocommit=True,
                        ) as owner:
                            owner.execute(
                                "GRANT EXECUTE ON FUNCTION marathon.public_event_prepaid(uuid[])"
                                " TO PUBLIC"
                            )
                    if mode == "cleanup_failure" and phase == "during_cleanup":
                        raise ValueError("injected_cleanup_failure")

                try:
                    result = migration.migrate(
                        pinned_core(),
                        connection,
                        root,
                        dsn,
                        inventory,
                        local_test=True,
                        failure_hook=hook,
                    )
                except Exception as error:
                    label = (
                        str(error) if re.fullmatch("[a-z0-9_]+", str(error)) else "details_omitted"
                    )
                    evidence = getattr(error, "evidence", {})
                    print(json.dumps({"case": mode, "label": label, "evidence": evidence}))
                    self.assertNotEqual(mode, "success")
                    expected = {
                        "no_authority": "definer_authority_required",
                        "preexisting_role": "preexisting_release_roles",
                        "definer_membership": "unexpected_definer_membership",
                        # Inside the core: reported with its general stop label.
                        "source_tamper": "migration_stopped_inspect_without_retry",
                        "after_setup": "migration_stopped_inspect_without_retry",
                        "ddl_rollback": "migration_stopped_inspect_without_retry",
                        "cleanup_failure": "migration_cleanup_pending_inspect_without_retry",
                        "public_execute": "migration_stopped_inspect_without_retry",
                    }[mode]
                    self.assertEqual(label, expected)
                    if mode == "public_execute":
                        self.assertEqual(head(connection), [("0024",)])
                        self.assertTrue(evidence["migration_committed"])
                        self.assertTrue(evidence["cleanup_completed"])
                        self.assertFalse(evidence["catalog_verified"])
                        return {"case": mode, "passed": True}
                    if mode == "cleanup_failure":
                        self.assertEqual(head(connection), [("0024",)])
                        self.assertTrue(evidence["migration_committed"])
                        self.assertTrue(evidence["temporary_login_disabled"])
                        self.assertFalse(evidence["cleanup_completed"])
                        self.assertEqual(
                            connection.execute(
                                "SELECT rolcanlogin FROM pg_roles"
                                " WHERE rolname='marathon_initializer'"
                            ).fetchone(),
                            (False,),
                        )
                        return {"case": mode, "passed": True}
                    self.assertEqual(head(connection), [("0026",)])
                    absent = ["marathon_initializer"]
                    if mode != "preexisting_role":
                        absent += list(migration.NEW_ROLES)
                    self.assertIsNone(
                        connection.execute(
                            "SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)", (absent,)
                        ).fetchone()
                    )
                    self.assertEqual(
                        connection.execute(
                            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.reln"
                            "amespace WHERE n.nspname='marathon' AND c.relname=ANY(%s)",
                            (list(migration.NEW_TABLES),),
                        ).fetchone(),
                        (0,),
                    )
                    if mode in {"after_setup", "ddl_rollback"}:
                        self.assertTrue(evidence["setup_committed"])
                        self.assertFalse(evidence["migration_committed"])
                        self.assertTrue(evidence["cleanup_completed"])
                        self.assertTrue(evidence["catalog_verified"])
                    elif mode == "source_tamper":
                        self.assertFalse(any(evidence.values()))
                    else:
                        self.assertEqual(evidence, {})
                    return {"case": mode, "passed": True}
                self.assertEqual(mode, "success")
                self.assertTrue(all(result.values()), result)
                self.assertEqual(head(connection), [("0024",)])
                self.assertIsNone(
                    connection.execute(
                        "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
                    ).fetchone()
                )
                return {"case": mode, "passed": True}

        saved_path = list(sys.path)
        try:
            result = fixture.rehearse(
                Path(os.environ["MARATHON_PHASE4_PG_BIN"]), operator_qa=exercise
            )
        finally:
            # Each case starts from the Phase 4 application package again.
            sys.path[:] = saved_path
            for name in [n for n in sys.modules if n.split(".")[0] == "marathon_api"]:
                del sys.modules[name]
        self.assertTrue(result["passed"])

    def test_success(self):
        self.run_case("success")

    def test_missing_definer_authority_before_mutation(self):
        self.run_case("no_authority")

    def test_setup_failure_cleanup(self):
        self.run_case("after_setup")

    def test_failure_in_a_later_migration_rolls_back_all(self):
        self.run_case("ddl_rollback")

    def test_cleanup_failure_disables_login(self):
        self.run_case("cleanup_failure")

    def test_preexisting_new_role_before_mutation(self):
        self.run_case("preexisting_role")

    def test_unexpected_definer_membership_before_mutation(self):
        self.run_case("definer_membership")

    def test_public_execute_on_new_definer_fails_catalog_check(self):
        self.run_case("public_execute")

    def test_source_tamper_before_mutation(self):
        self.run_case("source_tamper")


if __name__ == "__main__":
    unittest.main()
