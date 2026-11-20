# P3-006 upload workflow and implementation evidence

Implemented locally on 20 November 2026 in
`E:\marathon\marathon_photo_app_p3_006`, branch
`task/P3-006-upload-workflow`, based on completed integration commit
`32d0eff1e6c5fe98a81035ffc40f49813054d0a5`.
On 20 November 2026, the project owner explicitly authorized committing P3-006,
publishing the existing integration commit as a temporary review base, pushing this
task branch and opening a draft PR with hosted CI. This authorizes review
publication only. Verification below is implementing-session evidence, not
independent review, independent QA, schema/security approval or final human approval.
No merge, AWS bootstrap/deployment or worker activation is authorized.

## Review dependencies and integration-base audit

The draft PR targets `integration/p3-storage-worker` at the exact integration commit
above. It depends on all four unmerged draft PRs:

- [#13 P3-002 infrastructure](https://github.com/nabilazahraa/marathon-photo-saas/pull/13)
- [#14 P3-003 database/event controls](https://github.com/nabilazahraa/marathon-photo-saas/pull/14)
- [#15 P3-004 private storage](https://github.com/nabilazahraa/marathon-photo-saas/pull/15)
- [#16 P3-005 worker runtime](https://github.com/nabilazahraa/marathon-photo-saas/pull/16)

The temporary base is a review aid, not approval to merge these dependencies.
Do not merge P3-006 ahead of them. Retarget and reverify the resulting diff and
tests after the dependency stack lands; changed implementation requires fresh
exact-head human approval. No existing feature branch or base history is rewritten.

The clean integration worktree and both merge parents were checked. All four
dependency commits are ancestors; runtime, database, storage and worker files match
their source parents or the exact automatic three-way merge. README preserves both
component sections and adds the integration-report link. Two inherited README
en-dash encoding artifacts were found in that merge; they affect documentation only
and are retained to preserve the requested immutable review base. Integration-only
changes are the three shared-configuration tests and the integration task/report.

## Runtime contract

[OpenAPI v0.5](marathon_photo_openapi_v0_5.yaml) preserves the historical v0.4
contract and replaces its upload placeholder with the routes below. Existing
future-phase operations retain their availability labels. Generate v0.5 with
`uv run --locked --project apps/api python docs/api/update_p3_006_contract.py`.
Tests compare the generated P3 routes, requests and responses with the checked-in
contract, validate references, and check the complete runtime route inventory.

All paths below start with `/v1/organizer/events/{event_id}`. JSON uses camelCase.

| Method and suffix | Request / result |
|---|---|
| GET `/upload-window` | Current state and last change actor/time; live metadata authorization |
| PUT `/upload-window` | `{"isOpen":true}` or false; active owners/admins only |
| POST `/upload-batches` | `{"batchId":"<client UUIDv4>"}`; 201 new, 200 existing own batch |
| GET `/upload-batches/{batch_id}` | Own batch, accepted original count and at most 2,000 sessions |
| POST `/upload-batches/{batch_id}/sessions` | `{"uploadId":"<client UUIDv4>"}`; 201 new, 200 existing |
| GET `/uploads/{upload_id}` | Own durable session, status, fixed expiry, part/file size instructions |
| POST `/uploads/{upload_id}/parts` | `{"partNumber":1}`; fresh, short-lived PUT URL for this part |
| POST `/uploads/{upload_id}/complete` | `{"parts":[{"partNumber":1,"etag":"<provider ETag>"}]}` |
| POST `/uploads/{upload_id}/abort` | No body; abort own session, terminal-state replay supported |

Create a batch once, then create one independently identified session per file.
The server reserves each client session UUID in PostgreSQL before initiating S3
multipart. Invisible cross-tenant UUID collisions produce generic 409 without
storage work. Conflicting visible event/batch ownership produces 404/409. Client
IDs are retry identifiers and grant no authority. No filename, object key, S3
upload handle, identity, checksum or billing metadata is accepted from the client.
Sessions store server-generated keys and private provider handles; responses omit
both, except that an authorized presigned URL necessarily embeds its storage target.

The batch row lock serializes capacity checks and same-batch session creation.
All sessions, including aborted/expired ones, consume the 2,000-session limit;
an aborted UUID cannot be reused to obtain another object. Client UUID advisory
locks serialize simultaneous retries. A repeated create preserves the original
handle, state and expiry. A different application instance can resume the same
database session; no process-memory upload authority exists.

## Authorization and window controls

The window uses migration 0010's existing identity-ticket setter. It rechecks the
verified Cognito subject, active identity, organization and owner/admin membership,
locks authority and the event, records actor/time, and appends
`event.upload_window_changed` atomically. Setting the existing state preserves
actor/time and creates no duplicate audit. Closing a window leaves event status,
publication timestamp and public directory availability unchanged.

Upload operations require an active photographer organization membership and an
active **photographer** assignment on the exact event. Manager/editor assignments,
owners/admins without this uploader authority, billing/viewer memberships and
other users cannot create or complete uploads. Batches/sessions are restricted to
their creating membership. Tenant RLS and explicit event/batch/uploader predicates
apply on every request. Unknown/inaccessible resources return generic 403/404;
closed windows and incompatible terminal states return 409.

After a non-locking eligibility check, every upload transaction redeems a fresh
identity ticket and holds identity, organization, membership, assignment and event
locks through provider operations and commit. A committed revocation prevents
completion, resume, signing and abort. Concurrent withdrawal serializes with the
operation; tests prove each authority row stays locked during completion. The event
SHARE lock conflicts with 0010's window setter, preserving its SELECT-only ACL on
`event_upload_windows`. No new grants, policies, migrations or function changes
are needed. Existing bounded admission, lock/statement timeouts and root-transaction
guards remain in use. This router extends only the transaction's idle timeout to
180 seconds to accommodate bounded SDK connect/read/retry waits.

Creation, signing and completion require an open window, including retries.
Read/status and abort remain available to an authorized uploader while it is closed.
Already signed part URLs can remain usable until their short expiry, but closing
the window or revoking authority prevents the API from completing that upload.

## Multipart lifecycle and billing boundary

Sessions expire 24 hours after creation; activity never extends that deadline.
Clients retain their part numbers and ETags across an interruption, fetch session
status and request fresh URLs for missing parts. Instructions specify 10 MiB
chunks, at most five parts and a 50 MiB total. URLs expire after at most 900 seconds
and no later than the remaining session lifetime. The API validates ascending,
unique part numbers and provider ETag syntax. S3 verifies actual part existence and
ETags on completion. HEAD rejects empty or greater-than-50-MiB completed objects.
Per-part byte-size instructions are not independently enforced by this storage
interface; it has no ListParts or Content-Length signing operation.

Completion checks assignment/window/expiry again, completes the private multipart
handle and verifies HEAD before recording `completed_at`. Repeated completion
returns the durable completed receipt without another provider completion. If S3
completed before a database rollback or lost response, HEAD of the same private
server-generated key allows the next authorized completion to reconcile the receipt.
Aborted/expired sessions cannot complete or obtain more signed parts.

Expiry is applied on authorized session/batch read, duplicate session create,
part-sign or complete, and persists before a 409 is returned. Expiry attempts a
provider abort; a provider failure cannot extend logical authority, and later reads
retry cleanup. Explicit abort calls the provider before marking the session aborted;
a provider failure returns generic 503 and rolls back for retry. Completed sessions
cannot be aborted. No background expiry scheduler is introduced in this task.

No upload route inserts `photos`, processing jobs or `photo_usage_events`, increments
`original_count`, creates an entitlement, or bills an upload. Completed receipts
are unvalidated bytes. JPEG decoding, checksum/dimension/EXIF extraction, deduplication,
rejection/acceptance outcomes and the usage ledger belong to P3-007. Original bytes
and private storage identifiers do not enter request logs or error responses.

## Integration limitations and outstanding gates

- Local multipart still fails closed with 503 and rolls back the reserved session.
  No local direct-upload endpoint or identity bypass is introduced. S9 branding,
  the P3-004 storage adapters, migration 0010 and P3-005 worker are unchanged.
  The dashboard's upload UI is outside P3-006's allowed paths and is unchanged.
- Tests use actual S3Storage with offline botocore Stubber, runtime-generated
  synthetic signing material and blocked HTTP transport. Live S3, browser CORS and
  deployed IAM/network behavior have not been exercised. No real AWS credentials,
  participant datasets, outbound messages, live payments or AWS writes are used.
- Database and S3 are not one atomic transaction. A successful multipart initiation
  followed by process/commit failure can orphan provider parts; expiry cleanup and
  the private bucket's incomplete-multipart lifecycle are required backstops.
  Ambiguous abort failures can require provider cleanup. Rejected oversized objects
  are not accepted/billed; object removal/retention needs later reviewed wiring.
- P3-001 #24 validation enqueue is a P3-007 integration boundary: the current
  P3-005 queue contract identifies a processing job that already references a photo.
  There is no pre-acceptance validation-job/session contract. This task does not invent
  a placeholder photo, unsupported queue message, migration or worker handler. The
  validation enqueue/reconciliation contract must be supplied in P3-007 before an
  end-to-end processing pipeline can be claimed. Lambda remains disabled.
- The existing schema has no filename/untrusted checksum hint on sessions. This
  task does not persist such data in unrelated columns or audit metadata. P3-007
  must resolve any source-filename requirement through its reviewed contract.
- Independent security review/full QA, the `schema_or_security_invariant` decision,
  and final exact-head human approval remain outstanding. The draft PR records the
  published implementation SHA and hosted CI result; CI does not supply independent
  review or approval. Phase 3 is not declared complete.

## Changed files (relative to the integration base)

All tracked changes are inside P3-006's allowed paths. `tasks/P3-006.yaml` stays
unchanged because `tasks/` is outside its own allowed paths. This record provides
the implementation and verification evidence within the permitted `docs/api/` path.

- `apps/api/src/marathon_api/models.py`
- `apps/api/src/marathon_api/schemas.py`
- `apps/api/src/marathon_api/routers/organizer.py`
- `apps/api/src/marathon_api/routers/uploads.py`
- `apps/api/tests/test_contract_v0_4.py`
- `apps/api/tests/test_foundation.py`
- `apps/api/tests/test_tenant_matrix.py`
- `apps/api/tests/test_upload_contract.py`
- `apps/api/tests/test_upload_workflow.py`
- `docs/api/marathon_photo_openapi_v0_5.yaml`
- `docs/api/update_p3_006_contract.py`
- `docs/api/p3-006-runtime.md`

## Initial implementation verification

**Local result: PASS. No unresolved local regression failures.**

| Check | Result |
|---|---|
| Locked dependency sync | PASS; Python 3.13.17, uv 0.9.10; dependency files unchanged |
| Frozen SQL and migration checks | PASS; all six original suites and all migration SQL checks |
| Complete API/PostgreSQL suite | **949 passed, 2 skipped, 37 warnings, 72 subtests passed** in 800.17 seconds |
| Separate P3-003 database/security regressions | **61 passed** in 17.68 seconds |
| Upload coverage | Window authorization/audit/publication, exact photographer role, revoked identity/org/membership/assignment, concurrent authority locks, 2,000 API-created multipart sessions, capacity including terminal sessions, interrupted and fresh-process resume, expiry, abort, completion retry/recovery, idempotency, provider failures, tenant/event/uploader isolation, local fail-closed behavior and private error/log checks |
| Runtime contract | PASS; generated P3 contract equality, all-route inventory, references and actual payload checks |
| Repository integrity | PASS; conventions, frozen hashes, `git fsck --full --no-dangling`, allowed paths and whitespace |
| Ruff format / lint | PASS; API, scripts, migrations and contract generator |
| Strict mypy | PASS; 39 API source modules |
| Python dependency audit | PASS; no known vulnerabilities; editable application excluded |
| Gitleaks, changed source | PASS; zero findings |
| Gitleaks, complete source snapshot | One unchanged historical QA content digest in `P2-014-qa-snapshot-2026-11-19.json`; no new suppression |
| Runtime/test/database source manifest | PASS; 128 captured paths unchanged during final verification |
| Disposable database / LOGIN cleanup | PASS; no test databases or generated LOGINs left; cluster stopped |
| Existing branches and original worktree | Preserved; P3-002 remains clean on its original commit; implementation was based on the requested integration commit |
| Hosted CI / independent review / live AWS | Not run during initial implementation; publication CI is recorded in the draft PR; independent and live-AWS gates remain outstanding |

The two skips are the explicitly unauthorized live S3 probe and unavailable Windows
symlink creation. Linux hosted CI must exercise the latter. Existing Starlette and
Alembic deprecation warnings remain. The inherited CDK/minimatch moderate advisory
from the base integration report is outside this API task; infrastructure and web
dependencies are unchanged and their audits were not rerun here.

Verification used a new password-protected disposable PostgreSQL 17 cluster bound
to loopback port 57636. Only generated `marathon_photo_test_*` databases and LOGINs
were created/dropped; development databases were not used. Durability flushes were
disabled only in this disposable cluster. AWS environment/profile variables were
removed from child environments, credential/config paths pointed to absent files,
metadata discovery was disabled and an SDK HTTP guard blocked network requests.
Logs, source hashes and disposable tooling remain ignored under `.storage/p3-006/`;
no credential or raw provider log is committed.

## Publication verification

The implementing session reviewed all 12 P3-006 files and the generated v0.5
contract against runtime routes. All changed paths are allowed by `tasks/P3-006.yaml`.
The 128 runtime/test/database paths captured for the passing complete suite remain
byte-for-byte unchanged. Publication reruns and exact hosted results are recorded
with the draft PR. Local tools, logs, database files, `.env`, caches and secret-scan
reports remain ignored and are excluded from the commit.

Publication rerun on 20 November 2026:

| Check | Result |
|---|---|
| Relevant API/PostgreSQL/storage/worker/contract regressions | **233 passed, 2 skipped, 716 deselected, 15 subtests passed** in 136.78 seconds |
| Separate P3-003 security/migration regressions | **61 passed** in 17.52 seconds |
| Frozen and migration SQL | All six frozen suites and all ten migration SQL suites passed |
| Repository/frozen hashes, Ruff format/lint, strict mypy, whitespace, Git object integrity | PASS |
| Python dependency audit | PASS; no known vulnerabilities; editable application excluded |
| Integration history secret scan | PASS; all 53 reachable commits, zero findings using existing configuration |
| Working changed-source secret scan | PASS; zero findings; complete snapshot retains only the documented historical QA digest |
| Scope / generated artifacts | Exactly 12 intended source, test and documentation files; canonical OpenAPI included; local/generated execution artifacts excluded |
| Disposable cluster cleanup | PASS; generated test databases/LOGINs removed; loopback cluster stopped |

No runtime or test change was needed during publication review. The preceding
complete **949-pass** regression remains evidence for the same implementation;
the publication rerun focuses on all changed behavior and its storage/worker
dependencies. Hosted CI runs the complete suite against the published review head.

The two expected **local** skips are:

1. `test_storage.py::test_local_symlink_escape`: this Windows user cannot create
   symlinks. Linux hosted CI must execute it.
2. `test_storage_s3_integration.py`: live S3 requires explicit owner authorization
   and approved development configuration. It remains skipped in credential-free CI.

Publication PostgreSQL checks use a fresh password-protected disposable loopback
cluster with AWS HTTP disabled. The first selected port was rejected by Windows
before tests began; a free loopback port was selected for the retry. No development
database or existing server was modified. No live AWS test is authorized by the
publication request.
