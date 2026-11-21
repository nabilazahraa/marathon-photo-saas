# P3-013 implementation report

Date: 21 November 2026 (Asia/Karachi). Owner: Shaheer Tariq.
Local implementation and comprehensive verification complete; independent review,
QA, hosted CI and exact-head human release approval remain outstanding.

## Workspace and scope

Verified before edits and again on resumption:

- Worktree: `E:\marathon\marathon_photo_app_p3_013`.
- Branch: `task/P3-013-pipeline-progress`.
- Starting HEAD: `658176f277e31d49cb5042a9b40f6ea6c24f7382`.
- Initial index and worktree completely clean, including no untracked project files.
- P2-011 and P3-007 through P3-012 implementations, migrations through 0013 and
  current OpenAPI v0.10 present. Formal dependencies remain exactly
  `[P3-008, P3-009, P3-010, P2-011]`. Committed P3-012 is the intentional stacked
  development base, not a newly mandated dependency.

Only the task's four allowed path groups are changed. AGENTS.md, task YAML,
frozen v0.2/schema SQL suites, all migrations/Alembic revisions, ORM models,
security/grants, workers, infrastructure, frontend, auth infrastructure and
dependency manifests/locks remain unchanged. No work in other branches/worktrees.

## Requirements and owner decision

Read AGENTS.md; tasks P3-013, P3-001 (especially #16), P2-011; approved SRS v1.0
(DOCX XML read without edits), particularly FR-ORG-07 and FR-BIL-02/03; approved
schema decisions; frozen v0.2; current architecture; Phase 2 and P3-007/008/010/012
runtime guidance; relevant P3-008 through P3-012 implementation reports; current
OpenAPI v0.10; actual pricing/uploads/organizer/publication/schema/auth/deps/
onboarding implementations, processing workers, migrations 0011-0013 and test
infrastructure. Sources resolve attempt-versus-acceptance, canonical validation
receipts, all-version job lifecycle, net usage and publication independence.

P3-001 #16 approves warnings at 80% and notice at 100% for positive allowances.
The authoritative documents did not specify zero allowance, so implementation
paused with no file changes for the explicitly required owner decision.

**Shaheer Tariq approved Option 2 in the active conversation on 21 November 2026:**
with a valid zero-photo contract, zero net accepted usage has no threshold warning;
positive net usage reports an allowance-exceeded notice; a valid reversal back to
zero clears it. No percentage calculation or zero denominator is used. Every net
accepted photo remains an overage. A missing contract stays distinct from a valid
zero allowance. This decision only resolves that edge case and grants no review,
QA, release or deployment approval. The rule is documented in v0.11 and tested
against real PostgreSQL with zero, positive, reversal and missing-contract states.

## Exact source inventory

| File | Change |
|---|---|
| `apps/api/src/marathon_api/routers/progress.py` | New event and batch scoped summary GETs, fixed set-based aggregate and live authorization predicates |
| `apps/api/src/marathon_api/routers/organizer.py` | Include progress router |
| `apps/api/src/marathon_api/routers/pricing.py` | Add exact allowance warnings; read contract, ledger, registrations and live billing authority in one snapshot |
| `apps/api/src/marathon_api/schemas.py` | Add PipelineProgress/PipelineBatchCounts and nullable UsageView.allowance_warning |
| `apps/api/tests/test_pipeline_progress.py` | Real PostgreSQL progress, lifecycle, isolation, revocation and concurrency regressions |
| `apps/api/tests/test_usage_warnings.py` | Real net usage, threshold/reversal/no-contract/zero allowance, exact money and billing access regressions; integer boundary unit cases |
| `apps/api/tests/test_pipeline_progress_contract.py` | Preserve v0.10 operations/fields, generation reproducibility, runtime schema and real response assertions |
| `apps/api/tests/test_contract_v0_4.py` | Point exhaustive current route/response checks to v0.11; retain all existing assertions |
| `apps/api/tests/test_tenant_matrix.py` | Add both routes to exhaustive cross-tenant/role checks; retain existing security assertions |
| `apps/api/tests/p3_013_local_checks.py` | Adapt P3-012's authorized disposable PG17 wrapper; full, focused, P3-only and worker-security modes; live AWS HTTP denied |
| `docs/api/update_p3_013_contract.py` | Reproducible v0.11 generator, with explicit nullable-enum handling in OAS 3.0 |
| `docs/api/marathon_photo_openapi_v0_11.yaml` | Additive progress and warning contract |
| `docs/api/p3-013-runtime.md` | Exact metrics, overlap, access, snapshot semantics and approved warning policy |
| `docs/api/P3-013-implementation-report.md` | This implementation/evidence report |

Ignored `.venv`, tool caches and `.storage/p3-013` verification clusters/logs are
local execution artifacts, not source deliverables. No credential is copied into
source/report. No existing test is deleted or weakened.

## API and counting decisions

New GETs under `/v1/organizer/events/{eventId}`:

- `/pipeline-progress`: owner/admin event aggregate.
- `/upload-batches/{batchId}/progress`: owner/admin, or only the photographer's
  own batch in the actively assigned photographer event scope.

Both return PipelineProgress: event/batch identity, persisted batch status,
four persisted lifecycle batch counts and fixed-size integer metrics.
The existing photographer batch receipt GET is preserved unchanged.

| Metric | Source/definition |
|---|---|
| uploadedCount | Completed photo_upload_sessions, including later rejected, duplicate and failed validation |
| uploadAttemptCount / uploadingCount | All sessions / initiated or uploading sessions |
| acceptedPhotoCount | Unique persisted photos, independently of usage reversals |
| rejectedCount / duplicateCount | Canonical rejected / duplicate photo_validation_jobs |
| validationPendingCount | Completed session with no validation job or queued/running job |
| validationFailedCount | Dead-letter validation receipts |
| abandonedCount | Expired or aborted sessions |
| processingCount | Distinct photos with any queued/running processing job |
| processingFailedCount | Distinct photos with any failed/dead-letter processing job |
| failedCount | Abandoned sessions + failed validation receipts + photos with downstream failures; rejected validation remains separate |
| publishedCount | Current photos.publication_status=published, solely |

These **overlap**: attempt completion, accepted identity, pipeline work, failure and
publication are separate facts. A photo can be accepted, processing and published
at once; mixed stages/versions can make it processing and failed simultaneously.
No sum-to-total assertion is made. Legacy accepted photos without multipart
receipts remain visible as photos; receipt and photo totals need not be equal.

One unique validation job per session prevents retry multiplication. Processing
jobs group by photo before counts, across every kind and processing version.
Older pending and terminal failed work stays visible, consistent with P3-010's
all-version reconciliation, without counting historical rows as extra photos.
No latest-version-only rule is invented. Empty scopes yield zero. Batch statuses
remain persisted states, including uploading, processing and partial failures;
the summary never seals, expires, reconciles or performs cleanup/provider I/O.
P3-010 tombstones and accepted originals survive cleanup. Existing reconciliation
can lag settled jobs, which is documented rather than hidden by inferred states.

P3-012 publication uses exactly the current status, never preview success or
whole-photo processing_status. Reads leave published_at untouched and retain
hide/review clearing and genuine republication/no-op behavior. Tests exercise the
actual publication path and preview worker, including pending OCR and concurrent
hiding.

P2-011 `/usage` retains every prior field/type and monetary meaning. Its accepted
count sums the net photo_usage_events ledger, including reversals. Duplicates and
rejections do not add billable originals. The new nullable string allowanceWarning
is null without contract; none below threshold; warning from 80% to below 100%;
notice exactly at 100%; exceeded above allowance. Zero allowance uses the explicit
owner decision above. Integer multiplication comparisons and Python integer money
arithmetic preserve exact boundaries and decimal-string minor-unit serialization.
No default allowance, rate, currency or contract is introduced. Organizer sales
revenue, fixed event fee and disclosed overage model are unchanged.

## Authorization, RLS and concurrency

Verified Cognito subject -> active application user -> active organization and
membership -> capability/event assignment/batch ownership. Owner/admin authority
is organization-wide for its events and requires no separate event assignment.
Photographer membership and exact photographer assignment are both required for
its own batch; billing and viewer roles cannot inspect processing. Usage retains
owner/admin and assigned billing access, with photographers denied.

Existing separate restricted LOGIN/startup verification, transaction-local tenant
context and FORCE RLS remain. Every aggregate relation has explicit tenant/event
predicates, optionally scoped batch; live organization/membership/assignment/
ownership predicates share the count statement snapshot. The existing identity
ticket/user SHARE lock rechecks identity within the read transaction. No pipeline,
organization, membership or assignment row locks are introduced by summaries.
No new privileged function, role, grant or security-definer code is added.

Progress is a fixed read SELECT CTE in a normal tenant transaction with existing
timeouts and the existing `_lock_identity` helper. It does not use the mutation
statement guard, whose deliberate top-level CTE rejection is preserved unchanged.
Usage is a single ordinary SELECT inside the existing guarded identity transaction.
The only bookkeeping writes are transient existing identity tickets: GET never
writes usage, charge or audit history. Bounded execution uses existing two-second
lock/five-second statement limits and generic sanitized errors.

PostgreSQL statement-level MVCC consistently observes all aggregate state before
or after concurrent commits. Receipt/photo/job/batch aggregates are computed
separately, eliminating Cartesian multiplication. Identity revocation is pinned
by the user lock; other revocations committed before the count snapshot deny
access, and later commits govern subsequent requests. Separate HTTP requests have
separate snapshots. No batch/photo/job lock inversion or S3 enumeration is used.
Tests use actual restricted workers and real concurrent PostgreSQL connections,
including atomic acceptance, worker/batch state commits, publication/hiding and
ledger/contract changes. Query result size and query count are bounded; server
work still scales with scoped rows/versions and is subject to timeout. No
production throughput or constant-time aggregation claim is made.

## OpenAPI compatibility

v0.10 and all earlier files remain byte-for-byte unchanged. v0.11 preserves all
other operations/components, extends the existing UsageSummary with a nullable
allowanceWarning, and adds two documented implemented progress operations/models.
Prior usage fields, required fields, types, billing scope and response reference
are preserved. Nullable enums explicitly include null for OAS 3.0 validation.
Tests reproduce the complete generated artifact, compare prior operations and
schemas except the additive warning, match runtime models and validate actual
PostgreSQL-backed progress/usage JSON. Exhaustive runtime inventory and tenant
matrix tests include both routes.

## Verification environment and results

Python 3.13.17; uv 0.9.10 at
`C:\Users\hp\AppData\Local\Python\pythoncore-3.13-64\Scripts\uv.exe`;
PostgreSQL 17 at `E:\PostgreSQL\17\bin`. Locked dependencies installed offline.
Successful local runs set PATH to that uv directory, UV_OFFLINE=true and
UV_CACHE_DIR to the ignored worktree `apps/api/tests/.storage/uv-cache`.

The wrapper runs the unchanged mandatory `uv run --project apps/api python
scripts/db.py test` inside a fresh SCRAM/password-protected loopback-only random-port
cluster. Inspected scripts/db.py first: only a generated marathon_photo_test_*
database is created/dropped, never marathon_photo_dev. Frozen SQL suites precede
migrations and all migration SQL suites; API tests use real restricted LOGINs and
FORCE RLS. Worker-security mode runs db/tests/test_worker_event_controls.py in its
own isolated cluster. AWS config/credential locations are absent, EC2 metadata is
disabled and a sitecustomize botocore HTTP guard fails closed. Providers/identities
are synthetic test adapters. No SQLite or mocked query results.

| Command from repository root | Result / exit |
|---|---|
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | 137 files already formatted; exit 0 |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | All checks passed; exit 0 |
| `uv run --project apps/api mypy --strict apps/api/src` | 57 source files, no issues; exit 0 |
| `uv run --project apps/api python scripts/check_repo.py` | Repository/task conventions and frozen v0.2 baseline passed; exit 0 |
| `uv run --project apps/api ruff format --check docs/api/update_p3_013_contract.py` | 1 file formatted; exit 0 |
| `uv run --project apps/api ruff check docs/api/update_p3_013_contract.py` | Passed; exit 0 |
| `git diff --check` | Passed, exit 0; existing LF normalization notices on the two updated historical test files |
| `uv run --project apps/api python apps/api/tests/p3_013_local_checks.py --p3-only` | 42 passed, 1464 deselected, 1 existing Starlette warning in 94.73s; exit 0 |
| `uv run --project apps/api python apps/api/tests/p3_013_local_checks.py --focused` | 255 passed, 1251 deselected, 8 warnings, 72 subtests passed in 574.09s; no skips; exit 0 |
| `uv run --project apps/api python apps/api/tests/p3_013_local_checks.py --worker-security` | 61 passed in 22.04s, no skips/warnings; exit 0 |
| `uv run --project apps/api python scripts/db.py test`, executed by `uv run --project apps/api python apps/api/tests/p3_013_local_checks.py` | 1503 passed, 3 skipped, 54 warnings, 72 subtests passed in 1883.40s (31:23); inner harness and wrapper exit 0 |

P3-only success evidence: `apps/api/tests/.storage/p3-013/eff2209d0b4c4eaba5835caaf287e649/`.
Worker-security success evidence: `apps/api/tests/.storage/p3-013/cc71c0868fe340649c00f696d6a07e8f/`.
Broad focused success evidence: `apps/api/tests/.storage/p3-013/9821d57dd0a74ac4b129eb9b0df26ffd/`.
Full success evidence: `apps/api/tests/.storage/p3-013/92a8940d2a7c40949a173ac84873d58a/`.
All four verified disposable database/LOGIN cleanup and stopped their clusters. Source
hashes for the 13 implementation/test/contract/runtime files are recorded in
`.storage/p3-013/final-source-manifest.json`; this report is excluded so verification
results can be completed without changing verified implementation source.

The full and broad focused warnings are the existing Starlette/httpx and Alembic
path-separator deprecations, not new warnings. The full suite's three unchanged
skips are:

- `tests/test_recognition_integration.py:15`: Live DetectText requires separate
  owner AWS authorization.
- `tests/test_storage.py:569`: Symlink creation is unavailable for this Windows user.
- `tests/test_storage_s3_integration.py:22`: Live S3 probes require explicit
  authorization and development configuration.

The focused/P3-only runs have no skips. No test was deleted, weakened, newly skipped
or suppressed. All six original frozen PostgreSQL suites and all numbered migration
SQL suites through 0013 completed successfully before the focused/full API runs.
All new security/tenant, authorization, counting, warning and real concurrency
regressions passed, together with the existing full regression and worker-security
suites. No unmodified-tree full run was performed in this session; prior dependency
reports remain historical evidence, not a newly executed baseline.

### Initial attempts and corrections

- Initial shell discovery found uv was not on PATH; resolved the existing pinned
  executable from the P3-012 report, without installing/upgrading tooling.
- Offline locked sync initially exited 1 because sandbox access to uv's existing
  cache was denied. Approved retry exited 0, installed 82 locked packages and
  emitted the existing cross-volume hardlink-to-copy warning. No lockfile change.
- Initial Ruff check found 17 style/import/fixture-alias issues; next attempt found
  four remaining long lines. Corrected them. Subsequent full Ruff/format checks
  passed. Strict mypy passed with 57 source files.
- Initial standalone contract checks passed (2 tests, 1 deselected) with the existing
  Starlette deprecation and a sandbox pytest-cache warning. A second standalone
  run passed after nullable-enum corrections, also with a sandbox cache warning.
  Failed temporary pytest cache artifacts are removed within this worktree.
- First focused wrapper exited 1 before tests: pg_ctl could not create its Windows
  restricted token (error 87). Approved unsandboxed loopback-only retry started
  successfully. No development or live database was touched.
- The first focused run exposed the progress CTE's incompatibility with the
  existing mutation statement guard (generic 503); corrected by using the normal
  bounded read transaction and existing identity lock helper. Guard/parser/auth
  infrastructure and workers remain unchanged. Initial broad focused result:
  33 failed, 222 passed, 1251 deselected, 8 warnings, 72 subtests passed in 561.29s;
  exit 1, with disposable database/LOGIN cleanup verified and cluster stopped.
  Failures included that guard, the stale pre-correction nullable-enum contract,
  and synthetic JPEG fixture collisions. Evidence: `581c65ddabd048529594d5ca64232455`.
- The first full run, started concurrently, was explicitly interrupted after this
  finding to avoid finishing a superseded implementation. Its harness exited 1,
  dropped the disposable database and stopped its cluster, but an interrupted
  session-fixture LOGIN remained in that stopped cluster. This is not a pass;
  its exact stopped cluster directory was subsequently verified with pg_ctl status
  (exit 3, not running) and removed within the checked worktree evidence root,
  retaining logs. The failed-start cluster was removed with the same checks. Thus
  no stale LOGIN/database survives from these superseded clusters. The first
  process-stop selection attempt refused ambiguous wrapper inventory (exit 1);
  the next targeted only that full wrapper's pytest children and exited 0.
- OAS 3.0 null-enum validation was corrected for both allowanceWarning and
  batchStatus. Synthetic threshold images use widely separated colors so lossy
  JPEG quantization cannot accidentally make intended distinct fixtures duplicates.
- The first corrected P3-only run returned 1 failed, 41 passed, 1464 deselected,
  1 warning in 90.22s, exit 1 (`439f3bb9ae154a62ad2d19749c18f493`). Its mixed-outcome
  fixture omitted the transaction-local context required by the FORCE RLS receipt
  insertion guard. Added that context to fixture seeding; no guard/schema change.
  Database/LOGIN cleanup was verified and its cluster stopped.

## Remaining release gates and limitations

Local implementation/self-review is not independent review or independent QA.
Required evidence remains: independent review (including authorization/counting
and snapshot/security assessment), independent QA appropriate to substantive
risk, hosted CI, and final exact-head human merge approval coordinated by Shaheer
Tariq. No approval is fabricated and Phase 3 is not declared complete. Task YAML
remains unchanged because it is outside this task's allowed edit paths.

No owner-only gate is exercised: no production AWS work, real participant data,
biometrics, payment provider action or retention/deletion policy change. Separate
production_aws approval is still required before bootstrap/deployment; previous
ownership/threshold decisions do not grant it. Dependency deployment/activation
limitations remain those in P3-007 through P3-012 reports. Production-size load
validation and eventual persisted batch-status reconciliation remain documented
operational considerations, not a claim of deployed readiness.

No staging, commit, push, PR creation/modification, merge, fetch/rebase/reset,
deployment, live AWS call, outbound message, live payment or real participant
dataset was used. Final checks verified the original HEAD
`658176f277e31d49cb5042a9b40f6ea6c24f7382`, branch
`task/P3-013-pipeline-progress`, empty index and exactly the 14 allowed source
deliverables above. All 13 frozen implementation/test/contract/runtime hashes match
the source manifest used for the successful full run. Protected schema/migrations,
auth infrastructure, workers, dependencies, frontend/infra and historical OpenAPI
files have no diff against HEAD. All changes remain unstaged and uncommitted.
