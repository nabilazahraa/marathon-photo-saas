# Real PostgreSQL 16+ schema test suite

**Purpose:** create v0.2 on an **empty, disposable PostgreSQL 16+ database**, then run constraint, RLS, biometric, finance and processing checks. Uses PostgreSQL SQL/PLpgSQL and `psql`; **no SQLite, mocks or backend code**. All test fixture data is synthetic and rolled back after each test script.

## Requirements

- PostgreSQL **16+ server**; `psql` accessible on PATH or by `PSQL_BIN`.
- A separate **empty** test database whose name starts with `marathon_photo_test` (e.g. `marathon_photo_test_02`). It must not contain schema `marathon`.
- Connection as a local test administrator with permission to `CREATE SCHEMA`, `CREATE ROLE`, `SET ROLE marathon_app_role` and `SET ROLE marathon_public_role`. Easiest is the local PostgreSQL test superuser, **never production**.
- Python 3.10+ (stdlib only).

## Run on Windows with PostgreSQL 17 installed

From the folder containing `marathon_photo_schema_v0_2.sql` and the `tests` directory, in PowerShell:

```powershell
$env:MARATHON_TEST_DSN = 'postgresql://postgres@localhost:5432/marathon_photo_test_02'
$env:PSQL_BIN = 'E:\PostgreSQL\17\bin\psql.exe'  # adjust installation folder
python .\tests\run_tests.py
```

If the schema was created successfully but a later test failed, correct the
test script and **reuse the existing test database** without recreating it:

```powershell
python .\tests\run_tests.py --tests-only
```

The tests-only mode verifies that the database still has all 38 tables.

Enter the test user's password through normal `psql` configuration (`.pgpass` / pgpass.conf or interactive prompt). Do not copy credentials into reports. Do **not** point the runner at your existing `marathon_photo_dev` database; it explicitly refuses any DB not prefixed `marathon_photo_test` or where schema `marathon` already exists.

To create an empty test database, use pgAdmin's **Databases → Create → Database** dialog and name it `marathon_photo_test_02`. No shell deletion/drop command is necessary. This is a separate disposable testing environment; it does not modify your current project DB.

## What is covered

| Script | Database-level behavior |
|---|---|
| `00_schema_smoke.sql` | 38 real tables, 37 FORCE RLS tables, FK preservation, safe roles. |
| `10_constraints.sql` | Event-wide bib uniqueness, cross-organization staff/photo match rejection, currency checks, unique processing job, match review trail. |
| `20_rls.sql` | Missing tenant context, org A vs org B isolation, public published-event scope, public roster denial. |
| `30_biometrics.sql` | Communications consent rejection for enrollment, valid enrollment/search, withdrawal lockout/cancellation, pending provider deletion, bib independence. |
| `40_financial.sql` | Snapshot total vs payment amount, missing lines, capture, refunds on correct payment, aggregate refund cap, purchase entitlement, download revocation. |
| `50_photo_processing.sql` | Raw OCR immutability, source-type constraints, bib corrections vs approved match, independently versioned jobs, lease constraints, usage reversal. |

## What the suite does *not* prove

- Cryptographic verification of emails, session tokens, webhook signatures or Cognito claims (no backend).
- Correctness of Rekognition/S3/SQS calls or deletion completion (external providers).
- Serialization anomalies under concurrent application processes beyond explicit PostgreSQL locking rules; add two-connection integration tests before real payments and biometric searches.
- Full authorization for every distinct organizer/event staff role; the staff permission matrix is an application design task.
- Query performance at 50k images, which needs realistic data and `EXPLAIN (ANALYZE, BUFFERS)`.

## Safety and troubleshooting

- `run_tests.py` verifies server version, database name and absence of schema **before** creating anything. It does not DROP a database, uninstall roles or delete other schemas.
- Each test file wraps synthetic fixtures in `BEGIN; … ROLLBACK;`. `ON_ERROR_STOP=1` stops on unexpected SQL errors, and PL/pgSQL blocks explicitly fail when invalid operations are accepted.
- If test DB contains an existing `marathon` schema after a prior run, create a fresh empty test DB and rerun; the runner intentionally refuses to overwrite.
- PostgreSQL group roles from the DDL are cluster-global and remain after test creation (they are `NOLOGIN`); this is expected. Run the suite only in an explicitly approved local/test server.
- **Observed execution status:** On 16 November 2026, the user installed this DDL successfully on PostgreSQL 17.12 (`server_version_num=170012`), then ran all six corrected SQL scripts successfully using local `psql`. The initial test-harness failures were corrected and are included in this package. Individual SQL scripts were observed passing; the Python runner's full automatic run was not separately observed. The assistant workspace itself has no PostgreSQL server or `psql`.
