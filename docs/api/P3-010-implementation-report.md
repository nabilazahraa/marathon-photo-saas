# P3-010 implementation report

Date: 21 November 2026 (Asia/Karachi). Local implementation candidate.

Status: **local implementation and verification complete; release/activation gates remain outstanding**.
The original source blockers have been addressed under the explicit continuation
scope authorization. AWS scheduling deployment has a separate, exact foundation
blocker documented below. No independent approval or production readiness is claimed.

## Workspace and authorization

Repository: `nabilazahraa/marathon-photo-saas`.
Worktree: `E:\marathon\marathon_photo_app_p3_010`.
Branch: `task/P3-010-upload-cleanup`.
Unchanged original base/HEAD: `855f638233c61df39eab683260b3f2890bf529a7`.

Shaheer Tariq explicitly authorized LOCAL source changes in the continuation request:
0013 SQL/Alembic files, db/tests/, database.py and the two specified dev-stack files,
in addition to P3-010.yaml's original allowed paths. The existing 18 changed files
are preserved and extended. All 30 changed/new source files are listed below.
AGENTS.md, tasks/P3-010.yaml, migrations 0001-0012, frozen v0.2 and six frozen suites,
bootstrap foundation, dependency manifests/locks, other branches/worktrees and
unrelated code remain unchanged. The task YAML itself is not an authorized edit.
Local scope authorization is not independent schema/security approval or AWS approval.

No commits, pushes, PRs, merges, deployments, CDK bootstrap, Lambda activation, live
AWS API calls, production data or outgoing messages were made. Provider tests use
synthetic data/stubs and a fail-closed botocore HTTP guard. No agent delegation was
used and this implementing session cannot approve its own work.

## Implemented lifecycle and cleanup

- Explicit, authenticated uploader-owned sealing: uploading -> processing ->
  completed/failed. Missing/pending validation and queued/running downstream work
  delay terminal status. Partial, rejected, expired, aborted and dead-letter work
  fails after settling; accepted photographs and usage are preserved. Duplicate-only
  batches can complete with zero new originals; empty sealed batches fail.
- Immediate API reconciliation plus unattended scoped batch reconciliation through
  migration 0013's indexed due-work function. Unsealed batches have a 24-hour grace
  and cannot auto-seal while any live session remains. No organizer poll is required
  once the trusted recovery schedule/invocation is activated for that event.
- original_count retains the unchanged 0011 atomic accepted-original trigger. No
  attempted, rejected, duplicate or expired receipt increments it. Cleanup does not
  rewrite accepted accounting.
- Atomic durable abandoned/rejected cleanup intents, including one-time upgrade
  backfill of existing terminal receipts. Bounded expiry discovery and SKIP LOCKED
  claims use the existing tenant transaction and trusted recovery architecture.
- A committed 180-second lease/token fences each attempt. Provider failures persist
  fixed error codes and bounded exponential backoff; five failures exhaust a phase.
  Process interruption leaves retryable durable work. Scoped explicit recovery resets
  exhausted jobs; no automatic infinite retry or exception/object-key logging is used.
- Abandoned multipart abort is confirmed with one bounded ListParts page. A durable
  abort acknowledgement clears its handle and schedules a distinct object phase at
  least 15 minutes later, enforced by SQL. This covers completed objects left by lost
  provider completion/database acknowledgements. Rejected objects use the object
  phase directly. Missing objects are already clean; repeated completed deliveries
  perform no provider work.
- Object deletion is metadata-only HEAD plus exact-ETag IfMatch DeleteObject. There
  is no unconditional fallback, original age-based expiration, bucket listing, broad
  part enumeration or byte download for housekeeping. Ambiguous delete/DB outcomes
  retain a durable retry intent. Protected referenced objects retain all their bytes;
  known abandoned multipart handles are still aborted without touching the object.
- Existing duplicate durable lease/outbox cleanup and recovery remain. Its reference
  check and the preserved legacy operator rejected sweep now share 0013's scoped
  boolean-only global reference safety lookup.

## Migration 0013 and database security decisions

`upload_cleanup_jobs` has tenant/event/session identity, reason, pending/running/
completed/protected/dead_letter status, committed attempts, next due time, lease token/
expiry, abort acknowledgement, fixed failure code and completion time. It FORCEs
RLS and exposes no direct service-role table privileges. It has no participant data,
object bytes, client-supplied key or provider handle columns. FK identity resolves
those only from the persisted upload receipt.

A separate FORCE-RLS upload_batch_cleanup_state table stores batch deadlines; the
core API/ORM batch shape is unchanged. Partial/covering indexes support tenant/event
expiry, cleanup due work and batch due work.
Additional key/batch indexes make reference protection and batch joins efficient.
Runtime work has an explicit page limit (default 25, max 100), an invocation budget
and bounded provider calls. Exhausted interrupted leases retire in bounded pages
without blocking new claims. Migration backfill itself is a one-time transactional
operation; production DDL/backfill timing and locking require migration review.

A separate NOLOGIN, non-BYPASSRLS authority owns only the new fixed-search-path
SECURITY DEFINER functions. It has no service memberships, protected-table ownership, schema CREATE or
participant access. DELETE is restricted to its internal reconciliation-state table;
service roles receive no direct table privileges. WorkerDatabase startup verifies its attributes,
memberships, function owners/ACLs/search paths, enabled triggers, protected tables'
FORCE RLS and column restrictions. Existing verified LOGIN/group isolation and the
0011 rejection of direct session/batch writes/provider-handle reads remain intact.

The callable interface is prepare_upload_cleanup, claim_upload_cleanup,
lock_upload_cleanup, finish_upload_cleanup, retry_upload_cleanup and
upload_original_referenced. Each resolves the transaction tenant and applies an
explicit event/receipt/job predicate. No PUBLIC execution or HTTP cleanup endpoint
exists. No invocation supplies an object key or provider handle.

The internal authority has a deliberate photos SELECT policy plus five specific
columns only: id, organization_id, event_id, upload_batch_id, original_object_key.
This narrowly supports a boolean reference lookup even for malformed pre-existing
cross-tenant references. Ordinary worker/API roles retain tenant RLS and cannot
assume this authority or enumerate another tenant through these functions. Every
call first resolves the caller's own scoped terminal receipt. The policy, column
allowlist and function boundary are startup-verified and regression-tested. This
security decision requires independent review; it is not an approval by this session.

The shared original-reference advisory lock serializes every photo insertion/key
change against cleanup. Expired/aborted session identity is immutable and acts as a
permanent tombstone, alongside the preserved validation tombstones. The guard checks
all events in a tenant, restores tenant context, and prevents new originals-prefix
references to another tenant's key. Existing malformed references are retained by
the global boolean safety check. Reference/deletion guards fail closed outside READ COMMITTED, and worker startup
checks default/current isolation. Real restricted-LOGIN regressions exercise both
REPEATABLE READ and SERIALIZABLE to prevent stale reference snapshots after lock
waits. Locks remain held through conditional deletion and acknowledgement; tombstones continue protecting a key after interrupted transactions.

## IAM, scheduling and exact activation blocker

The designated worker role gains only s3:AbortMultipartUpload and
s3:ListMultipartUploadParts on the approved originals bucket's originals/* prefix.
Original GetObject and conditional-only DeleteObject are preserved. There is no
ListBucket, wildcard S3 action, DeleteObjectVersion, public access, new administrator
privilege or runtime-boundary widening. Existing separate secrets remain separate.

A separate 180-second cleanup Lambda, a five-minute EventBridge rule and a cleanup
error alarm are defined in the authorized dev-stack source. The rule is DISABLED
and the cleanup function has reserved concurrency zero, including when enableWorker
activates processing. Trusted event/organization scope is supplied through explicit
parameters, defaulting to unusable zero UUIDs. Targets have bounded retries/age and
a DLQ. Each event needs an approved configured scope; there is no tenant enumeration.

**Exact out-of-scope AWS activation/deployment blocker:** the existing
infra/lib/bootstrap-plan.ts deployment foundation permits Lambda infrastructure
operations only for marathon-photo-dev-worker. It does not permit the new
marathon-photo-dev-upload-cleanup function, EventBridge rule/target management, or
Lambda AddPermission/RemovePermission for its scheduled target. Deploying this
candidate using that unchanged execution plan will be denied. Under separate path
authorization and review, that file and infra/test/bootstrap-plan.test.ts need:
scoped existing Lambda lifecycle/concurrency/tag actions for the cleanup ARN;
AddPermission/RemovePermission for that ARN; scoped EventBridge rule lifecycle,
target and tag actions for the cleanup rule; corresponding generated execution-
boundary and least-privilege assertions. No foundation file was changed or bypassed.
The runtime S3 boundary already permits both multipart actions and needs no widening.

This does not block local source/tests/synthesis or trusted local invocation with
stubs. It blocks AWS rollout of the disabled scheduling candidate using the current
foundation. AWS deployment/activation was explicitly excluded from this request.
The candidate is not described as deployable or live verified.

## Exact changed-file inventory

| File | Implementation/change |
|---|---|
| apps/api/src/marathon_api/database.py | Verify the 0013 authority, function ACLs/owners/search paths, policy, column restrictions, FORCE RLS and triggers at worker startup; preserve direct session/batch restrictions. |
| apps/api/src/marathon_api/routers/uploads.py | Photographer-owned batch sealing; immediate reconciliation; bounded logical expiry and opportunistic multipart abort acknowledgement. |
| apps/api/src/marathon_api/storage.py | Idempotent abort plus bounded ListParts confirmation and safe missing-upload mapping. |
| apps/api/src/marathon_api/worker/cleanup.py | Preserve bounded operator rejected sweep; use shared boolean reference protection. |
| apps/api/src/marathon_api/worker/originals.py | Scoped metadata-only ETag lookup with sanitized provider errors and conditional deletion. |
| apps/api/src/marathon_api/worker/pipeline.py | Require cleanup startup verification; protect duplicate objects through the new scoped reference lookup. |
| apps/api/src/marathon_api/worker/reconcile.py | Trusted durable cleanup recovery/CLI and scheduled handler; independent publication and legacy sweep recovery remain. |
| apps/api/src/marathon_api/worker/upload_cleanup.py | Durable claim/lease/ack worker; abort/quiesce/object phases, fenced retries, bounded S3 adapters and invocation budgets. |
| apps/api/tests/test_contract_v0_4.py | Current live-route inventory targets additive v0.8; historical contracts remain. |
| apps/api/tests/test_original_store.py | Metadata-only ETag/provider-error regressions. |
| apps/api/tests/test_storage.py | Missing multipart and in-flight-part confirmation regressions. |
| apps/api/tests/test_tenant_matrix.py | Include sealing in exhaustive cross-tenant/photographer attack and no-side-effect tests. |
| apps/api/tests/test_upload_cleanup.py | Lifecycle, rejection/duplicate/expiry/concurrency/isolation preservation tests; 30,000 receipts test both legacy and durable paging. |
| apps/api/tests/test_upload_cleanup_durable.py | 30 parameterized durable cleanup, lease, provider ambiguity, concurrency, reconciliation, preservation and security-drift regressions. |
| apps/api/tests/test_upload_cleanup_migration.py | Actual 0012-to-0013 upgrade, terminal-receipt backfill, injected late-failure rollback and Alembic head replay. |
| apps/api/tests/test_upload_contract.py | Ten live upload routes with historical contract checks retained. |
| apps/api/tests/test_upload_workflow.py | Retain existing abort/expiry tests with ListParts confirmation stubs. |
| db/migrations/0013_upload_cleanup.sql | Forward-only durable cleanup intents, narrow authority/functions, lease/retry/ack state, due/reference indexes, tombstone coordination and unattended batch reconciliation. |
| db/migrations/versions/0013_upload_cleanup.py | Register forward-only revision 0013 after 0012; refuse downgrade. |
| db/tests/120_bib_matching.sql | Accept 0012 or 0013 head; retain matching schema/RLS/privilege checks. |
| db/tests/130_upload_cleanup.sql | 0013 function grants/owners/search paths, FORCE RLS, missing-context denial and direct-write/participant-privacy restrictions. |
| db/tests/70_staff_onboarding.sql | Add 0013 to the existing migration-head allowlist; preserve all security assertions. |
| db/tests/80_mutation_identity_guard.sql | Add 0013 to the existing migration-head allowlist; preserve all security assertions. |
| docs/api/P3-010-implementation-report.md | This exact scope, behavior, evidence and limitations record. |
| docs/api/marathon_photo_openapi_v0_8.yaml | Additive current upload lifecycle contract. |
| docs/api/p3-010-runtime.md | Runtime/operations/security, bounded recovery and separate AWS activation requirements. |
| docs/api/update_p3_006_contract.py | Keep historical v0.5 generation unchanged when the live router gains sealing. |
| docs/api/update_p3_010_contract.py | Generate additive v0.8 sealing contract. |
| infra/lib/dev-stack.ts | Original-prefix-only worker Abort/ListParts grants; separate disabled cleanup Lambda/rule, explicit scope and cleanup alarm; preserve conditional delete/boundaries. |
| infra/test/dev-stack.test.ts | Least-privilege IAM, disabled cleanup schedule/function even when processing is enabled, scoped input and alarm assertions. |

## Verification results

| Check | Continuation result |
|---|---|
| Complete API/PostgreSQL; six frozen suites; numbered suites through 0013 | 1302 passed, 3 skipped, 54 warnings, 72 subtests passed in 1201.82s (0:20:01); all six frozen and 13 numbered SQL suites passed |
| Separate P3-003 worker security suite | 61 passed in 17.63s at migration head 0013 |
| Focused upload/storage/cleanup | 237 passed, 2 skipped, 1066 deselected, 1 warning in 194.04s (0:03:14) |
| Final durable cleanup, strict core mapping and migration rollback/replay | 32 passed, 1273 deselected, 1 warning in 46.26s |
| Infrastructure assertions | 22 passed (including bootstrap assertions); TypeScript build passed |
| Offline CDK synthesis | Passed with --no-lookups; no deployment or SDK call |
| Ruff formatting/lint | Passed, 124 files formatted |
| Strict mypy | Passed, 54 source files |
| Repository/frozen-schema integrity | Passed; final scope/hash verification passed; no historical migration/frozen artifact changes |
| Python dependency audit | No known vulnerabilities; editable local app skipped |
| Web lockfile audit | Zero vulnerabilities |
| Infrastructure lockfile audit | Existing 2 moderate affected packages (aws-cdk-lib/minimatch), GHSA-g3hv-75wg-m249; zero high/critical; manifests/locks unchanged |
| Historical secret scan | Gitleaks 8.30.1, 58 non-merge commits scanned across reachable refs, 3.91 MB, zero findings; explicit empty fingerprint ignore file, redacted output |
| Changed/current-source secret scans | Gitleaks 8.30.1: changed source 0 findings; full source 1 unchanged historical OpenAPI content-digest finding at P2-014-qa-snapshot-2026-11-19.json:26, recomputed from original CRLF OpenAPI bytes at 39ce3ef. No suppression changed; final scans include this completed report |
| Live AWS/provider/IAM tests | Not run; explicitly unauthorized, provider HTTP blocked |

The full harness uses the locked Python interpreter for scripts/db.py test, followed
by python -m pytest -q db/tests/test_worker_event_controls.py. All data-access tests
use actual PostgreSQL 17 and restricted LOGINs, never SQLite/mocked SQL results.
An owned isolated SCRAM-authenticated loopback cluster and exclusively disposable
marathon_photo_test_* databases are used. The runner blocks botocore HTTP and disables
live S3/Rekognition probes. Credentials are generated privately, never printed, and
removed after use. The final full/security and focused runners each verified no remaining disposable
databases/generated LOGINs before stopping their owned cluster. Verification artifacts are ignored files under
apps/api/tests/.storage/p3-010-verification/, not source changes.

The continuation-source-manifest.json captures 28 changed source files before the
final complete regression; only this report and runtime prose are excluded. Final hashes
match it. An initial full run caught a core schema/ORM mismatch after 450 passing tests. The
deadline was moved into separate internal state without weakening the mapping test;
focused verification also corrected a PL/pgSQL record/alias collision. Both were
resolved before the final full run. A further concurrency audit added fail-closed
snapshot-isolation guards and regressions; final verification uses that source. The original 18 files were preserved; no reset/discard
or replacement of the implementation was performed. Existing verification before
the continuation is historical evidence only; the results above apply to 0013.

Coverage includes successful/partial/duplicate-only/empty batches; rejected and
duplicate objects; expired and aborted multipart sessions; in-flight part confirmation;
completed objects with lost acknowledgements; provider failures/timeouts; ambiguous
deletes; repeated deliveries; interrupted and exhausted leases; token fencing; expiry
versus completion; accepted/reference preservation within/across events and for
malformed cross-tenant legacy references; tenant/event denial and startup privilege/
RLS/trigger drift; unattended reconciliation; actual 30,000-receipt page bounds; and
0012-to-0013 upgrade, injected version-stamp failure rollback, backfill and head replay.

## Remaining limitations and release requirements

- Local implementation verification is not independent schema/security review,
  independent QA, hosted CI, exact-head human approval or phase completion. Those
  remain outstanding. There is no new commit/head to approve; HEAD is the base.
- AWS activation requires the separately authorized deployment-foundation changes
  above, applicable owner retention_deletion/production_aws decisions, a reviewed
  migration/bootstrap, correctly packaged worker/CA bundle and explicit event scopes.
  The disabled rule/concurrency must only change after separate activation approval.
- Live AWS S3/IAM, SDK timeout/latency, deployment permissions, scheduling delivery,
  operational alerts and throughput are unverified. No production scale/SLA is claimed.
  Provider requests already in flight can exceed the between-item budget; leases,
  tombstones and retries recover interruption. Scope provisioning remains explicit.
- Unknown multipart handles never durably acknowledged after initiation rely on the
  pre-existing bucket one-day multipart-abort lifecycle. No broad listing is added.
  Objects with a persisted session are covered, including lost completion acknowledgements.
  Unattributable objects without a persisted receipt need a separate reviewed inventory/
  retention process; ownership is never inferred from age. Referenced protected objects
  and validation dead-letter objects remain for operator/retention review.
- Exhausted cleanup requires explicit scoped recovery; protected objects are not
  automatically deleted after later reference removal. Normal attempts are capped at
  five per phase. The original legacy rejected sweep is preserved for operators but
  scheduled cleanup uses durable acknowledgements/backoff instead.
- Existing Windows symlink and disabled live-probe skips must be reported accurately;
  Linux hosted CI should exercise symlink protection. Existing framework/migration
  deprecation warnings and unchanged moderate infrastructure advisory remain.

Detailed runtime and invocation semantics: p3-010-runtime.md. No task/release gate
is marked approved or complete by this report.
