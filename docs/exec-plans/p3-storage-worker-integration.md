# Phase 3 storage/worker local integration

Date: 20 November 2026. Project owner: Shaheer Tariq.
Integration and local verification: implementing Codex session, not independent review/QA.
Worktree: `E:\marathon\marathon_photo_app_p3_integration`.
Branch: `integration/p3-storage-worker`.

This record covers local integration only. Independent review/QA, hosted CI and
exact-head human approval remain outstanding. No AWS resources, real participant
data, outbound messages, pushes or pull requests are part of this work.

## Source and conflict resolution

- Base / first parent: `b2e9e9d9d871a5f77d7d5b67f999bfeab521f55c` (P3-005),
  containing P3-003 `c70491a92fc8a586c637075191ce5953b3bd2096` and
  P3-002 `69c87d4915fe982f0b38d128e4a021baee37dd75`.
- Merge / second parent: `a443b0b77f0454e9fca0abe8d09d0958a903df6d` (P3-004).
- Both inputs were verified as commit objects; their merge base is P3-002 `69c87d4`.
  The requested integration directory did not exist before creation. All seven
  pre-existing worktrees and ten local feature branches were inventoried. Existing
  dirty Phase 2 worktrees were left untouched.
- The only textual conflict was README.md: both branches inserted a section before
  the web dashboard. Retained the worker section followed by the storage section,
  including both components' limitations and historical verification evidence.
- Settings and `.env.example` merged automatically. Checked fields, environment
  names and lockfile packages for duplicates. Separate `WorkerSettings` retains
  worker-only credentials; storage fields remain in API `Settings`.
- `pyproject.toml` and `uv.lock` match P3-004 exactly. Pillow 13.0.0 is the only added
  package relative to the base; every previously locked package version is preserved.
- P3-004 storage implementation and its tests match that source commit exactly.
  Database code, all migrations/SQL tests, frozen baseline, worker implementation
  and infrastructure match the integration base exactly.
- Added three configuration regressions in `apps/api/tests/test_p3_integration.py`:
  shared environment with local storage, shared environment with S3 storage, and
  worker startup settings without any API/storage credentials.

## Verification

**Integration result: PASS (local).** Raw local logs and source hashes are ignored
under `.storage/integration/`.

| Check | Local result |
|---|---|
| Locked dependencies | PASS; uv 0.9.10, Python 3.13.17; existing versions preserved |
| Git object integrity | PASS; `git fsck --full --no-dangling` |
| Repository/frozen baseline | PASS; frozen schema and original six suites unchanged |
| Six frozen SQL suites / ten migration SQL suites | PASS |
| Complete API/PostgreSQL rerun | PASS; 888 passed, 2 skipped, 37 warnings, 72 subtests passed in 722.57s (0:12:02) |
| Separate P3-003 database/security regressions | PASS; 61 tests |
| Focused offline storage, queue and shared settings | PASS; 101 passed, 2 skipped |
| Fresh-database branding/health diagnostic rerun | PASS; 7 passed |
| Ruff format / lint | PASS |
| Strict mypy | PASS; 38 source modules |
| Python dependency audit | PASS; no known vulnerabilities, editable app excluded |
| Web lockfile dependency audit | PASS; zero vulnerabilities |
| Infrastructure lockfile dependency audit | PASS at existing CI high threshold; 2 moderate findings in the existing CDK/minimatch chain |
| Gitleaks history / changed source | PASS; zero findings; merge history checked again after commit creation |
| Complete source snapshot secret scan | One unchanged historical QA content digest, independently recomputed from its historical OpenAPI bytes and verified identical to base; no new suppression |
| Runtime/test/database source hashes | Unchanged during verification (126 source/test/baseline paths captured) |
| Existing feature branches | All ten pre-existing branch tips preserved |
| Live AWS operations | Not run |

The first full run ended with **887 passed, 2 skipped, 72 contract subtests passed,
and 1 setup error**: a PostgreSQL connection timeout while starting the health/readiness
fixture. That run spanned a long execution interruption. A fresh-database run of the
preceding branding sequence and health test passed all seven tests without a code
change. The uninterrupted complete rerun passed on the same source files, establishing a
single clean full-suite result. Default pytest traceback frames included ephemeral database
connection diagnostics; those credentials' disposable LOGINs were dropped and the
local diagnostic log was redacted. The final rerun uses `--tb=line`; no raw database
credentials or logs are committed. One initial diagnostic wrapper invocation omitted
the required `test` argument and was corrected before its seven tests ran.

The two skips are the explicitly disabled live S3 probe and Windows symlink creation.
The existing FastAPI/Starlette and Alembic deprecation warnings are unchanged.

- Python 3.13.17, uv 0.9.10, PostgreSQL 17; locked dependency sync passed.
- New loopback-only, password-protected disposable PostgreSQL clusters on ports 57626/57627/57628/57629 (initial, security, diagnostic and final runs).
  Durability flushes are disabled only in this disposable cluster. Test harnesses
  create/drop only their own `marathon_photo_test_*` databases and generated LOGINs.
  Existing development databases and clusters were not used. Every owned test database
  and generated LOGIN was removed, and all four disposable clusters were stopped.
- AWS variables and live S3 opt-in are removed from child environments; SDK shared
  config/credential files point to absent files and metadata discovery is disabled.
  A local `sitecustomize` transport guard blocks all botocore HTTP requests in full
  database tests. Storage tests additionally block HTTP and inject Stubber/synthetic
  providers. No live AWS credentials are supplied.

## Remaining integration boundaries and P3-006 readiness

P3-006 is ready for local implementation on this combined base. Independent review/QA,
hosted CI and human approvals remain release gates. This does not approve release or
mark Phase 3 complete.

- P3-006/P3-007 must add authorized upload sessions/completion, assignment rechecks,
  upload-window enforcement and durable enqueue reconciliation. Existing placeholder
  routes are unchanged; no end-to-end upload pipeline is claimed here.
- Local multipart intentionally fails closed; multipart contract tests use offline
  S3 stubs. P3-006 must choose explicit offline upload test wiring without exposing
  an insecure local direct-upload endpoint.
- S9 branding remains wired to local storage. Deployed S3 branding needs separate
  reviewed application wiring and IAM grants.
- Worker preview/OCR processors and storage consumption are future P3-008/P3-009
  work. `create_storage` currently takes API Settings, which requires API/identity
  DSNs; future worker storage wiring needs storage-only configuration without
  giving the worker API credentials. No unused processor wiring is added here.
- Lambda remains disabled. Packaging for Linux ARM64, RDS CA/secret configuration,
  queue ARN/URL environment wiring, any DLQ consumer and deployed IAM/CORS evidence
  remain as documented in the P3-002/P3-004/P3-005 component records.
- Live S3 integration is intentionally unexecuted. Windows symlink creation is
  unavailable; Linux hosted CI must exercise that test.
- Existing CDK/minimatch moderate advisory remains; no dependency overrides or
  automatic audit fixes were applied.
- Independent security review/full QA, applicable schema/security decisions,
  hosted CI and exact-head human approval remain outstanding. Owner-only
  `production_aws` approval is still required before bootstrap/deploy/activation.

## Changed paths relative to the integration base

- `.env.example`
- `README.md`
- `apps/api/pyproject.toml`
- `apps/api/uv.lock`
- `apps/api/src/marathon_api/settings.py`
- `apps/api/src/marathon_api/storage.py`
- `apps/api/tests/test_events.py`
- `apps/api/tests/test_tenant_matrix.py`
- `apps/api/tests/test_storage.py`
- `apps/api/tests/test_storage_s3_integration.py`
- `apps/api/tests/test_p3_integration.py`
- `docs/exec-plans/p3-storage-worker-integration.md`
- `tasks/P3-INTEGRATION.yaml`
