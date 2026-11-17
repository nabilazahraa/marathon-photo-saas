# Marathon Photo SaaS — PostgreSQL v0.2 database validation

**Date:** 16 November 2026 (Asia/Karachi)  
**Target:** PostgreSQL **17.12** (`server_version_num = 170012`)  
**Database:** `marathon_photo_test_02` (isolated test database)  
**Method:** User executed `psql` on the installed PostgreSQL server and shared full terminal results. The assistant did not access the local server or its credentials.

## Schema installation

**PASS:** `marathon_photo_schema_v0_2.sql` executed to `COMMIT` on a clean database. PostgreSQL reported successful creation of tables, indexes, PL/pgSQL functions, triggers, RLS policies and group-role permissions.

The smoke test reported:

| Measure | Observed |
|---|---:|
| Tables | 38 |
| FORCE RLS tables | 37 |
| Foreign keys | 67 |
| Foreign-key catalog validation | PASS |
| Service-role privilege boundaries | PASS |

## Automated SQL test results

| Script | Result | Evidence from observed PostgreSQL output |
|---|---|---|
| `00_schema_smoke.sql` | PASS | 38 tables, 37 FORCE RLS tables, 67 foreign keys; safe role attributes. |
| `10_constraints.sql` | PASS | Duplicate bib, cross-org assignment and photo match, invalid currency, duplicate processing job all rejected; match review audit recorded. |
| `20_rls.sql` | PASS | Missing tenant context denies access; Org A/B isolation; cross-organization writes rejected; public role denied registration table; published events resolve. |
| `30_biometrics.sql` | PASS | Communications consent cannot enroll a face; withdrawal rejects search and queues deletion; bib lookup remains available; provider deletion timestamps recorded. |
| `40_financial.sql` | PASS | Payment/order consistency; refund correct-order binding; purchase entitlements; aggregate refund limit; authorized download and automatic revocation following full refund. |
| `50_photo_processing.sql` | PASS | Immutable raw OCR; invalid evidence fields rejected; corrected-bib/approval consistency; independent job versions and lease constraints; valid photo usage reversal. |

Each script's fixture transaction ended in `ROLLBACK`, so synthetic data was not committed. The installed schema persists in the test database.

## Test-harness corrections discovered during validation

The following were **tests incorrectly expecting a particular result/error**, not defects requiring changes to the PostgreSQL schema:

1. `10_constraints.sql` originally assumed a tenant-scoped count while executed as the `postgres` superuser, which bypasses RLS. The fixture assertion is now explicitly scoped to Organization A.
2. `50_photo_processing.sql` originally submitted an approved bib match with no detection reference, triggering the approved-bib evidence guard before the intended structural `CHECK`. The case now tests a `candidate` without evidence, so the intended `CHECK` violation is exercised.
3. `50_photo_processing.sql` originally used an unauthorized `face_index` job to test missing lease; the face-indexing guard correctly blocked the job first. The case now uses a normal `preview` job version 2, so it reaches the missing-lease `CHECK`.

The corrected tests appear in the final bundle. The v0.2 DDL required no repair during the real PostgreSQL execution.

## Remaining limitations (not silently treated as tested)

- No concurrent two-session stress test for simultaneous refunds, grants/withdrawals, job leases or transaction isolation anomalies.
- No 10k–50k photo data-load trial, query-plan profiling or production traffic rehearsal.
- No external Cognito, S3, SQS, Lambda, Rekognition or merchant-provider execution: schema and database tests only, as requested.
- Business and regulatory policy approvals (minors/biometric retention, refund allocation and chargebacks, provider merchant flows) remain open in `database_design_decisions.md`.
- The full Python `run_tests.py` orchestration was not rerun after corrections; all six constituent SQL scripts **were** executed successfully on real PostgreSQL 17.12.

**Conclusion:** The complete v0.2 schema and supplied corrected SQL test suite were successfully validated on a real PostgreSQL 17+ instance. This satisfies the requested database-schema validation gate; it is not a claim that the future backend or external integrations have been tested.
