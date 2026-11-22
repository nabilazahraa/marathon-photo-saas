# P3-005 implementation and verification

Task: queue adapter and worker runtime with retries, leases and dead-letter handling.
Implementation date: 20 November 2026. Owner: Shaheer Tariq.
Worktree: `E:\marathon\marathon_photo_app_p3_005`.
Branch: `task/P3-005-processing-worker`.
Base: `c70491a92fc8a586c637075191ce5953b3bd2096` (P3-003).

The project owner authorized committing, pushing and opening a draft stacked PR on
20 November 2026. The review branch targets `task/P3-003-worker-database` and depends
on [P3-003 PR #14](https://github.com/nabilazahraa/marathon-photo-saas/pull/14), which in
turn depends on [P3-002 PR #13](https://github.com/nabilazahraa/marathon-photo-saas/pull/13).
Both parents are unmerged at publication preparation. Do not merge this task ahead of
its parents; retarget and reverify if the base changes. Exact published head, PR URL
and hosted CI results are recorded on the draft PR.

Independent security review, independent QA, `schema_or_security_invariant` and
exact-head human approval remain outstanding. This implementing session supplies no
independent approval. Parent PR #13's unresolved security/deployment gates remain in force.

P3-002, P3-003, P3-004, migrations and the frozen schema
are unchanged. `tasks/P3-005.yaml` is intentionally unchanged because `tasks/` is
outside its allowed paths; this document records implementation and remaining evidence.
No AWS resources, outbound participant messages, real data or live processing are authorized or
created here. The Lambda/event source remain disabled.

## Runtime contract

- `worker/contracts.py`: strict identifier-only message with `organization_id`,
  `event_id`, `job_id`; unknown fields are rejected. Job metadata, attempts, version,
  photo and lease identity come from PostgreSQL, never from the queue body.
- `worker/queue.py`: SQS send and visibility operations; SDK errors become fixed
  `queue_unavailable` errors without exception chaining. `LocalQueue` requires explicit
  test configuration and simulates visibility, stale receipts, receive counts and
  native redrive. It is never a deployed fallback.
- `worker/runtime.py`: canonical insert-on-conflict job creation, durable claims,
  capped exponential retries, lease fencing and DLQ reconciliation. No schema changes.
- `worker/lambda_handler.py`: per-record exception isolation and partial-batch responses,
  exact source ARN validation, invocation-budget guard and lazy AWS/database startup.
  Startup failure reports every identifiable record as failed. Malformed batch envelopes
  without unique message IDs raise a fixed error, preserving the entire batch.
- `worker/index.py`: asset-root shim for P3-002's existing `index.handler` contract.
- `settings.py`: separate worker configuration, bounded attempt/lease/backoff values.

`WorkerDatabase` from P3-003 verifies the restricted LOGIN/group, search path, privacy
ACLs and RLS before use. Every claim, completion, failure and DLQ transaction sets
`marathon.organization_id` with `set_config(..., true)` and checks the exact
organization/event/job/photo relationships under RLS. The worker has no organizations
SELECT grant; this implementation does not add one. Staff membership authentication
remains in the API's producer path. Queue-selected scope is not staff authentication.

Claims lock the canonical job row, increment the durable attempt count and commit a
random lease token before processing. Active leases and future `next_attempt_at`
values defer delivery without consuming another database attempt. Expired leases can
be reclaimed on redelivery; a crash at the last attempt is terminal on recovery.
Default lease: 150 seconds; P3-002 Lambda timeout: 120 seconds; queue visibility:
720 seconds. Long-running work must be split or these bounds reviewed together.

The retry budget is the lesser of the row's `max_attempts` and runtime maximum
(default/hard ceiling 5, matching P3-002's redrive policy). Backoff defaults to
5, 10, 20, 40 seconds for the four retries, capped at 300 seconds. No sleeping or
background polling occurs in the API or Lambda. Database time enforces due times;
SQS visibility is a transport hint. Transport receive counts can exhaust earlier than
the database budget, including duplicate or outage deliveries.

A `Processor.prepare(Job)` computes outside the database transaction, then returns a
callable applying its database outputs. The runtime locks/rechecks the same row, lease
owner and expiry; outputs and `completed` commit together. A failed/expired completion
rolls back all output. Exceptions discard the completion connection so even rejected
manual transaction control cannot leak a dirty transaction into the pool. The existing
root-transaction guard rejects callback commit/rollback/savepoint attempts. Only fixed
`ErrorCode` values are stored; event bodies, exceptions, SQL and SDK responses are never
logged or returned by the Lambda boundary.

Idempotency uses the existing unique `(organization_id,event_id,photo_id,job_kind,
processing_version)` constraint and the job completion fence. Concurrent/repeated
creation returns the same job; completed redelivery does not call the processor.
External processor side effects must use `Job.idempotency_key` deterministically;
future processors must use appropriate unique/upsert writes and protect version order.
This runtime cannot make an arbitrary external service transactional.

Biometrics are unconditionally disabled: `face_index` is marked terminal without
starting work, even if a processor is supplied. No face provider integration exists.
Missing preview/OCR processors fail closed with bounded `processor_unavailable`
retries. Real processors belong to P3-008/P3-009 and are not installed by this task.

## Dead-letter behavior

Application exhaustion sets the job to `dead_letter`, clears the lease, stores a fixed
error code and keeps reporting that SQS record as failed. P3-002's native redrive moves
it to the DLQ after its receive budget; the runtime never acknowledges a terminal
source-queue message before redrive and needs no DLQ SendMessage grant.

`dead_letter_handler` is a separate entrypoint for a future, separately reviewed DLQ
consumer/operator integration. It validates the DLQ ARN and tenant/event/job/photo,
marks unfinished queued or expired jobs `dead_letter` with `transport_exhausted`,
respects live leases and preserves completed jobs. It acknowledges reconciled/unknown
DLQ identifiers without running processors. Malformed DLQ bodies remain failed for
operator quarantine; never print their contents. P3-002 currently has no DLQ consumer
mapping or DLQ-consumption IAM grant, and neither is added here. Until that integration
exists, transport-only exhaustion retains the physical message in the DLQ for review;
its database status may remain queued/running. There is no silent redrive or reset of
a terminal job.

## Integration requirements (not executed)

1. Keep the branch based on P3-003; integrate P3-004 independently. Apply approved
   migration 0010 through Alembic and provision a distinct worker LOGIN with exactly
   `marathon_worker_role`. Do not supply migration/API/identity credentials.
2. P3-007 upload completion must authorize the live photographer/event, create/reuse
   the job and commit before `SQSQueue.send`. Use an explicit reconciliation/outbox
   design to recover commit/send gaps. No upload/API route or outbox is added here.
3. Register reviewed preview/OCR processors in `_runtime` before enabling consumption.
   They own P3-004 object access and result semantics. A stopped worker never participates
   in an API request; processing backlog is durable and asynchronous.
4. Package `marathon_api` and its locked production dependencies for Linux ARM64 /
   Python 3.13, including the correct psycopg binary. Copy `worker/index.py` to the
   asset root as `index.py`, satisfying P3-002's `index.handler`. Include the approved
   RDS CA bundle at its configured path. Do not package a Windows virtualenv, `.env`,
   tests, datasets or privileged credentials. No asset is deployed here.
5. Supply `MARATHON_WORKER_QUEUE_URL`, `MARATHON_WORKER_QUEUE_ARN` and, for the separate
   DLQ entrypoint, `MARATHON_WORKER_DLQ_URL`/`MARATHON_WORKER_DLQ_ARN`. These ARN/URL
   settings are not currently passed by P3-002. Its existing `MARATHON_WORKER_SECRET_ARN`
   resolves only the worker username/password/dbname. Supply `MARATHON_WORKER_DB_HOST`
   (and optional port, default 5432) and `MARATHON_WORKER_DB_SSLROOTCERT` pointing to the
   approved RDS CA bundle; secret connections require hostname-verifying TLS.
   A separately supplied `MARATHON_WORKER_DSN` supports existing local/test setup.
   Never log DSNs or enable SDK/SQL statement debug logging in deployed configuration.
6. Independently review any future DLQ consumer's mapping, IAM, retention and quarantine
   behavior. Normal processing uses existing main-queue permissions. Preserve
   `ReportBatchItemFailures`, native redrive and bounded concurrency. The worker does
   not enumerate tenants or scan all jobs; recovery is driven by delivery/redelivery
   and explicit producer/DLQ reconciliation.
7. Complete independent security review/full QA, hosted CI and exact-head human approval.
   Separately recorded owner `production_aws` approval remains required before any
   bootstrap/deployment/activation. This task performs none of these operations.

AWS behavior references: [partial-batch failures](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html),
[SQS event source configuration](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html),
and [visibility bounds](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/APIReference/API_ChangeMessageVisibility.html).

## Changed files

- `apps/api/src/marathon_api/settings.py`
- `apps/api/src/marathon_api/worker/__init__.py`
- `apps/api/src/marathon_api/worker/contracts.py`
- `apps/api/src/marathon_api/worker/queue.py`
- `apps/api/src/marathon_api/worker/runtime.py`
- `apps/api/src/marathon_api/worker/lambda_handler.py`
- `apps/api/src/marathon_api/worker/index.py`
- `apps/api/tests/test_worker_queue.py`
- `apps/api/tests/test_worker_runtime.py`
- `docs/architecture/p3-005-processing-worker.md`
- `README.md`

No new dependencies; `pyproject.toml` and `uv.lock` are unchanged.

## Acceptance review

| P3-005 criterion | Implementation and focused evidence |
|---|---|
| SQS Lambda and partial-batch failures | SQS adapter and both entrypoints; malformed, poisoned and database-failure records do not block valid records |
| Identifier scope and transaction-local RLS | P3-003 `WorkerDatabase.tenant`; exact job/event/photo join; wrong tenant/event and missing-context tests |
| Bounded retries and dead letters | Database budget plus runtime cap, due times and exponential backoff; application exhaustion and native local redrive tests |
| Idempotency and no duplicate rows | Existing canonical unique constraint, insert-on-conflict and atomic completion; concurrent enqueue/claim and repeated-delivery tests |
| Expired-lease recovery | Durable claim and random lease token; interrupted work, stale owners, final-attempt expiry and expiry-during-write tests |
| 50,000 queued jobs, worker stopped | Real PostgreSQL rows plus unconsumed local messages; concurrent health/readiness/organizer requests |
| Privacy | Fixed stored error codes; malformed input, SDK/database/processor errors and startup-failure tests; secret scans |

These are implementing-session checks, not independent review or independent QA.
The live integrations listed above remain disabled and outside this publication.

## Verification evidence

- Locked dependency synchronization passed with uv 0.9.10 / Python 3.13.17.
- Focused worker tests: **35 passed** in 7.33s, using the existing disposable harness
  with only pytest's selected paths narrowed by an ignored local wrapper. This includes
  duplicate enqueue/delivery, concurrent claims, wrong tenant/event, absent context,
  retries/backoff/cap, poisoned batches, interrupted processing, stale owner rejection,
  expired leases, lease expiry during output writes, transaction rollback, premature
  commit rejection, DLQ reconciliation, disabled biometrics and safe startup/errors.
- The load test creates 50,000 PostgreSQL job rows and 50,000 unconsumed local queue
  messages. Fifteen requests across liveness, readiness and an organizer event route
  run with three concurrent callers: all must return 200 within five seconds each,
  while every job retains zero attempts and every message retains zero receives.
- Existing P3-003 security/migration Python suite: **61 passed** in 16.56s during
  publication verification. This additional suite runs explicitly as
  `uv run --project apps/api python -m pytest -q db/tests/test_worker_event_controls.py`;
  the normal hosted harness covers its migration SQL suite, not these 61 Python tests.
- Repository/frozen baseline integrity, full Ruff formatting/lint and strict mypy:
  passed (38 source modules checked).
- `pip-audit --skip-editable`: no known Python dependency vulnerabilities.
- Gitleaks 8.30.1: repository history and changed-file scans have zero findings. The
  raw full working-source directory scan reports one unchanged synthetic value in
  `docs/api/P2-014-qa-snapshot-2026-11-19.json:26`, already covered by the existing
  `.gitleaksignore` Git fingerprint. Its file is identical to the base; no new
  allowlist or suppression is added. Its canonical Git content SHA-256 is
  `d98c36791ce8e799d1dab41b8d49af2b8b0df27e259be9538f99941d603649d1`.
  The existing `.gitleaksignore` is also identical to the base. Ignored environments
  and local test storage are excluded from source scans.
- Publication verification reran the full API/PostgreSQL harness: **803 passed,
  72 contract subtests passed**, no failures or skips, in 687.19s. This includes all
  35 worker tests. All six frozen SQL suites and all ten migration SQL suites passed.
  The 37 warnings are existing FastAPI/Starlette and Alembic deprecations.
  Runtime and test file hashes were captured before this run and verified unchanged
  before staging; only the review documentation changed during verification.
- `git diff --check`: passed. All 11 changed paths are within P3-005's allowlist.
  The publication commit has the requested P3-003 base as its parent; no merge or
  deployment is authorized. The draft PR records its exact review SHA.

The local harness uses its own loopback-only PostgreSQL 17 cluster on port 57625 and
creates/drops only uniquely named `marathon_photo_test_*` databases and generated
LOGINs. The development database is untouched. The temporary cluster is stopped after
verification. Local logs/tools are ignored under
`.storage/p3-005-tests/`; they are not release artifacts. Tests require no AWS
credentials or AWS network calls.
