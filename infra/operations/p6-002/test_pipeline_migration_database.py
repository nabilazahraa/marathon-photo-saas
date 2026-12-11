"""PG17 tests of the P6-002 pipeline migration runner, never a development database.

Each case builds a fresh loopback cluster, brings it to the live state exactly as the
reviewed operators did (Phase 4 to 0026, the combined release to 0024), then adds one
synthetic migration 0090 with its spec to a copy of the release tree and runs
scripts/stage3/pipeline_migration.py on the reviewed Phase 3 core.

    MARATHON_PHASE4_PG_BIN=/opt/homebrew/opt/postgresql@17/bin LC_ALL=en_US.UTF-8 \\
      python -m unittest test_pipeline_migration_database
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "p6-001"))

import rehearse_phase4 as fixture  # noqa: E402
import release_migration  # noqa: E402
import test_release_migration_database as release_test  # noqa: E402

ROLE = "marathon_example_definer"
DEFINER = "marathon_platform_admin_resolver"
TABLE = "example_rows"
FUNCTION = "marathon.example_row_count()"
SQL = f"""-- 0090 synthetic P6-002 test migration: one definer, one table, one function.
DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{ROLE}') THEN
    CREATE ROLE {ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END; $role$;
CREATE TABLE marathon.{TABLE} (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL
);
ALTER TABLE marathon.{TABLE} ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.{TABLE} FORCE ROW LEVEL SECURITY;
GRANT USAGE ON SCHEMA marathon TO {ROLE};
GRANT SELECT ON marathon.{TABLE} TO {ROLE};
CREATE FUNCTION marathon.example_row_count() RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp
AS 'SELECT count(*) FROM marathon.{TABLE}';
DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO {ROLE};
  ALTER FUNCTION marathon.example_row_count() OWNER TO {ROLE};
  REVOKE CREATE ON SCHEMA marathon FROM {ROLE};
END; $ownership$;
REVOKE ALL ON FUNCTION marathon.example_row_count() FROM PUBLIC;
"""
MODULE = '''"""0090 synthetic P6-002 test migration."""

from pathlib import Path

from alembic import op

revision = "0090"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    statement = (Path(__file__).resolve().parents[1] / "0090_example.sql").read_text("utf-8")
    op.get_bind().exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    raise RuntimeError("Forward-only")
'''


def spec(**changes: Any) -> dict[str, Any]:
    value = {
        "revision": "0090",
        "newRoles": [ROLE],
        "definers": [],
        "newTables": [TABLE],
        "definerFunctions": {FUNCTION: ROLE},
    }
    value.update(changes)
    return value


def load_pipeline() -> Any:
    import importlib.util

    path = fixture.ROOT / "scripts/stage3/pipeline_migration.py"
    loaded = importlib.util.spec_from_file_location("pipeline_migration_under_test", path)
    assert loaded is not None and loaded.loader is not None
    module = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(module)
    return module


def head(connection: Any) -> list[tuple[str]]:
    return release_test.head(connection)


@unittest.skipUnless(
    os.environ.get("MARATHON_PHASE4_PG_BIN"), "explicit disposable PG17 binary path required"
)
class PipelineMigrationTests(unittest.TestCase):
    def run_case(self, mode: str) -> None:
        outcome: dict[str, Any] = {}

        def exercise(connection, supervisor, phase4_root, dsn, database):
            release_test.reach_phase4_state(connection, supervisor, phase4_root, dsn)
            with tempfile.TemporaryDirectory(dir=fixture.ROOT / "infra/.tools") as scratch:
                root = Path(scratch) / "release"
                fixture.extract_source(release_test.RELEASE, root)
                for name in [n for n in sys.modules if n.split(".")[0] == "marathon_api"]:
                    del sys.modules[name]
                sys.path.insert(0, str(root / "apps/api/src"))
                # The live state: the reviewed release operator to 0024.
                supervisor.execute(
                    "GRANT marathon_platform_admin_resolver TO marathon_bootstrap"
                    " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                )
                evidence = release_migration.migrate(
                    release_test.pinned_core(),
                    connection,
                    root,
                    dsn,
                    release_migration.inventory(root),
                    local_test=True,
                )
                assert all(evidence.values()) and head(connection) == [("0024",)]
                pipeline = load_pipeline()
                # No pending revision: a successful no-op that changes nothing.
                self.assertEqual(
                    pipeline.migrate(
                        release_test.pinned_core(), connection, root, dsn, local_test=True
                    ),
                    {"fromRevision": "0024", "toRevision": "0024", "applied": []},
                )
                # The new image: one added migration, its spec, and the app's expected head.
                (root / "db/migrations/versions/0090_example.py").write_text(MODULE)
                sql = SQL
                if mode == "no_force_rls":
                    sql = sql.replace(
                        f"ALTER TABLE marathon.{TABLE} FORCE ROW LEVEL SECURITY;\n", ""
                    )
                if mode == "existing_definer":
                    # The function goes to an existing definer (as 0024 does), not a new role.
                    sql = sql.replace(
                        f"""DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO {ROLE};
  ALTER FUNCTION marathon.example_row_count() OWNER TO {ROLE};
  REVOKE CREATE ON SCHEMA marathon FROM {ROLE};
END; $ownership$;""",
                        f"""GRANT SELECT ON marathon.{TABLE} TO {DEFINER};
DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO {DEFINER};
  ALTER FUNCTION marathon.example_row_count() OWNER TO {DEFINER};
  REVOKE CREATE ON SCHEMA marathon FROM {DEFINER};
END; $ownership$;""",
                    )
                    assert DEFINER in sql
                if mode == "ddl_failure":
                    sql += "SELECT * FROM marathon.no_such_table;\n"
                (root / "db/migrations/0090_example.sql").write_text(sql)
                specs = root / "db/migrations/specs"
                specs.mkdir()
                if mode != "missing_spec":
                    value = {
                        "spec_mismatch": spec(newRoles=[], definerFunctions={}),
                        "hidden_table": spec(newTables=[]),
                        "hidden_function": spec(definerFunctions={}),
                        "existing_definer": spec(
                            definers=[DEFINER], definerFunctions={FUNCTION: DEFINER}
                        ),
                    }.get(mode, spec())
                    (specs / "0090.json").write_text(json.dumps(value))
                import marathon_api.initialize_hosted as hosted

                hosted.EXPECTED_HEAD = "0090"

                def hook(phase: str) -> None:
                    if mode == "public_execute" and phase == "before_cleanup":
                        with fixture.psycopg.connect(
                            host=connection.info.host,
                            port=connection.info.port,
                            user="phase4_qa_supervisor",
                            dbname=database,
                            autocommit=True,
                        ) as owner:
                            owner.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO PUBLIC")

                try:
                    result = pipeline.migrate(
                        release_test.pinned_core(),
                        connection,
                        root,
                        dsn,
                        local_test=True,
                        failure_hook=hook,
                    )
                except Exception as error:
                    text = str(error)
                    outcome.update(
                        label=text if re.fullmatch("[a-z0-9_]+", text) else "details_omitted",
                        evidence=getattr(error, "evidence", {}),
                    )
                else:
                    outcome["result"] = result
                    # Run again: the database is at the image head, nothing to do.
                    outcome["again"] = pipeline.migrate(
                        release_test.pinned_core(), connection, root, dsn, local_test=True
                    )
                outcome["head"] = head(connection)
                outcome["role"] = connection.execute(
                    "SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreaterole FROM pg_roles"
                    " WHERE rolname=%s",
                    (ROLE,),
                ).fetchone()
                outcome["initializer"] = connection.execute(
                    "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
                ).fetchone()
                outcome["table"] = connection.execute(
                    "SELECT c.relrowsecurity,c.relforcerowsecurity,pg_get_userbyid(c.relowner)"
                    " FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace"
                    " WHERE n.nspname='marathon' AND c.relname=%s",
                    (TABLE,),
                ).fetchone()
                return {"case": mode, "passed": True}

        saved_path = list(sys.path)
        try:
            fixture.rehearse(Path(os.environ["MARATHON_PHASE4_PG_BIN"]), operator_qa=exercise)
        finally:
            sys.path[:] = saved_path
            for name in [n for n in sys.modules if n.split(".")[0] == "marathon_api"]:
                del sys.modules[name]
        print(
            json.dumps(
                {"case": mode, **{k: v for k, v in outcome.items() if k != "result"}}, default=str
            )
        )
        self.outcome = outcome

    def assert_unchanged(self) -> None:
        self.assertEqual(self.outcome["head"], [("0024",)])
        self.assertIsNone(self.outcome["role"])
        self.assertIsNone(self.outcome["table"])
        self.assertIsNone(self.outcome["initializer"])

    def test_success_then_no_op(self) -> None:
        self.run_case("success")
        result = self.outcome["result"]
        self.assertEqual(result["applied"], ["0090"])
        self.assertEqual((result["fromRevision"], result["toRevision"]), ("0024", "0090"))
        for key in (
            "setup_committed",
            "migration_committed",
            "cleanup_completed",
            "catalog_verified",
            "temporary_login_disabled",
            "authority_restored",
        ):
            self.assertIs(result[key], True, key)
        self.assertEqual(
            self.outcome["again"], {"fromRevision": "0090", "toRevision": "0090", "applied": []}
        )
        self.assertEqual(self.outcome["head"], [("0090",)])
        self.assertEqual(self.outcome["role"], (False, False, False, False))
        self.assertEqual(self.outcome["table"], (True, True, "marathon_schema_owner"))
        self.assertIsNone(self.outcome["initializer"])

    def test_missing_spec_stops_before_any_change(self) -> None:
        self.run_case("missing_spec")
        self.assertEqual(self.outcome["label"], "migration_spec_missing")
        self.assert_unchanged()

    def test_a_failing_migration_rolls_back_whole(self) -> None:
        self.run_case("ddl_failure")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertTrue(self.outcome["evidence"]["setup_committed"])
        self.assertFalse(self.outcome["evidence"]["migration_committed"])
        self.assertTrue(self.outcome["evidence"]["cleanup_completed"])
        self.assert_unchanged()

    def test_public_execute_on_a_new_definer_function_fails_the_catalog_check(self) -> None:
        self.run_case("public_execute")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertTrue(self.outcome["evidence"]["migration_committed"])
        self.assertTrue(self.outcome["evidence"]["cleanup_completed"])
        self.assertFalse(self.outcome["evidence"]["catalog_verified"])
        self.assertEqual(self.outcome["head"], [("0090",)])

    def test_a_spec_that_hides_a_new_role_fails_the_catalog_check(self) -> None:
        self.run_case("spec_mismatch")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertTrue(self.outcome["evidence"]["migration_committed"])
        self.assertFalse(self.outcome["evidence"]["catalog_verified"])

    def test_a_spec_that_hides_a_new_table_fails_the_catalog_check(self) -> None:
        self.run_case("hidden_table")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertTrue(self.outcome["evidence"]["migration_committed"])
        self.assertFalse(self.outcome["evidence"]["catalog_verified"])

    def test_a_spec_that_hides_a_definer_function_fails_the_catalog_check(self) -> None:
        self.run_case("hidden_function")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertFalse(self.outcome["evidence"]["catalog_verified"])

    def test_a_listed_table_without_forced_rls_fails_the_catalog_check(self) -> None:
        self.run_case("no_force_rls")
        self.assertEqual(self.outcome["label"], "migration_stopped_inspect_without_retry")
        self.assertFalse(self.outcome["evidence"]["catalog_verified"])

    def test_a_function_for_an_existing_definer(self) -> None:
        self.run_case("existing_definer")
        self.assertNotIn("label", self.outcome)
        self.assertEqual(self.outcome["result"]["applied"], ["0090"])
        self.assertTrue(self.outcome["result"]["catalog_verified"])
        self.assertEqual(self.outcome["head"], [("0090",)])


if __name__ == "__main__":
    unittest.main()
