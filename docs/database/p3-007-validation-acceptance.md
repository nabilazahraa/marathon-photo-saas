# P3-007 validation persistence and security

Migration candidate: `0011_photo_validation.sql`, Alembic revision `0011` after
`0010`. Frozen v0.2 and the six original SQL suites remain unchanged. This is an
implementation for independent security/schema review; no approval is asserted.

## Durable model

`photo_upload_sessions.source_filename` is nullable bounded display metadata.
Historical receipts retain null; no filename is invented. A completed historical
receipt receives a validation job when its authorized completion is replayed.
Migration 0011 does not scan historical storage or create jobs for old receipts.

`photo_validation_jobs` has one canonical row per organization/event/upload session.
It snapshots the filename and completion ETag, records fixed outcomes, canonical
photo linkage, computed checksum, observed ETag, attempts, due time and lease.
Cleanup uses a separate unique identifier, status, attempt count, due time and lease.
Each validation and cleanup stage permits at most five attempts. Terminal validation
results cannot be rewritten. Completed receipt identity, filename and storage key
cannot be changed. Composite foreign keys bind every relationship to its tenant
and event. A duplicate references the existing photo internally; API views do not
reveal that photo ID.

`job_publications` stores one intent per validation/processing/cleanup job ID with a
foreign key to its target, immutable scope/purpose, five-attempt send budget, due
time and fenced lease. Identifier-only SQS sends happen after the claiming
transaction commits. A failed send or a process death leaves durable recovery state.
Successful sends are eligible for a bounded replay after 15 minutes when the target
is still unfinished. SQS delivery is at least once; database results are idempotent.

## Transactions and locking

Completion atomically marks its receipt completed and creates validation/publication
intent. Acceptance atomically inserts a hidden, pending photo, one accepted_original
usage event, preview/bib_ocr version-1 jobs and publication intents, then records the
terminal validation result. The validation-result trigger increments batch
original_count exactly once. Existing unique constraints arbitrate concurrent
checksum/key, ledger and processing-job conflicts. Duplicate results create none of
those records and persist cleanup intent in the same transaction.

`lock_validation_scope(uuid)` resolves persisted attribution and locks active user,
organization, photographer membership, photographer event assignment, event, batch
and completed session, in that order. Claim and result application both use it,
then lock the validation row. Image reads and decoding happen between those short
transactions. A fresh lease token and database clock fence result application.
Withdrawal commits before these checks or waits until their transaction ends.
Terminal replay preserves the accepted result even after later authority revocation.

Duplicate deletion has a separately committed claim. It then locks its validation
row, obtains an advisory lock on the scoped original key, checks accepted photo
references and issues conditional deletion using the observed concrete ETag. The
photo insert/key-update trigger takes the same advisory lock and denies references
to rejected validation keys. Deletion therefore serializes against every photo
writer, including older writers. A replacement yields fixed object_changed and is
left intact. A crash after deletion retries without rereading the image; missing
objects count as already cleaned. Deletion failure cannot roll back acceptance of
the canonical photograph. Cleanup deliberately holds its protection transaction
across bounded S3 deletion; its idle transaction timeout is 60 seconds.

Queries use the existing lock/statement/idle timeout controls. Validation, cleanup
and publication have independent bounded budgets and preserve terminal exhaustion
for operator investigation. Reconciliation does not reset budgets.

## Privileges and startup gate

Both new tables enable and FORCE tenant RLS. Every application/worker transaction
sets marathon.organization_id locally. Missing context denies rows. Event IDs and
job IDs are always checked against persisted relationships; message identifiers do
not grant staff rights.

The API can insert only validation identity/snapshot columns, read validation state
and manage publication runtime columns. It cannot write validation outcomes.
The worker cannot insert validation receipts or change their identity/snapshot.
Its session SELECT grant covers only the needed identity/key/status/filename columns,
excluding multipart provider handles. It has no session writes, batch writes or
direct app_users/organizations/event_staff_assignments reads.

A dedicated NOLOGIN, nonprivileged, membership-free authority role owns four narrowly
scoped SECURITY DEFINER functions. Their fixed search_path is pg_catalog, marathon,
pg_temp; PUBLIC execution is revoked. Only the worker can execute the scope-lock
function. The role receives column-limited authorization/row-lock privileges and
batch-count UPDATE, never a runtime login or ownership of the tables. Runtime roles
cannot SET ROLE to it.

PipelineWorker startup runs the existing worker principal/security checks, then
verifies new FORCE RLS, forbidden grants, function ownership/search paths/PUBLIC ACL,
authority-role properties/memberships and all four enabled protection triggers.
Missing or unsafe structures fail startup. Existing 0010-only Worker checks remain
available to the prior worker tests; the actual Lambda uses PipelineWorker.

## Review and operations

Review 0011 privileges, lock ordering, trigger invariants, image limits and EXIF time
semantics independently before release. Populated upgrade/replay and late migration
failure tests verify transactional rollback of DDL, grants and Alembic stamping.
No broad runtime role or frozen-schema edits are needed. Provision the separate
restricted worker LOGIN through the established database bootstrap workflow. Apply
migrations only after review and authorized release procedures.
