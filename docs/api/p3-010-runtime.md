# P3-010 upload lifecycle and cleanup (local candidate)

Migration 0013 and the bounded worker are implemented locally. The existing 18-file
implementation is preserved and extended under Shaheer Tariq's explicit continuation
scope authorization. Independent schema/security review, independent QA, hosted CI
and exact-head human approval remain outstanding. No schedule is active.

## Batch lifecycle and accepted-original accounting

`POST /v1/organizer/events/{eventId}/upload-batches/{batchId}/complete` seals the
photographer's own batch, with no body, and returns HTTP 202 `UploadBatchView`.
It checks verified staff identity, active organization/membership and assigned-event
photographer rights under transaction-local tenant RLS and uploader ownership.
Sealing does not require an open upload window. Live unexpired sessions cause 409;
due sessions expire durably even if another live receipt prevents sealing.

Sealed batches transition uploading -> processing -> completed/failed. Pending
validation or downstream processing keeps them processing. Rejected, expired,
aborted or dead-letter work produces failed after all work settles. Empty batches
fail. Duplicate-only batches can complete with zero newly accepted originals.
Partial failures preserve accepted photographs, their usage and downstream work.

Authenticated reads still reconcile immediately. The scheduled recovery entrypoint
also reconciles due batches without a browser poll: migration 0013 maintains an
indexed `reconcile_after` deadline in the separate worker-only
`upload_batch_cleanup_state` table. Core batch columns and ORM mappings are unchanged. New unsealed batches receive a 24-hour grace
period; they are automatically sealed only when every session has settled. A live
session prevents automatic sealing. Processing batches are checked at five-minute
intervals, with page limits and SKIP LOCKED. The SQL reconciliation logic uses the
same validation/processing outcomes as the API.

The unchanged 0011 acceptance trigger is the sole writer of original_count in this
workflow. It increments once inside photograph/usage/validation acceptance. No
attempt, rejection, duplicate, expiry, cleanup, sealing or reconciliation increments
or resets this count.

## Durable cleanup lifecycle

`upload_cleanup_jobs` stores one intent per tenant/event/session, with reason
abandoned or rejected. Receipt triggers create intents atomically when a session
becomes expired/aborted or a validation receipt becomes rejected. Migration upgrade
backfills existing terminal receipts once. Runtime expiry discovery uses a scoped
partial expiry index and a bounded page; it does not scan storage or materialize an
event's complete upload list.

The trusted worker uses only the 0013 functions:

- `prepare_upload_cleanup(event, limit)`: expire due live receipts and reconcile a
  bounded page of due batches, preserving batch-before-session lock ordering.
- `claim_upload_cleanup(event, token)`: claim one due intent with SKIP LOCKED,
  committed attempt count and a 180-second lease.
- `lock_upload_cleanup(event, job, token)`: reacquire batch/session/intent locks,
  validate current scope, terminal state and live lease, then take the shared
  original-reference advisory lock. The persisted receipt supplies the object key
  and provider handle; neither is accepted from invocation input.
- `finish_upload_cleanup(event, job, token, result)`: fence acknowledgements and
  retry state against the current token and unexpired lease.
- `retry_upload_cleanup(event, job)`: explicitly reset an exhausted dead-letter
  intent in the same tenant/event. This is trusted operator recovery, not an HTTP
  endpoint or automatic infinite retry.
- `upload_original_referenced(event, session)`: boolean-only reference safety lookup
  shared by duplicate cleanup and the preserved operator rejected-object sweep.

Pending -> running -> completed/protected, or pending with backoff, or dead_letter.
Provider failures use 30/60/120/240-second delays and become dead_letter on attempt
five. A crashed worker leaves a committed lease; after expiry another invocation
can retry it. Exhausted interrupted leases are retired in bounded pages, independently of
new claims, so they cannot block other due work.
Explicit recovery starts a new five-attempt budget without changing receipt identity.

For abandoned sessions, cleanup first aborts the known multipart upload and confirms
it using one ListParts page (`MaxParts=1`). Missing uploads count as already aborted;
remaining parts, truncated responses and provider failures remain retryable. Successful
confirmation is acknowledged durably, clears the receipt's handle, resets the attempt
budget for the object phase, and schedules that phase at least 15 minutes later.
The database enforces this settling period as well as the worker. It accommodates
completion requests whose provider outcome or database acknowledgement was lost.

The later phase performs metadata-only HEAD, followed by DeleteObject with the exact
current ETag. Missing objects count as already clean. No unconditional fallback,
age-based original deletion, byte download, bucket listing or part pagination is
used. A crash or ambiguous delete response before acknowledgement causes another
HEAD/conditional-delete attempt. Completed intents make repeated deliveries no-ops.

If any photograph references the object, cleanup retains its bytes and records
protected. An abandoned upload's known multipart ID is still aborted safely; aborting
that upload ID does not delete the referenced completed object. Protected objects
are not automatically reconsidered when references later disappear; any later
retention/deletion process needs its own approved policy.

The [S3 AbortMultipartUpload documentation](https://docs.aws.amazon.com/AmazonS3/latest/API/API_AbortMultipartUpload.html)
explains why in-flight parts require confirmation. Actual provider/IAM behavior
remains subject to separately authorized live verification.

## Reference and tenant safety

New cleanup intents FORCE RLS. Every callable function resolves the tenant from the
transaction-local setting and applies an explicit event predicate. Missing context
or an event outside that tenant denies work. A NOLOGIN, non-BYPASSRLS cleanup authority owns fixed-search-path SECURITY DEFINER
functions and does not own protected tables. There is no
PUBLIC execution, service role membership, direct worker cleanup-table access,
session/batch mutation grant or participant information grant. The authority may delete only its internal
reconciliation-state entries when a batch reaches a terminal state.

The authority has a deliberate internal SELECT policy on photos plus only five
photo columns (IDs, tenant/event/batch IDs and original key). This supports a
boolean reference check across all tenants, including malformed legacy references,
without exposing another tenant's rows through the service LOGIN. Every externally
callable lookup first resolves a terminal receipt in the caller's tenant/event.
All normal worker/API photo queries retain their existing tenant RLS. Startup checks
verify this exact policy, column restrictions, function owners/ACLs/search paths,
FORCE RLS, authority attributes/membership and enabled cleanup triggers.

Every photo insertion/key change takes the same original advisory lock. Expired and
aborted receipts are permanent reference tombstones; their terminal identity cannot
be changed back to a live/completed session. Rejected/duplicate/dead-letter validation
tombstones remain. The guard now checks terminal receipts across events, restores
its transaction's tenant context, and rejects new originals-prefix references to
another tenant's key. Existing malformed cross-tenant references are conservatively
protected by the internal boolean lookup.

Reference/deletion guards require READ COMMITTED and reject REPEATABLE READ and
SERIALIZABLE transactions, which can retain stale snapshots after waiting for a
lock. Worker startup also verifies the default/current isolation setting. This
requirement is enforced in the database for legacy writers as well as cleanup.

The worker holds the reference lock through conditional deletion and database
acknowledgement. Tombstones remain if a transaction/worker disappears, so a later
acceptance cannot reuse a key while an ambiguous provider delete is being recovered.

## Recovery entrypoints and bounds

`marathon_api.worker.reconcile.cleanup_handler` always enables durable upload
cleanup for one validated trusted organization/event scope, then invokes existing
publication/worker recovery. It accepts no object key or provider handle. The existing
`recovery_handler` and CLI enable it with `cleanup_uploads` / `--cleanup-uploads`.
Legacy `--cleanup-rejected` remains available with its separate keyset cursor; it
is idempotent but does not itself acknowledge the new durable intent. The scheduled
path uses the durable queue instead. Existing duplicate lease/outbox recovery remains.

Example invocation envelope (synthetic scope only):

```json
{
  "organization_id": "00000000-0000-4000-8000-000000000001",
  "event_id": "00000000-0000-4000-8000-000000000002",
  "cleanup_uploads": true,
  "cleanup_limit": 25,
  "limit": 100
}
```

Cleanup defaults to 25 intents/expiry candidates/batches per invocation, max 100.
It stops starting items after 45 seconds or with fewer than 65 seconds left in the
Lambda invocation. Its separate S3 client has 2-second connect/5-second read bounds
and at most two attempts. An already-started operation can outlive the local loop
budget. SQL mutation timeouts remain in effect; leases and tombstones recover forced
termination. The 180-second cleanup function has reserved concurrency zero until a
separate activation change. Publication recovery has its independent count/cursor.

Partial indexes cover expiry, cleanup due work and batch reconciliation; key indexes
cover reference protection and photos by batch. Existing API batches are capped at
2,000 receipts. The regression seeds 30,000 rejected receipts and verifies that both
legacy and durable sweeps only process the requested three-item page. Throughput
and schedule cadence need event-volume/provider-latency review before activation;
no production throughput SLA is asserted.

API GET/seal still performs a scoped logical expiry and up to 25 opportunistic
aborts, with a five-second between-handle budget. The authenticated transaction
retains its existing authority locks through provider calls and uses a 360-second
idle limit. These calls and durable worker recovery share persisted receipts; a
successful API abort does not skip the worker's delayed completed-object check.

## Infrastructure and activation requirements

Worker IAM adds only AbortMultipartUpload and ListMultipartUploadParts for the
approved originals bucket's `originals/*` prefix. Existing conditional-only original
DeleteObject, preview writes, secret isolation and the managed runtime boundary
remain. There is no bucket-listing grant or additional administrator privilege.

A separate 180-second cleanup Lambda and five-minute EventBridge rule are defined
in the authorized dev-stack source. The rule is DISABLED and the function's reserved
concurrency is zero, including when the processing worker is enabled. Its scope is
an explicit pair of deployment parameters, defaulting to unusable zero UUIDs.
No automatic tenant enumeration or schedule activation is introduced. Each event
needs an explicitly approved trusted schedule/invocation scope. Provider and
invocation failure recovery is durable; exhausted items require trusted operator
inspection and scoped retry. Responses expose counts/cursors, not storage identities.

There is an exact deployment-foundation blocker outside this task's expanded paths:
`infra/lib/bootstrap-plan.ts` permits Lambda infrastructure actions only for
`marathon-photo-dev-worker` and contains no EventBridge rule management actions or
Lambda AddPermission/RemovePermission allowance for the cleanup target. A future
separately authorized foundation change must scope the required Lambda actions to
`marathon-photo-dev-upload-cleanup`, add rule lifecycle/target/tag actions for
`marathon-photo-dev-upload-cleanup`, and update the generated execution boundary and
`infra/test/bootstrap-plan.test.ts` assertions. The runtime S3 boundary already
allows the two new multipart actions and needs no widening. No foundation file was
changed here. The local schedule candidate is not deployable using that unchanged
execution plan; this is reported explicitly rather than bypassed.

Before any activation: obtain independent schema/security review and QA, hosted CI,
exact-head human approval, applicable retention_deletion and production_aws owner
decisions; review/update the deployment foundation under separate path authorization;
apply migration 0013 using the reviewed migration principal; package the worker and
TLS CA bundle; configure approved event scopes; authorize and perform live stub-to-
provider/IAM/timeout checks. Deployment and activation remain separate decisions.

Multipart initiations whose provider handle never reached durable storage rely on
the existing bucket's one-day AbortAbandonedMultipart lifecycle backstop. The worker
cannot enumerate unknown handles without broad storage listing, which is intentionally
not granted. Completed objects with a persisted session are explicitly recovered by
the delayed object phase. Unattributable objects without any persisted receipt require
a separately reviewed inventory/retention process; this implementation never guesses
ownership from object age.
