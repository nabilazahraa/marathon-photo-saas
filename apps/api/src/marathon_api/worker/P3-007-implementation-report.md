# P3-007 validation and acceptance implementation report

Implementation for Shaheer Tariq, 20 November 2026.

The upload-to-validation workflow is implemented and verified locally, including
the API integration authorized in the scope amendment. P3-007 is ready for
independent review; it is **not release-approved or deployed**, and Phase 3 is not
claimed complete. The previous report's missing API/database/worker integration
has been implemented. Actual preview generation and bib OCR remain P3-008/P3-009.

## Workspace, authority and preservation

- Existing isolated worktree: `E:\marathon\marathon_photo_app_p3_007`.
- Branch: `task/P3-007-validation-acceptance`.
- Exact implementation and PR review base: `c580770e9afffeebae467fbf2f1c0912b957b717`.
- The earlier worker primitives/tests were preserved and extended. The previous
  report and initial file hashes are retained under ignored local verification
  artifacts. Changes follow the owner's explicit bounded amendment recorded in
  `tasks/P3-007.yaml`; the amendment grants implementation scope, no review approval.
- AGENTS.md, task, prior report, SRS/schema decisions, frozen schema, migration
  0010, P3-003 through P3-006, upload/worker contracts and IAM were reviewed.
- Frozen Phase 2 schema and original six SQL suites remain byte-identical.
  Existing tests remain. Two migration-suite head assertions now permit 0011;
  the prior negative grant assertion now checks the new column-limited receipt grant
  while retaining denial of provider-handle reads and batch writes. Historical
  v0.5 OpenAPI output and Python/infra manifests and lockfiles are unchanged.
- At the implementation-verification checkpoint, no commit, push or PR had been
  made. The owner subsequently authorized a task commit, normal push and draft PR
  against P3-006, with hosted CI results recorded on the PR. No AWS bootstrap,
  deployment or live AWS image processing is authorized. Other feature-branch heads
  were unchanged. Tests use generated images, synthetic
  `.invalid` identities and disposable loopback PostgreSQL databases. SDK HTTP is
  blocked in the database test wrappers. Development/production data was not used.

## Features implemented

1. **Durable completion integration.** Existing Cognito/staff, photographer event
   assignment, upload-window, batch ownership, expiry and multipart recovery checks
   remain. The completed receipt, canonical validation job and publication intent
   commit atomically. SQS submission happens afterward. Completion replay and
   authorized session GET can repair missed publication without recreating work.
2. **Persisted results.** Migration 0011 adds nullable source filename, validation
   receipt state, fixed outcomes, photo/checksum/ETag references, bounded attempts,
   due times and fenced leases; separate durable cleanup and publication state.
   Composite FKs, uniqueness, FORCE RLS and column grants bind identities/scope.
   Historical filenames remain null; historical completed receipts get a job on
   authorized completion replay. There is no implicit historical backfill.
3. **Actual worker wiring.** Lambda constructs PipelineWorker using worker-only
   credentials and scoped original storage. Existing normal-processing, partial
   batch failure, queue-ARN, visibility/backoff and DLQ behavior remain available.
   Messages carry organization_id/event_id/job_id only. Persisted scope resolves
   receipt/key/attribution; a message never supplies them as authority.
4. **Byte validation and metadata.** Fully verify and decode JPEG data, reject
   unsupported/corrupt/truncated images, calculate server SHA-256 and byte count,
   persist dimensions and optional EXIF capture time, source filename, upload batch
   and photographer membership attribution. Bounds: 50 MiB compressed, 80 million
   pixels. Explicit EXIF offsets win; otherwise use event timezone, omitting invalid,
   ambiguous/nonexistent times. Original bytes are unchanged; other EXIF/GPS is not
   persisted. Image limits/time semantics still need independent review.
5. **Atomic acceptance/deduplication.** Unique photos start hidden/processing pending.
   One transaction writes exactly one accepted_original ledger event and canonical
   preview/bib_ocr jobs plus their publication intents and terminal validation result.
   A trigger increments batch original_count once. PostgreSQL unique constraints
   arbitrate concurrent/repeated acceptance. Same-event duplicates create no photo,
   usage entry or downstream jobs. Other tenants/events accept identical bytes
   independently. Duplicate canonical photo IDs are hidden from API responses.
6. **Safe cleanup.** Duplicate outcome and cleanup intent commit before deletion.
   Cleanup uses its own bounded claim, shared photo-reference advisory lock, reference
   check and concrete observed-ETag conditional deletion. All photo insert/key-update
   writers take that same lock. Changed objects are preserved. Failed/interrupted
   cleanup retries without decoding/rereading; already-missing objects are clean.
   Permanent invalid-image objects are retained for existing retention policy.
7. **Bounded recovery.** Validation, cleanup and publication have independent leases,
   backoff and at-most-five attempts. Failed DB writes roll back every acceptance
   artifact. Crashes after claims/sends/deletes recover from persisted state.
   Terminal accepted state survives stale messages, DLQ replay, revocation and
   downstream send failures. Publication recovery sends pending/expired intents and
   replays unfinished successfully sent work after 15 minutes without resetting
   budgets. Exhaustion remains inspectable for reviewed operator intervention.
8. **Authorization and startup.** A restricted NOLOGIN authority owns hardened
   scope-lock/trigger functions. Claim and result application recheck/lock active
   user, org, photographer membership/assignment and completed receipt, in API lock
   order. Worker cannot read provider multipart handles or identity/assignment tables
   directly, write receipts/batches, or forge validation identities. Startup verifies
   principals, grants, FORCE RLS, function ownership/search paths/ACL and triggers.
   Missing tenant context denies access. Terminal replay does not repeat mutable work.
9. **API/IAM documentation.** Additive v0.6 contract exposes pending, accepted,
   rejected, duplicate and failed results, fixed error codes and batch outcome counts.
   Batch remains uploadable; its first accepted photo does not close it. Narrow IAM
   code permits worker SendMessage only to the processing queue and conditional
   DeleteObject only under originals/*, with a matching permissions boundary ceiling.
   It adds no unconditional deletion or DeleteObjectVersion. Worker runtime queue,
   DB TLS and bucket configuration are wired; the disabled Lambda stays disabled.

See `docs/database/p3-007-validation-acceptance.md` for schema/lock/grant details and
`docs/api/p3-007-runtime.md` for the operational contract and recovery commands.

## Verification results

These are implementing-session checks. Running the existing security suite does
not make this session an independent reviewer or independent QA.

| Check | Result |
| --- | --- |
| Full API/PostgreSQL | 1049 passed, 2 skipped, 44 warnings, 72 subtests passed in 853.82s (0:14:13) |
| Separate existing P3-003 security suite | 61 passed in 19.18s |
| Focused integrated validation/acceptance/migration/contract selection | 108 passed, 943 deselected, 8 warnings in 60.75s (0:01:00) |
| Additional startup security drift + validation contract | 9 passed, 1050 deselected, 1 warning in 3.79s; eight new negative cases plus one contract test |
| Publication concurrency follow-up | 117 passed, 943 deselected, 8 warnings in 62.45s (0:01:02); 61 passed in 18.34s |
| Frozen/migration SQL | All six original SQL suites and eleven migration SQL suites pass |
| Infrastructure | 21 tests pass, TypeScript build passes; synth assertions only, no deployment |
| Ruff formatting/lint | 106 Python files formatted; lint passes, including both changed contract generators |
| Strict mypy | 46 source files pass |
| Repository/source integrity | Frozen hashes, amended paths, exact base/branch, unchanged branch heads, source hashes and whitespace pass; no staged files |
| Locked environment | uv sync --locked passes; Python/infra manifests and locks unchanged |
| Python dependency audit | No known vulnerabilities; only editable local project skipped |
| npm dependency audit | Findings: two moderate package entries for one existing advisory; unresolved, not a clean audit |
| Secrets | Changed source: 0; 54-commit history: 0; full source: one verified unchanged historical digest finding |
| Resource cleanup | Both disposable clusters stopped; all disposable test DBs/generated LOGINs removed |

The two skips are the opt-in live S3 probe and a filesystem symlink test unavailable to this Windows user. Existing FastAPI/Starlette and Alembic deprecation warnings remain. The complete full wrapper exits 0; the eight additional negative cases also pass in their own clean wrapper.


The full wrapper runs `scripts/db.py test`: frozen schema and all six original SQL
suites, numbered Alembic upgrade and eleven migration SQL suites, API/worker and
contract tests on real PostgreSQL and restricted runtime LOGINs. A separate
P3-003 worker security suite also runs. It verifies disposable DB/LOGIN cleanup
and stops its loopback cluster. No SQLite or mocked database query results are used.
The additional eight negative startup cases were added after the long full run
collected tests and executed in a separate real-PostgreSQL focused run; all final
API cases have therefore been exercised, without labeling those eight as part of
the earlier full-run count.

Focused coverage includes completion-to-queue-to-worker, all byte rejection types,
exact usage/job/batch counts, tenant/event and photographer isolation, five authority
revocations plus revocation during reads, terminal replay after withdrawal,
concurrent completion/same-receipt validation/different duplicate objects, read and
queue failure, bounded exhaustion, stale/expired leases, full transaction rollback,
completion ETag pinning, replaced objects, cleanup failure and crash after delete,
lost publication acknowledgement and accepted-photo preservation. Security drift
cases cover excessive receipt/validation/publication grants, missing FORCE RLS,
unsafe function search path/PUBLIC execution and disabled protection trigger.
Populated upgrade, replay and deliberately late Alembic stamp failure verify
migration data preservation and transactional DDL/grant rollback.

The npm audit reports two moderate package entries representing the same existing
transitive advisory: `aws-cdk-lib` 2.277.0 -> bundled `minimatch`,
[GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249), globparts
amplification denial of service. Manifests/lockfile match P3-006 exactly. The audit
suggests an unrelated CDK downgrade to 2.239.0; no force-fix, downgrade, suppression
or out-of-scope dependency changes were made. This remains unresolved and needs a
separately reviewed dependency remedy before the chosen release policy is satisfied.

Gitleaks full-source scan exits 1 for one unchanged historical QA snapshot digest,
`docs/api/P2-014-qa-snapshot-2026-11-19.json:26`; its bytes match the exact base.
Changed-source scanning has zero findings, and history scanning has zero findings
across 54 commits. No suppression or allowlist was added. The baseline comparison
script verifies that there are no additional full-source findings.

Local verification evidence is under ignored `.storage/p3-007-integration/`:
full-final logs/results and cleanup, focused-5, security-drift, static-results.json,
infra-tests-final.log, Python/npm audits, redacted source/history scans and source
hash/inventory audits. These local artifacts are not committed release evidence.

## Publication concurrency regression

The initial hosted run of candidate b7f085c exposed an invalid immediate-acknowledgement
assertion in the new concurrent-delivery test. Concurrent terminal deliveries can each
encounter the other's live publication lease and both return retry, while the canonical
photo, usage and jobs have already committed correctly. The test now asserts durable
acceptance, exact output counts and successful replay. A synchronized regression forces
both leases to overlap, requires both retries and verifies eventual completion without
another image read or duplicate send. Runtime and SQL are unchanged by this follow-up.
The focused run above includes this regression; final exact-head hosted results are
recorded on the draft PR. No failed run is counted as a passing verification.

## Exact changed-file inventory

37 files: 15 tracked files modified and 22 new files (including the prior worker additions).

| File | Purpose |
| --- | --- |
| `apps/api/src/marathon_api/context.py` | Injectable queue in application context |
| `apps/api/src/marathon_api/database.py` | Restricted validation startup verification |
| `apps/api/src/marathon_api/models.py` | Nullable source filename on upload receipt |
| `apps/api/src/marathon_api/routers/uploads.py` | Durable completion publication and authorized result views |
| `apps/api/src/marathon_api/schemas.py` | Source filename and additive fixed validation outcomes/counts |
| `apps/api/src/marathon_api/settings.py` | API queue and worker original-storage configuration |
| `apps/api/src/marathon_api/worker/P3-007-implementation-report.md` | This completion evidence and handoff |
| `apps/api/src/marathon_api/worker/acceptance.py` | Atomic photo/ledger/downstream job primitive; preserved and documented |
| `apps/api/src/marathon_api/worker/dispatch.py` | Preserved publication helper and legacy event recovery |
| `apps/api/src/marathon_api/worker/index.py` | Export trusted recovery entrypoint |
| `apps/api/src/marathon_api/worker/lambda_handler.py` | Actual PipelineWorker wiring and strict recovery envelope |
| `apps/api/src/marathon_api/worker/originals.py` | Bounded scoped reads, ETag pinning and conditional deletion |
| `apps/api/src/marathon_api/worker/pipeline.py` | Leased validation, acceptance, duplicate cleanup and DLQ integration |
| `apps/api/src/marathon_api/worker/publication.py` | Transactional intent and fenced bounded queue publication/recovery |
| `apps/api/src/marathon_api/worker/reconcile.py` | Trusted event-scoped recovery Lambda/CLI entrypoint |
| `apps/api/src/marathon_api/worker/validation.py` | Preserved JPEG decode, checksum, dimensions and EXIF validator |
| `apps/api/tests/test_migration_0011.py` | Populated upgrade/replay and late migration rollback |
| `apps/api/tests/test_original_acceptance.py` | Preserved real-PostgreSQL primitives, concurrency, grants and recovery |
| `apps/api/tests/test_original_store.py` | Preserved scoped S3/stream/delete/privacy tests |
| `apps/api/tests/test_original_validation.py` | Preserved image format/corruption/limits/EXIF tests |
| `apps/api/tests/test_validation_contract.py` | Live-model v0.6 contract and fixed public outcomes |
| `apps/api/tests/test_validation_pipeline.py` | Full completion/queue/worker/ledger/cleanup recovery workflow |
| `apps/api/tests/test_validation_security.py` | Eight negative startup drift cases on real PostgreSQL |
| `db/migrations/0011_photo_validation.sql` | New validation/outbox persistence, RLS, grants and guards |
| `db/migrations/versions/0011_photo_validation.py` | Numbered Alembic 0011 revision |
| `db/tests/110_photo_validation.sql` | SQL privilege and missing-tenant denial assertions |
| `db/tests/70_staff_onboarding.sql` | Preserved suite; expected migration head permits 0011 |
| `db/tests/80_mutation_identity_guard.sql` | Preserved suite; expected migration head permits 0011 |
| `docs/api/marathon_photo_openapi_v0_6.yaml` | Additive upload validation contract |
| `docs/api/p3-007-runtime.md` | API outcomes, worker behavior, configuration and recovery operations |
| `docs/api/update_p3_006_contract.py` | Keep historical v0.5 output stable with additive live models |
| `docs/api/update_p3_007_contract.py` | Generate current v0.6 live-model contract |
| `docs/database/p3-007-validation-acceptance.md` | Database and security/locking review notes |
| `infra/lib/bootstrap-plan.ts` | Conditional original-delete permissions-boundary ceiling |
| `infra/lib/dev-stack.ts` | Resource-scoped worker permissions and runtime configuration |
| `infra/test/dev-stack.test.ts` | Preserved policy assertions plus conditional deletion/publication checks |
| `tasks/P3-007.yaml` | Owner scope amendment, local evidence and unapproved review gates |


## Integration limitations and remaining work

The previously missing completion/API/database/worker integration is implemented
and locally tested. Production activation still requires the following work:

- Independent security/schema review of 0011, authority/trigger grants and lock
  ordering, image bounds, cleanup and outbox recovery; independent full QA.
  schema_or_security_invariant, hosted CI and final exact-head human approval remain
  outstanding at the implementation checkpoint. Hosted CI results are recorded on
  the draft PR; final human approval must reference its exact published head SHA.
- Resolve/review the existing npm advisory through separate dependency work. The
  Python audit is clean, but the repository's complete dependency audit is not.
- After review and authorization, package the Python 3.13 ARM64 worker with locked
  compatible dependencies, index entrypoint and CA bundle at the configured path.
  Apply 0011 with the established migration/bootstrap principal; provision/use the
  separate restricted worker LOGIN. Configure the API's worker queue URL and normal
  scoped AWS identity, worker secret/DB/TLS, originals bucket and queue/DLQ settings.
  Missing API queue configuration preserves intent but cannot dispatch immediately.
- Configure trusted scheduled/operator recovery for explicit org/event scopes, page
  cursors and repeat sweeps. Both CLI and the actual Lambda handler support recovery;
  no tenant-enumerating scheduler or new AWS recovery resources were created. Grant
  invocation to a trusted caller only and monitor durable dead-letter states/DLQ.
  Exhausted budgets and object replacement/protection need reviewed operator action.
- P3-008/P3-009 must install real preview/OCR processors. This task verifies durable
  job creation and publication; it does not claim generated previews or OCR output.
- Existing batch-complete placeholder, UI consumption of new result fields and
  historical receipt backfill are outside this bounded change. No automatic batch
  sealing, retention purge, biometric matching or new participant session route.
- Obtain separately recorded production_aws approval before bootstrap or deployment,
  then follow deployment, IAM, live-provider and performance verification procedures.
  Live S3 was not exercised; all storage behavior here used credential-free SDK stubs.

Recommended next action: keep the published PR draft for independent security/schema
review and QA of the candidate, migration and evidence. Address findings and the
existing dependency advisory. Hosted CI and exact-head human approval are required
before release. Do not activate the disabled worker
until recovery/configuration and downstream processor prerequisites are satisfied.

## Reproducing checks

From the root with locked API environment and the README disposable database setup:

```powershell
uv sync --locked --project apps/api
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
uv run --project apps/api python scripts/check_repo.py
uv run --project apps/api python scripts/db.py test
uv run --project apps/api python -m pytest -q db/tests/test_worker_event_controls.py
uv run --project apps/api pip-audit --skip-editable
npm test --prefix infra
npm audit --prefix infra
```

The local full wrapper uses a fresh cluster on 127.0.0.1:57638, disables SDK HTTP,
clears inherited AWS/Marathon config, refuses to reuse its data directory and retains
no password file. A repeat requires a fresh artifact/data directory. The scoped
negative startup wrapper used 127.0.0.1:57637 and stopped/cleaned its cluster too.
The new/modified contract generators also pass Ruff checks.
