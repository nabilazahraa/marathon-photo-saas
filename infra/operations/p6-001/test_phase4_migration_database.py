"""Focused PG17 tests of the new operator, never a development database."""

import hmac
import json
import os
import re
import subprocess
import types
import unittest
from pathlib import Path

import phase4_forwarding as forwarding
import phase4_migration as migration
import psycopg
import rehearse_phase4 as fixture


@unittest.skipUnless(
    os.environ.get("MARATHON_PHASE4_PG_BIN"), "explicit disposable PG17 binary path required"
)
class MigrationOperatorTests(unittest.TestCase):
    def run_case(self, mode):
        def exercise(connection, supervisor, root, dsn, database):
            source = subprocess.run(
                ["git", "show", fixture.SOURCE + ":scripts/stage3/migrate_0017.py"],
                cwd=fixture.ROOT,
                check=True,
                capture_output=True,
            ).stdout
            core = types.ModuleType("reviewed_phase3_core")
            exec(compile(source, "<pinned-phase3-core>", "exec"), core.__dict__)
            inventory = migration.inventory(root)
            supervisor.execute(
                "GRANT marathon_public_directory_resolver TO marathon_bootstrap W"
                "ITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
            )
            if mode != "no_authority":
                supervisor.execute(
                    "GRANT marathon_bib_matching TO marathon_bootstrap WITH ADMIN TRU"
                    "E, INHERIT FALSE, SET FALSE"
                )

            def hook(phase):
                if phase == "after_setup":
                    # RDS ADMIN is invisible to pg_auth_members. Local PG needs
                    # an explicit emulation row only while issuing the grant;
                    # remove it before the immutable 0018 guard, restore for the
                    # baseline catalogue comparison after cleanup.
                    supervisor.execute(
                        "GRANT marathon_public_directory_resolver TO marathon_initializer"
                        " WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                    )
                    supervisor.execute(
                        "REVOKE marathon_public_directory_resolver FROM marathon_bootstrap CASCADE"
                    )
                if phase == "before_authority_restore":
                    supervisor.execute(
                        "GRANT marathon_public_directory_resolver TO marathon_bootstrap W"
                        "ITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                    )
                if mode == "after_setup" and phase == "after_setup":
                    raise ValueError("injected_setup_failure")
                if mode == "ddl_rollback" and phase == "after_setup":
                    with psycopg.connect(
                        host=connection.info.host,
                        port=connection.info.port,
                        user="phase4_qa_supervisor",
                        dbname=database,
                        autocommit=True,
                    ) as owner:
                        owner.execute(
                            "REVOKE EXECUTE ON FUNCTION "
                            + migration.FUNCTION
                            + " FROM marathon_schema_owner CASCADE"
                        )
                if mode == "cleanup_failure" and phase == "during_cleanup":
                    raise ValueError("injected_cleanup_failure")

            if mode == "source_tamper":
                p = root / "db/migrations/0018_participant_auth.sql"
                p.write_bytes(p.read_bytes() + b"\n-- tamper\n")
            from alembic import command

            original_upgrade = command.upgrade
            diagnostic = {}

            def observed_upgrade(*args, **kwargs):
                try:
                    return original_upgrade(*args, **kwargs)
                except Exception as problem:
                    diagnostic["kind"] = type(problem).__name__
                    diagnostic["code"] = getattr(
                        getattr(problem, "orig", problem), "sqlstate", None
                    )
                    statement = getattr(problem, "statement", None)
                    diagnostic["migration"] = next(
                        (
                            p.stem.split("_")[0]
                            for p in (root / "db/migrations").glob("*.sql")
                            if p.read_text() == statement
                        ),
                        "none",
                    )
                    raise

            command.upgrade = observed_upgrade
            try:
                result = migration.migrate(
                    core, connection, root, dsn, inventory, local_test=True, failure_hook=hook
                )
            except Exception as error:
                label = str(error) if re.fullmatch("[a-z0-9_]+", str(error)) else "details_omitted"
                print(
                    json.dumps(
                        {
                            "focusedCase": mode,
                            "label": label,
                            "evidence": getattr(error, "evidence", {}),
                            "diagnostic": diagnostic,
                        }
                    )
                )
                self.assertNotEqual(mode, "success")
                evidence = getattr(error, "evidence", {})
                head = connection.execute(
                    "SELECT version_num FROM public.alembic_version"
                ).fetchall()
                self.assertEqual(head, [("0026",)] if mode == "cleanup_failure" else [("0017",)])
                if mode == "cleanup_failure":
                    self.assertTrue(evidence["migration_committed"])
                    self.assertTrue(evidence["temporary_login_disabled"])
                    self.assertFalse(evidence["cleanup_completed"])
                    self.assertTrue(evidence["authority_restored"])
                    self.assertEqual(
                        connection.execute(
                            "SELECT rolcanlogin FROM pg_roles WHERE rolname='marathon_initializer'"
                        ).fetchone(),
                        (False,),
                    )
                else:
                    self.assertIsNone(
                        connection.execute(
                            "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
                        ).fetchone()
                    )
                    self.assertIsNone(
                        connection.execute(
                            "SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.reln"
                            "amespace WHERE n.nspname='marathon' AND c.relname='participant_a"
                            "uth_rate_limits'"
                        ).fetchone()
                    )
                    if mode == "ddl_rollback":
                        self.assertEqual(diagnostic.get("code"), "42501")
                        self.assertEqual(diagnostic.get("migration"), "0026")
                self.assertEqual(
                    connection.execute(
                        "SELECT has_function_privilege(%s,("
                        + core.FUNCTION_OID
                        + "),'EXECUTE WITH GRANT OPTION')",
                        ("marathon_schema_owner",),
                    ).fetchone(),
                    (False,),
                )
            else:
                self.assertEqual(mode, "success")
                self.assertTrue(all(result.values()))
                self.assertEqual(
                    connection.execute("SELECT version_num FROM public.alembic_version").fetchall(),
                    [("0026",)],
                )
                self.assertIsNone(
                    connection.execute(
                        "SELECT 1 FROM pg_roles WHERE rolname='marathon_initializer'"
                    ).fetchone()
                )
                # Exercise only the new forwarding counter helper on real PG17.
                supervisor.execute(
                    "GRANT marathon_participant_rate_limiter TO marathon_bootstrap "
                    "WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
                )
                rate = b"synthetic-rate-key-for-qa-only"
                source_key = forwarding.source_key(rate, "8.8.8.8")

                def counter(conn, callback):
                    return forwarding.as_counter(conn, callback, local_test=True)

                def hit(key):
                    return counter(
                        connection,
                        lambda: connection.execute(
                            "SELECT marathon.participant_auth_rate_hit(%s,3600,100)", (key,)
                        ).fetchone(),
                    )

                def fake_http(url, data=None, headers=None):
                    if url == "https://checkip.amazonaws.com/":
                        return 200, b"8.8.8.8\n", {}
                    if url.startswith(forwarding.WEB):
                        # Synthetic application writes, never a mocked SQL result.
                        email = re.search(rb"p6-[a-f0-9]+-[01]@example.invalid", data)[0]
                        hit(source_key)
                        hit(hmac.digest(rate, b"request-email\0" + email, "sha256"))
                        return 200, b"", {"x-action-redirect": "/sign-in?step=code"}
                    return 202, b"", {}

                result = forwarding.probe(
                    connection, rate, http_call=fake_http, counter_context=counter
                )
                self.assertTrue(all(result.values()))
                rows = counter(
                    connection,
                    lambda: connection.execute(
                        "SELECT bucket_key,hits FROM marathon.participant_auth_rate_limits"
                    ).fetchall(),
                )
                self.assertEqual(rows, [(source_key, 2)])
            finally:
                command.upgrade = original_upgrade
            return {"focusedOperatorCase": mode, "passed": True}

        result = fixture.rehearse(Path(os.environ["MARATHON_PHASE4_PG_BIN"]), operator_qa=exercise)
        self.assertTrue(result["passed"])

    def test_success(self):
        self.run_case("success")

    def test_missing_authority_before_mutation(self):
        self.run_case("no_authority")

    def test_setup_failure_cleanup(self):
        self.run_case("after_setup")

    def test_real_sql_failure_rolls_back_and_cleans(self):
        self.run_case("ddl_rollback")

    def test_cleanup_failure_disables_login_and_restores_bridge(self):
        self.run_case("cleanup_failure")

    def test_source_tamper_before_mutation(self):
        self.run_case("source_tamper")
