"""Real PostgreSQL startup rejection of drift in P3-007 security invariants."""

import os

import psycopg
import pytest
from test_worker_runtime import worker_database as _worker_database  # noqa: F401


@pytest.mark.parametrize(
    "drift,repair",
    [
        (
            "GRANT SELECT(provider_multipart_upload_id) ON marathon.photo_upload_sessions "
            "TO marathon_worker_role",
            "REVOKE SELECT(provider_multipart_upload_id) ON marathon.photo_upload_sessions "
            "FROM marathon_worker_role",
        ),
        (
            "GRANT UPDATE(source_filename) ON marathon.photo_validation_jobs "
            "TO marathon_worker_role",
            "REVOKE UPDATE(source_filename) ON marathon.photo_validation_jobs "
            "FROM marathon_worker_role",
        ),
        (
            "GRANT INSERT(id) ON marathon.photo_validation_jobs TO marathon_worker_role",
            "REVOKE INSERT(id) ON marathon.photo_validation_jobs FROM marathon_worker_role",
        ),
        (
            "GRANT UPDATE(purpose) ON marathon.job_publications TO marathon_worker_role",
            "REVOKE UPDATE(purpose) ON marathon.job_publications FROM marathon_worker_role",
        ),
        (
            "ALTER TABLE marathon.job_publications NO FORCE ROW LEVEL SECURITY",
            "ALTER TABLE marathon.job_publications FORCE ROW LEVEL SECURITY",
        ),
        (
            "ALTER FUNCTION marathon.lock_validation_scope(uuid) SET search_path=public,marathon",
            "ALTER FUNCTION marathon.lock_validation_scope(uuid) "
            "SET search_path=pg_catalog,marathon,pg_temp",
        ),
        (
            "GRANT EXECUTE ON FUNCTION marathon.lock_validation_scope(uuid) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION marathon.lock_validation_scope(uuid) FROM PUBLIC",
        ),
        (
            "ALTER TABLE marathon.photos DISABLE TRIGGER original_reference_guard",
            "ALTER TABLE marathon.photos ENABLE TRIGGER original_reference_guard",
        ),
    ],
)
def test_validation_startup_refuses_security_drift(request, drift, repair):
    database = request.getfixturevalue("_worker_database")
    database.verify_validation()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True) as connection:
        try:
            connection.execute(drift)
            with pytest.raises(
                RuntimeError, match="Validation security migration is missing or unsafe"
            ):
                database.verify_validation()
        finally:
            connection.execute(repair)
    database.verify_validation()
