# P3-014 implementation report

Date: 22 November 2026 (Asia/Karachi). Project owner: Shaheer Tariq.
Risk: PROTECTED. Local implementation candidate for the approved conservative scope.
**Original general processing-retry acceptance remains partially satisfied.**
Local implementation/verification for this scope is complete; independent security review, independent full
QA, hosted CI and exact-head human approval are outstanding. No release approval
or complete Phase 3/task status is asserted.

## Verified workspace and authority

Initial verification, before project edits, returned:

- Worktree: `E:\marathon\marathon_photo_app_p3_014`.
- Branch: `task/P3-014-failed-job-retry`.
- Expected and actual initial HEAD: `4120c6a3c1ad4099a9ea5116be6315d59f7a9270`.
- Empty `git status --short` and `git diff --cached --name-only`.
- HEAD subject: `feat(P3-016): photographer bulk upload web view`.
- P3-005 runtime/queue/dispatch, security tests and processing-worker guidance are
  inherited. Formal dependency remains `[P3-005]`; P3-016 is the intentional
  development base, not another formal dependency. No dependency approval is inferred
  from source presence or the inherited task's planned status.

Reviewed the supplied brief; AGENTS.md; tasks P3-014/P3-005/P3-001; SRS v1.0
FR-OPS-02, FR-UPL-06/07 and NFR-REL-01; schema decisions/database security;
current architecture and Phase 3 progress; frozen job/photo/match/usage/audit schema;
admin authentication, database, error, schema and router conventions; actual worker
runtime/contracts/queue/dispatch/publication/recovery/Lambda/pipeline/bib-rematch
behavior; relevant 0002/0009/0010-0013 SQL and Alembic revisions/security tests;
P3-007/008/009/010/011/012/013 implementation evidence; v0.11 and existing contract,
admin, upload, worker and tenant regression infrastructure.

Two design stops were reported without edits: terminal recovery was unspecified,
and existing cleanup retry resets attempts. Shaheer selected conservative scope and
then explicitly authorized the **upload_cleanup_jobs-only exhausted attempt reset**
in the active conversation. This permits the unchanged marathon.retry_upload_cleanup
function to move eligible dead_letter/count 5 to pending/count 0. Every other
exhausted budget stays unchanged. These are implementation-scope decisions, not
independent security/QA, hosted-CI or final release approvals.

## Complete changed-file inventory

All source/report changes are within the original P3-014 allowed paths. No task
record is edited because the brief expressly prohibits doing so.

| File | Change |
|---|---|
| apps/api/src/marathon_api/routers/admin.py | Registered admin router gains bounded listing and explicit cleanup retry |
| apps/api/src/marathon_api/schemas.py | Strict safe response models, category/error enums and empty retry command |
| db/migrations/0014_admin_failed_jobs.sql | Narrow resolver, four definer functions, policies/grants and six partial failure indexes |
| db/migrations/versions/0014_admin_failed_jobs.py | Ordered forward-only 0013->0014 revision |
| db/tests/140_admin_failed_jobs.sql | Ownership/ACL/RLS/role/column/function hardening and positive/negative authorization |
| db/tests/70_staff_onboarding.sql | Accept current 0014 stamp, retain prior assertions |
| db/tests/80_mutation_identity_guard.sql | Accept current 0014 stamp, retain prior assertions |
| db/tests/120_bib_matching.sql | Accept current 0014 stamp, retain prior assertions |
| db/tests/130_upload_cleanup.sql | Accept current 0014 stamp, retain prior assertions and BOM |
| apps/api/tests/test_admin_failed_jobs.py | PostgreSQL API/security/privacy/budget/audit/reference/concurrency tests |
| apps/api/tests/test_admin_failed_jobs_contract.py | Additive preservation, generation, live schemas and actual payload checks |
| apps/api/tests/test_admin_failed_jobs_migration.py | Upgrade/replay/no-work mutation and late transactional rollback |
| apps/api/tests/test_contract_v0_4.py | Point exhaustive current contract assertions to v0.12 without removing assertions |
| apps/api/tests/test_tenant_matrix.py | Include new routes and cleanup state in exhaustive denied-mutation matrix |
| apps/api/tests/test_upload_cleanup_migration.py | Preserve exact 0013-specific success/replay assertions by explicitly targeting 0013 |
| apps/api/tests/p3_014_local_checks.py | Isolated PostgreSQL 17 verification wrapper, AWS transport denial, focused/race/worker modes |
| docs/api/update_p3_014_contract.py | Deterministic additive v0.12 generator |
| docs/api/marathon_photo_openapi_v0_12.yaml | New operations and safe response/recovery semantics |
| docs/api/p3-014-runtime.md | Complete work inventory, eligibility, access, concurrency, limitations and forward recovery |
| docs/api/P3-014-implementation-report.md | This implementation/evidence report |

Frozen schema/original six suites, historical migration SQL/revisions and OpenAPI
contracts are unchanged. Worker code, database.py, admin.py, main.py, settings,
dependency manifests/lock, frontend, infrastructure, AGENTS.md and task YAML are
unchanged. The locked environment, local test clusters and retained synthetic
verification logs stay under apps/api/tests/.storage (environment in `.storage/.venv`).
Framework caches and generated bytecode are ignored execution artifacts.
No fixture contains real participant data or a real email address.

## API and supported recovery

`GET /v1/admin/failed-jobs` returns strict `{items,nextCursor}`. Limit is 1-100,
default 50; cursor is category plus canonical UUID. Results sort by category/UUID
with per-category indexed seeks and bounded lookahead in one set-based query.
An empty page has an empty list and null cursor. Pagination is a live view;
concurrent transitions can remove rows and new failures before the cursor require
a new sweep. Listing does not mutate jobs/audits or inspect live SQS queues.

Categories are processing failed/dead_letter, validation dead_letter, duplicate
cleanup dead_letter, publication dead_letter, bib-rematch dead_letter and upload
cleanup dead_letter. Rejected validation, duplicate business outcomes and failed
batch summaries are not independent retryable job failures. The runtime document
records every category's states, budgets, source of truth, leases, idempotency key,
publication linkage and recovery procedure, including bib-rematch mapping/state
tables that have no independent failure status.

Items expose only job/org/event UUIDs, enumerated category/kind/status/error,
nullable version/attempt/budget, operational timestamps and retryable/retryReason.
Unconstrained legacy processing errors are allowlisted or returned as null. No
object key, filename, photo/participant/registration information, OCR/bib/face data,
image URL, provider receipt, secret, lease or raw exception is returned/audited.
Bib pages return null counters/error rather than fabricated values. Physical SQS
dead letters not yet reconciled into database failure state cannot be inferred.

`POST /v1/admin/failed-jobs/{category}/{job_id}/retry` requires `{}` and accepts no
client state overrides. Only upload_cleanup is supported. A true transition
returns canonical job/org/event, pending status, attemptCount=0, transitioned=true
and delivery=durable_cleanup_intent. A valid already-pending replay returns its
unchanged count and transitioned=false. Exhausted pending, running/leased,
completed/protected, invalid-source and unsupported work return 409. Unknown cleanup
UUID returns 404. Identity/permission/validation/unavailability follow existing
sanitized 401/403/422/503 conventions. No client organization or event selector exists.

Only dead_letter/count 5 with no lease and a valid terminal source qualifies:
abandoned requires expired/aborted upload; rejected requires completed upload and
rejected terminal validation. The job is reloaded under FOR UPDATE before every
decision. Inconsistent/missing source state fails closed. The response records
persisted intent, not queue delivery or cleanup completion. Trusted event-scoped
P3-010 recovery must subsequently consume it; no scheduler or AWS activity is enabled.

Non-exhausted failed processing was evaluated and remains unsupported: the current
runtime writes queued/dead_letter instead, recovery sweeps exclude failed, and
identifier-only stale DLQ reconciliation can terminalize revived jobs. No attempt
budget reset, version bump, replay of completed processing or new publication
procedure is introduced for those rows.

## Security, concurrency, audit and publication

StaffDep resolves the actor from verified Cognito identity. Both public database
entrypoints reuse assert_platform_admin and hold SHARE locks on the active user and
platform-admin record; JWT groups/memberships alone grant no platform rights.
The narrow new NOLOGIN/NOBYPASSRLS resolver has no membership edges or retained CREATE
privilege. Its cross-org SELECT policies and column grants exclude sensitive tables
and fields; all tenant tables retain FORCE RLS. Identity has only new list/retry
EXECUTE, with no direct job access or general worker/tenant membership.

PostgreSQL locking requires UPDATE on at least one column. UPDATE(id) on app_users
is a real write capability, not a technically lock-only privilege. The dedicated
authority and its exposed code constrain its use as described below. The separate
platform-admin UPDATE policy has WITH CHECK(false), permitting locks but no actual
updates by this resolver. Cleanup locking remains constrained by the existing tenant
policy after canonical scope is set with set_config(...,true), then restored. No
direct status/attempt update is granted to the new resolver.

The existing cleanup retry ACL is unchanged: worker startup explicitly rejects
other callers. A new internal authenticated bridge, owned by the existing cleanup
authority and executable only by the new resolver, rechecks admin authority then
calls the unchanged recovery function. The cleanup authority receives only EXECUTE
on the internal authorization guard. Identity/tenant/public/worker cannot call either
new internal helper. All four functions fix search_path to pg_catalog,marathon,pg_temp
and revoke PUBLIC execution. New SQL tests check exact allowed grantees and no grant
options. No existing startup verifier or role inheritance is weakened.

Concurrent retries serialize on the canonical job; the loser returns a pending no-op
without resetting attempts or adding audit. Worker SKIP LOCKED claims cannot consume
uncommitted recovery; stale completions cannot match a current lease. Revocation and
retry are tested in both lock orders using observed PostgreSQL lock waits and futures,
not assumed sleeps. Existing original-reference/advisory locks, abort settling,
conditional deletion and completion fencing remain in P3-010. A retried legacy
referenced original becomes protected without an object deletion or identity revival.

A genuine transition inserts job.cleanup_retry_scheduled into platform_audit_events
with server actor, canonical organization/job, event scope and only from/to/count
metadata. Transition and audit share the transaction; injected audit failure and
explicit rollback remove both. Unauthorized, unsupported and pending no-op requests
produce no successful-transition audit. Existing historical audit is untouched.

Cleanup uses its durable database intent directly; no SQS publication exists for this
category. The API performs no network call and holds no lock across one. Existing
provider failures/backoff preserve the intent for trusted recovery; queue availability
cannot lose the new request. No photo, detection, match, usage, consent, payment or
biometric record is changed. Original keys/accepted data never enter resolver output.

## Review of resolver UPDATE(id) on app_users

The grant is necessary for the present SELECT FOR SHARE OF u,a authorization guard:
PostgreSQL requires UPDATE privilege on at least one column of each locked table,
even though the statement does not update any values. The new regression temporarily
revokes UPDATE(id) inside a disposable transaction, observes insufficient_privilege
for the user SHARE lock, rolls back the revoke, then successfully takes that lock.
The lock protects the active app_users and platform_admins records until transaction
commit, including the retry transition and audit insert. FOR SHARE conflicts with
ordinary status UPDATE locks (NO KEY UPDATE). FOR KEY SHARE would allow those
non-key updates; an unlocked check would introduce a revocation race. Existing
deterministic races cover both revocation-first rejection and operation-first
blocking through commit. The design and lock strength are unchanged by this review.

This is **not a lock-only ACL**. app_users has no RLS; a role able to execute
arbitrary SQL as marathon_failed_job_resolver can update id. A new PostgreSQL test
actually changes an unreferenced synthetic user's UUID as that role and rolls the
entire fixture back. Foreign keys may constrain referenced IDs, but they are not
claimed as protection for this permission. The choice of id avoids granting writes
to status/auth_subject; it still conveys real authority over identity keys.

Service roles cannot assume the resolver. Migration preflight and SQL regression
require NOLOGIN, NOSUPERUSER, NOBYPASSRLS, NOCREATEROLE, NOCREATEDB and NOREPLICATION,
and reject all pg_auth_members edges both into and out of the resolver. Thus there
is no direct or inherited SET ROLE path from app, identity, public or worker groups.
Existing database connection checks independently reject unsafe LOGIN attributes
and unrelated inherited memberships. Four new executable tests connect using the
actual scoped service LOGINs (not an administrative session impersonating a group)
and observe SQLSTATE 42501 when each attempts SET LOCAL ROLE to the resolver.
Database administrators remain trusted; no protection against superuser/migration
authority is claimed. These catalog/LOGIN invariants must remain enforced by operators.

Reviewed the four new function bodies and their call chain: list uses SELECT;
lock_failed_job_admin uses assert_platform_admin plus SELECT FOR SHARE;
admin_retry_failed_job uses SELECT FOR UPDATE, transaction-local set_config,
the internal cleanup bridge and an audit INSERT; the bridge rechecks authorization
and invokes the unchanged retry_upload_cleanup. Existing assert_platform_admin
only checks active authority, and retry_upload_cleanup updates upload_cleanup_jobs,
not app_users. No exposed new function or reachable callee has an app_users UPDATE
or an id-assignment path. They accept typed values, contain no caller-controlled
dynamic SQL, fix search_path, schema-qualify tables and revoke PUBLIC execution.
Only list/retry are exposed to identity. Service roles cannot replace these functions,
create objects in marathon or change their ownership. Future definer-code changes
therefore require security review: PostgreSQL does not mechanically restrict the
app_users grant to locking.

A narrower separation of authority is possible: move the app_users SHARE lock
into a dedicated NOLOGIN helper owner with SELECT/UPDATE(id), grant the resolver
only EXECUTE on that static helper, and retain both user/admin locks in the same
outer transaction. That would remove actual app_users write capability from the
larger listing/retry resolver while preserving authorization through commit. It
would still leave the required write capability with a trusted function owner and
add another role/function/ACL boundary requiring independent review and equivalent
race/denial tests. No PostgreSQL lock-only privilege eliminates that trust. Granting
UPDATE on another column merely moves the write capability; advisory locks would
require all revocation writers to cooperate, and adding app_users RLS would alter
the shared identity security model. This review retains the existing design rather
than introducing those changes or weakening revocation fencing. The residual
trusted-definer-code privilege is explicit and remains subject to independent
security approval; the former "row-lock-only" description is corrected.

## Migration and operational recovery

0014 is additive, forward-only, transactional and ordered after 0013. It changes no
historical migration, performs no job backfill/replay and uses no ORM DDL/autogenerate.
Upgrade and late-failure rollback tests compare stored data and catalog grants; head
replay changes nothing. Correct release defects through a reviewed next migration.
Any later production index-build/locking plan requires separate operator review;
no production migration or rollout is authorized here.

## Executed verification

Windows environment: Python 3.13.17, uv 0.9.10, PostgreSQL 17 binaries from
`E:\PostgreSQL\17\bin`. Locked dependencies were synced without manifest/lock edits.
Commands use `py -3.13 -m uv` because uv is not on PATH. Set these non-secret variables:

```powershell
$env:UV_PROJECT_ENVIRONMENT="$PWD/apps/api/tests/.storage/.venv"
$env:UV_CACHE_DIR="$PWD/apps/api/tests/.storage/uv-cache"
$env:PYTHONUTF8='1'
```

| Command | Result |
|---|---|
| `py -3.13 -m uv sync --locked --project apps/api` | Passed; locked 82 packages; initial environment then moved into excluded `.storage/.venv` |
| `py -3.13 -m uv run --project apps/api python scripts/check_repo.py` | Passed; task conventions and frozen v0.2 hashes |
| `py -3.13 -m uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Passed, 142 files |
| `py -3.13 -m uv run --project apps/api ruff check apps/api scripts db/migrations` | Passed |
| `py -3.13 -m uv run --project apps/api python -m mypy --strict apps/api/src` | Passed, 57 source files |
| `py -3.13 -m uv run --project apps/api python docs/api/update_p3_014_contract.py` | Passed; additive generation also compared by tests |
| `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py --p3-only` | Review rerun after final privilege tests: 60 passed, 1506 deselected, 8 warnings, 107.96 seconds |
| `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py --worker-security` | Final-source review rerun passed: 61 tests, 21.13 seconds |
| Earlier `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py` | Historical pre-final run: 1557 tests + 72 contract subtests, 3 skipped, 61 warnings, 1863.19 seconds; not evidence of the final implementation state |
| Final `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py` | Passed after all code/test changes: 1563 tests + 72 contract subtests, 3 skipped, 61 warnings, 1805.90 seconds (30:05), harness exit 0 |
| `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py --focused` | Passed: 272 tests + 72 contract subtests, 1288 deselected, 15 warnings, 574.33 seconds |
| `py -3.13 -m uv run --project apps/api python apps/api/tests/p3_014_local_checks.py --races` | Two fresh runs: 7 passed each, 1553 deselected, 1 warning; 18.19 / 18.53 seconds |
| `git diff --check` | Passed; repeated at final integrity check |
| `py -3.13 -m uv run --project apps/api ruff check docs/api/update_p3_014_contract.py` and corresponding `ruff format --check` | Passed |
| `py -3.13 -m uv run --project apps/api python -m pytest -q apps/api/tests/test_admin_failed_jobs_contract.py -k 'not real_postgresql' -o cache_dir=tests/.storage/p3-014-pytest-cache` | Passed: 2 generator/schema tests, 1 intentionally deselected database case already covered in focused run; 2 warnings |

The wrapper invokes the required `uv run --project apps/api python scripts/db.py test`
inside a new local PostgreSQL 17 cluster with random local-only credentials. The
unchanged harness creates only disposable marathon_photo_test_* databases, runs the
six frozen SQL suites, all numbered SQL suites and API/contract pytest suites, then
removes test databases/LOGINs. Wrapper assertions verify cleanup and stop the cluster.
AWS credential/config sources are suppressed and botocore HTTP transport is denied;
no real AWS fallback completes missing tests. Worker-security mode invokes existing
db/tests/test_worker_event_controls.py on its own isolated cluster.
The final complete review rerun passed all six frozen SQL suites and fourteen
numbered SQL suites before running the entire API/contract suite. It started only
after every code/test change, including final pending-budget/source eligibility
guards, added recovery cases and the six privilege-review cases. Earlier focused
evidence alone was insufficient because the previous full run had already started
before final guards were added; that older full run is explicitly historical above.
No implementation/test change was made during or after the final full run. SHA-256
checks of all 19 non-report deliverables matched the manifest captured at its start;
only this report's evidence text changed. Original worker/runtime and other inherited
implementation code remained unchanged. Both earlier additional race runs used
the final functional migration; the complete review rerun includes those cases.

Retained ignored evidence under `apps/api/tests/.storage/p3-014/`:

- Final full run: `24b19d99308a45048f23b9c6896cd8ed/verification.log`, plus
  `final-source-hashes.json`; all 19 source/document hashes verified unchanged.
- Final 60-case P3-014 run: `57470fb3288d417b89d881c29e49f4f3/verification.log`.
- Final separate 61-case worker security run:
  `906acdff178545edaeb535c610aff4b8/verification.log`.

Every run above exited 0, verified disposable database/LOGIN cleanup and stopped
its own isolated PostgreSQL cluster. These are local implementation checks, not
independent security review, independent QA or hosted-CI approval.

Full-suite skips are exactly:

- test_recognition_integration.py: live DetectText requires separate owner AWS
  authorization, which is not granted for this task.
- test_storage_s3_integration.py: live S3 probes require explicit authorization and
  development configuration; live AWS is expressly prohibited here.
- test_storage.py: this Windows user cannot create the symlink needed by the existing
  storage-hardening test. Linux/appropriately enabled hosted CI still needs to run it.

The full run's 61 warnings are one existing Starlette/httpx test-client deprecation
and sixty existing Alembic path_separator configuration deprecations. Focused and
race warnings are the same framework warnings. The supplemental sandboxed contract
check also warned that pytest could not write its optional cache; assertions passed.
No test expectation was weakened to suppress these warnings/skips. No PostgreSQL
availability blocker remains. Every successful wrapper confirmed disposable database
and LOGIN removal and stopped its own isolated cluster; ephemeral password files
were removed. Only ignored synthetic cluster/log artifacts remain on disk.

Initial failures and corrections are retained honestly:

- Default uv cache access was denied by the sandbox; locked environment setup was
  rerun with approved local access. Hardlink fallback-to-copy was a performance warning.
- Sandboxed PostgreSQL could not create its Windows restricted process token.
  Isolated local verification was rerun outside that process restriction; no existing
  development database or remote resource was used.
- The first migration candidate granted the new resolver EXECUTE on old cleanup retry;
  inherited worker startup correctly rejected it (44 fixture setup errors). That grant
  was removed and the narrow internal bridge preserves the old ACL/startup check.
- The next focused run had 20 failures/29 passes: missing row-lock RLS authorization,
  a synthetic bib-state FK fixture and comparison of OAS 3.1 runtime parameters against
  converted OAS 3.0. Corrected policies/fixture/normalization; assertions were retained.
- Initial lint/import/line-wrap findings were fixed. Standalone Python lacked PyYAML;
  verification uses the locked environment. Repository parsing required UTF-8 mode
  and a `.venv` directory name so its existing environment exclusion applies.
- Moving the ignored environment invalidated the mypy console-script launcher;
  invoking the same installed checker through `python -m mypy` passed strict checking.
- Additional final tests cover original protection, revocation winning lock waits,
  direct helper denial and 129 real failed processing rows across the 100-row bound.
  A final fail-closed guard also rejects unclaimable exhausted pending cleanup without
  resetting it. The new complete final-source review rerun covers these additions.

## Remaining limitations and release gates

FR-OPS-02's general safe retry/reconciliation of partial AI indexing writes remains
incomplete. Listing and audited upload cleanup are implemented; processing,
validation, duplicate-cleanup, publication and bib-rematch recovery remain review-only.
No real partial AI output reconciliation, live DLQ inventory or automatic recovery
scheduler is introduced. All existing biometric restrictions remain active.
The existing API startup verifier is unchanged; operators must apply 0014 before
using these routes. SQL/migration tests check the new function boundary; no new
database.py startup check is claimed. Listed maxAttempts is the recorded limit or
fixed ceiling, not discovery of a lower configured live worker cap.

Broader recovery needs an approved budget/terminal policy and durable retry-generation
fencing against stale messages/DLQ reconciliation. It requires separately authorized
worker/contracts.py, runtime.py, publication.py and pipeline.py changes, review of
dispatch.py/reconcile.py sweeps and bib_rematch.py revision coordination; validation
also requires a new reviewed migration for terminal-result guards. Any relaxation of
old cleanup-function ACLs would require prohibited database.py verifier changes,
which this implementation avoids. See p3-014-runtime.md for exact dependencies.

The schema_or_security_invariant review gate, independent security review, independent
full QA, hosted CI and exact-head human approval are outstanding. Implementer-run
tests do not constitute independent QA or security approval. No subagent/reviewer was
delegated. Shaheer must coordinate separate review/QA and final human review.

## Final integrity

Final checks ran `git rev-parse --show-toplevel`, `git branch --show-current`,
`git rev-parse HEAD`, `git status --short`, `git diff --name-only`, `git diff --check`,
`git diff --stat` and `git diff --cached --name-only`.

Worktree remains `E:/marathon/marathon_photo_app_p3_014`, branch remains
`task/P3-014-failed-job-retry`, and HEAD remains
`4120c6a3c1ad4099a9ea5116be6315d59f7a9270`. No file contents are staged:
`git diff --cached --name-only` is empty. Eleven new files already had intent-to-add
entries at the start of this review; those entries were left unchanged. They appear
as ` A` in short status and are included in the unstaged diff/stat, so the earlier
description of an empty index and eleven `??` files was inaccurate for this review.
All 20 deliverables remain within authorized paths: nine existing files modified
and eleven new files, all with unstaged content and no commit. `git diff --check`
passes. No test was removed or weakened. This review changed only the new migration's
explanatory comment, the existing new-feature test file (six additional cases), the
runtime documentation and this report; the complete 20-file patch inventory remains
unchanged.

```text
 M apps/api/src/marathon_api/routers/admin.py
 M apps/api/src/marathon_api/schemas.py
 A apps/api/tests/p3_014_local_checks.py
 A apps/api/tests/test_admin_failed_jobs.py
 A apps/api/tests/test_admin_failed_jobs_contract.py
 A apps/api/tests/test_admin_failed_jobs_migration.py
 M apps/api/tests/test_contract_v0_4.py
 M apps/api/tests/test_tenant_matrix.py
 M apps/api/tests/test_upload_cleanup_migration.py
 A db/migrations/0014_admin_failed_jobs.sql
 A db/migrations/versions/0014_admin_failed_jobs.py
 M db/tests/120_bib_matching.sql
 M db/tests/130_upload_cleanup.sql
 A db/tests/140_admin_failed_jobs.sql
 M db/tests/70_staff_onboarding.sql
 M db/tests/80_mutation_identity_guard.sql
 A docs/api/P3-014-implementation-report.md
 A docs/api/marathon_photo_openapi_v0_12.yaml
 A docs/api/p3-014-runtime.md
 A docs/api/update_p3_014_contract.py
```

Repository/frozen-baseline checks, Ruff formatting/lint, strict mypy, deterministic
contract checks and allowed-path/index assertions passed. Frozen files remain
unchanged. Implementation ends here for Shaheer's review; no release gate is approved.
After the report edits, final static verification used the combined Ruff target
`apps/api scripts db/migrations docs/api/update_p3_014_contract.py`: all 143 files
were formatted and lint passed. Strict mypy passed all 57 source files; check_repo.py
passed the frozen baseline/task conventions. Final Git checks verified exactly 20
authorized files, no staged contents, unchanged branch/HEAD, matching hashes for all
19 non-report deliverables and no whitespace errors.
This review performed no staging/index mutation, commit, push, PR, merge, GitHub
publishing, IAM modification, AWS request, CDK bootstrap, deployment, real participant
data access, outbound message or live payment.
