# P3-014 conservative failed-job review and cleanup recovery

Local implementation candidate for Shaheer Tariq, 22 November 2026. Formal
dependency remains P3-005. P3-016 is the inherited development base, not an added
formal dependency. Independent security review, independent full QA, hosted CI and
exact-head human approval remain outstanding. This document grants no release,
deployment or live-data authorization.

## Owner-approved boundaries

The active conversation approves conservative listing and upload-cleanup recovery.
Shaheer explicitly permits **only upload_cleanup_jobs** to reset exhausted
attempt_count from 5 to 0 through the unchanged P3-010 retry_upload_cleanup function.
This exception does not apply to processing, validation, duplicate cleanup,
publications or bib-rematch work. No processing identity/version is changed.

## Durable work inventory and recovery assessment

| Work / source of truth | States and terminal failures | Budget and fencing | Identity, publication and supported recovery |
|---|---|---|---|
| photo_processing_jobs: preview, bib_ocr, disabled face_index | queued, running, completed, failed, dead_letter; dead_letter is terminal in Worker.claim | Lesser of row max_attempts and worker cap (ceiling 5); durable attempt increment, random lease owner/expiry, row lock and completion fence | Unique (organization,event,photo,kind,processing_version); identifier-only processing publication, or legacy dispatch without publication. Normal failure returns queued with backoff; expired leases recover within budget. Completed results never replay. Admin retry unsupported, including non-exhausted failed rows. |
| photo_validation_jobs | queued, running, accepted, rejected, duplicate, dead_letter | Lesser of row max_attempts (1-5) and worker cap; live authority/batch locks precede job locks, fenced result application | Unique upload session; publication id equals canonical validation id. Terminal result trigger prohibits revival; rejected/duplicate are business outcomes, not job failures. Admin retry unsupported. |
| photo_validation_jobs.cleanup_status | not_required, pending, running, completed, dead_letter | Separate cleanup_attempt_count, runtime cap with ceiling 5; separate lease and fencing, original-reference advisory lock and conditional object deletion | cleanup_job_id maps through purpose=cleanup publication to canonical validation receipt. Only duplicate validation may use this work. object_changed and accepted_original_protected are terminal safety outcomes. Admin retry unsupported. |
| job_publications | pending, publishing, published, dead_letter | 5 durable send attempts; 60-second publication lease with fenced acknowledgement; network outside transactions | Identifier-only intent tied to validation, processing, duplicate-cleanup or bib-rematch identity. Pending/expired publication recovery and stale published replay preserve send budget. dead_letter cannot be republished by existing Publisher. Admin retry unsupported. |
| bib_rematch_pages | queued, completed, dead_letter | No processing attempt counter or lease; bounded page runs atomically under event/page locks; transport has publication budget | Page id equals bib_rematch publication id. bib_rematch_state tracks revisions/cursor; bib_rematch_jobs maps (photo,revision) to processing jobs, with no independent job status. Completed-page duplicate does not advance another page. Actual roster/settings reprocessing allocates a stage version; it is not an administrator retry procedure. Admin retry unsupported. |
| upload_cleanup_jobs | pending, running, completed, protected, dead_letter | 5 attempts per phase; UUID lease, 180-second expiry, SKIP LOCKED claim and fenced completion; abort phase has existing separate settling/retry semantics | Unique (organization,event,upload_session); reason abandoned/rejected. Durable DB intent consumed directly by scoped P3-010 recover_uploads, not SQS/job_publications. Existing explicit retry_upload_cleanup resets exhausted dead_letter to pending. This is the only admin-supported category. |
| upload_batch_cleanup_state / photo_upload_batches | Scheduling state; batches uploading, processing, completed, failed | Bounded due-page reconciliation with batch/session locks | Batch failed is a summary, not an independent canonical retryable job. Listed job rows explain underlying failures. No batch resurrection is added. |

Processing `failed` is allowed by the frozen schema, but the current worker writes
queued-with-error or dead_letter, not failed. Both legacy dispatch recovery and
published processing-intent replay select queued/running work. A failed row with
spare attempts has no established recovery origin/procedure. Resetting status and
forcing publication would introduce new recovery semantics; identifier-only stale
DLQ reconciliation could terminalize the revived row. P3-014 therefore evaluates
these rows as unsupported rather than promising safe retry from unused budget alone.

## HTTP contract (additive OpenAPI v0.12)

- `GET /v1/admin/failed-jobs?limit=50&cursor=<category>:<job UUID>` returns
  `{items, nextCursor}`. Limit is 1-100. Each item contains jobId, organizationId,
  eventId, category, enumerated jobKind/status, nullable processingVersion,
  attemptCount/maxAttempts, nullable enumerated errorCode, recordedAt/finishedAt,
  retryable and retryReason. Bib pages have null attempt/budget/error fields because
  those values are not recorded; they are never invented.
- `POST /v1/admin/failed-jobs/{category}/{job_id}/retry` requires `{}`. Unknown
  command properties are rejected. Response contains canonical job/org/event,
  category=upload_cleanup, status=pending, actual attemptCount, transitioned and
  delivery=durable_cleanup_intent. HTTP 200 means persisted intent, **not queue
  delivery or completed cleanup**. There is no provider call in this request.
- Missing/invalid identity: 401; live non-admin/revoked admin: 403; unknown cleanup
  UUID: 404; unsupported category or ineligible/running/completed/protected job:
  409; invalid UUID/category/cursor/limit/body: 422; unavailable database, bounded
  lock timeout or unexpected sanitized failure: 503. Unsupported known categories
  return 409 without attempting an unrelated table lookup. Errors contain only the
  existing problem fields, not job or database diagnostics.

Listing includes processing failed/dead_letter and terminal failures in the other
five categories. Rejected validation receipts, duplicate business outcomes, accepted
photos, completed/protected cleanup and ordinary pending/running work are excluded.
This is a database inventory, not a live SQS DLQ inspection. Physical transport
exhaustion can leave a queued/running database row until trusted DLQ reconciliation;
the API does not infer that failure or call AWS to discover it.
An empty page is `{items: [], nextCursor: null}`. Unknown legacy free-form processing
errors become null; only the current ErrorCode allowlist survives. Other error codes
are constrained enumerations. No source filename, object key, photo/participant or
registration identifier, OCR/bib/face data, URL, provider receipt, lease or raw error
appears in the response or audit metadata.
maxAttempts is the persisted job limit or fixed database/runtime ceiling; the API
does not discover a separately configured lower live worker cap from AWS/settings.

Order is (category, UUID), ascending. Six global partial failure indexes support
keyset seeks, with at most limit+1 rows per category and limit+1 total returned from
SQL (maximum 101, one lookahead). There are no per-result API database calls.
Pagination is a live operational view, not a frozen multi-request snapshot: entries
can disappear after retry/worker transitions, and newly failed entries before a
cursor require a fresh sweep. Each listing statement has one current MVCC view.
recordedAt is the processing row's updated_at or the other canonical record's
created_at; it is not a fabricated universal failure timestamp.

retryable is advisory. It is true only for upload cleanup with attempt_count=5,
no lease, dead_letter state and valid source scope: abandoned requires expired or
aborted upload; rejected requires completed upload with terminal rejected validation.
retryReason is eligible_cleanup, cleanup_eligibility_required or unsupported_recovery.
Original reference checks remain authoritative in the worker at cleanup time;
retryable never promises that an original will be deleted.

## Authorization, RLS and grants

The registered admin router uses StaffDep, which resolves an active application
user from a verified Cognito subject. Identity-role connections call only two new
entrypoints. Client tenant/event selectors and JWT groups confer no privileges.
Database functions reuse assert_platform_admin and additionally hold SHARE locks on
active user/admin records for the operation. Revocation/disable and retry serialize;
a revocation that wins the lock causes the waiting operation to fail closed.

New marathon_failed_job_resolver is NOLOGIN/NOBYPASSRLS/NOSUPERUSER, has no role
memberships and owns only its narrow functions. Its column grants exclude original
keys, filenames, participants, detections and raw image data. Read policies allow
only this NOLOGIN authority the necessary cross-organization projections; FORCE
RLS stays enabled on those tables. PostgreSQL requires UPDATE on at least one
column for SELECT FOR SHARE/UPDATE. The resolver's UPDATE(id) on app_users is a
real column-write capability: app_users has no RLS, and this grant is not
technically lock-only. Its intended use is the authorization SHARE lock; none of
the four new functions or their existing callees updates app_users.id. Service
LOGINs cannot assume the resolver, which has no membership edges, and callers
cannot supply SQL to its fixed-search-path, static functions. This is a trusted
definer-code boundary, not mechanical prevention of every possible id update.
The platform_admins UPDATE(user_id) policy separately has WITH CHECK(false),
which permits locking but denies actual updates by this resolver. Cleanup UPDATE(id)
is confined by the existing transaction-local tenant policy. There is no direct
status/attempt UPDATE grant to the new resolver.

SHARE locks persist through transaction commit and conflict with status updates;
KEY SHARE would not prevent ordinary non-key status changes. Removing the grant
and retaining only a status check would permit revocation between authorization
and commit. A separate NOLOGIN lock-helper authority could hold the same locks in
the same transaction and keep UPDATE(id) off the listing/retry resolver, but would
still need that actual write grant itself, plus a new reviewed function/ACL boundary.
PostgreSQL has no lock-only column privilege. The current design is retained;
see the implementation report for the privilege review and executable evidence.

The existing worker startup gate deliberately permits retry_upload_cleanup execution
only by its cleanup owner and worker. That existing ACL stays unchanged. A new
internal admin_recover_upload_cleanup bridge is owned by the existing NOLOGIN cleanup
authority; only the new resolver can execute it. It independently rechecks active
admin authorization and calls the unchanged retry_upload_cleanup under the canonical
transaction-local scope. The cleanup authority gets only EXECUTE on the new internal
authorization guard, not membership in the resolver or access to identity tables.
The identity role cannot call either internal helper or the original retry function,
and receives no tenant/worker role membership or table grant.

All four new functions are SECURITY DEFINER with fixed
`search_path=pg_catalog,marathon,pg_temp`, schema-qualified relations and PUBLIC
EXECUTE revoked. Only list/retry are granted to identity; no application/public/
worker role may call any new admin function. No schema CREATE privilege is retained.
Migration 0014 must be applied before using these routes. The prohibited database.py
startup verifier is unchanged; the new boundary is verified by migration/security
regressions rather than an added API startup gate.

## Atomic transition, concurrency and recovery

Retry first authorizes, resolves the canonical job UUID across organizations, then
sets marathon.organization_id with set_config(...,true) from that stored row.
It locks/reloads the same job before checking eligibility. No client can supply
organization, event, attempt, error, version, token or timestamp. Existing worker
claims cannot consume dead-letter jobs; after retry commits, normal P3-010 claims
consume pending intent. A competing retry waits on the job, then returns
transitioned=false for pending without changing attempts or creating another audit.
A repeat after a worker claim/completion returns 409 without mutation. A separately
exhausted later cycle can be explicitly recovered again; there is no automatic reset.

The original recovery function changes state/attempts/due time and clears the error
and finished time. Abort-confirmed state, source identities and all original/session
tombstones remain unchanged. One platform_audit_events insert commits atomically
with a genuine transition: action job.cleanup_retry_scheduled, actor from verified
staff resolution, organization, resource_type=upload_cleanup_job and canonical job
UUID. Metadata contains only event_id, from/to and previous/current attempt counts.
Failed/unauthorized/no-op requests have no successful-transition audit. An audit
insert failure rolls back recovery as well. Historical audit rows are untouched.

No database lock survives into a network call because the API does no network work.
There is no new queue-publication step or queue-send failure gap for upload cleanup.
Existing trusted event-scoped recover_uploads consumes durable pending rows later.
Provider failure keeps intent with existing backoff/leases, so repeat deliveries do
not duplicate deletion. Existing batch/session/advisory original-reference locks,
abort settling, conditional deletion, lease-token fencing and protected status are
unchanged. Accepted/legacy referenced originals remain protected, and expired upload
identities remain expired. No detection, match, usage, consent, payment or biometric
record is changed by admin retry. Real biometrics remain disabled.

## Migration and forward recovery

0014 follows 0013 through a forward-only Alembic revision. It adds the resolver,
four functions, column/function grants, narrow RLS policies and six partial indexes.
It performs no data backfill, job transition, schema replacement or historical
migration edit. Production rollout is unapproved; normal CREATE INDEX requires an
operator-reviewed maintenance/locking plan for populated tables. Upgrade rollback
tests inject failure at the 0014 Alembic stamp and compare data/catalog privileges;
successful replay does not replay any job. Fix any release problem with a reviewed
next numbered corrective migration, never autogenerate or destructive downgrade.

Existing SQL-suite stamp checks accept 0014 while retaining security assertions.
The 0013-specific upgrade test explicitly targets 0013 for its unchanged stamp and
backfill assertions. New tests separately exercise 0013->head and head replay.
The frozen schema, original six SQL suites, historical migrations/revisions and
OpenAPI v0.11 remain unchanged.

## Incomplete original acceptance and broader recovery dependencies

Cross-organization failed-job listing and audited safe cleanup retry are implemented.
The original general processing safe-requeue requirement is **partially satisfied**:
processing/validation/duplicate-cleanup/publication/bib-rematch failures remain
review-only. P3-014 must not be called fully complete or released on this evidence.

Broader recovery needs an approved attempt-renewal/terminal-state policy, durable
recovery identity and stale-delivery fencing. It would require separately authorized
changes to worker/contracts.py, worker/runtime.py, worker/publication.py and
worker/pipeline.py for processing/message generation, DLQ reconciliation, budgets
and recovery dispatch; worker/dispatch.py and worker/reconcile.py would need review
for sweeps. Validation also needs a new reviewed numbered migration changing its
terminal guard and a compatible worker procedure. Bib-rematch recovery needs
revision/cursor/version coordination in worker/bib_rematch.py and its SQL functions.
Any new execution grant affecting old cleanup functions would also require changing
the prohibited database.py startup verifier; this implementation avoids that change.
No such path expansion, terminal reset policy or broader implementation is authorized.

Operational consumption still depends on explicitly scoped trusted recovery. This
local API does not enable a scheduler, deploy Lambda, alter IAM or promise automatic
AWS execution. See P3-014-implementation-report.md for executed checks and remaining
review/QA/CI/human gates.
