# P3-016 implementation report

Local implementation candidate for Shaheer Tariq's review, 21 November 2026
(Asia/Karachi). This is implementing-session evidence, not independent review,
QA approval, hosted CI, deployment evidence or phase completion.

Targeted patch review remediation is recorded in **Patch review remediation and
current verification** below. Its current 291-test verification supersedes the
retained original 261-test verification record.

## Workspace and scope

Before modifying files, verified:

| Command | Observed result | Exit |
|---|---|---|
| `git rev-parse --show-toplevel` | `E:/marathon/marathon_photo_app_p3_016` | 0 |
| `git branch --show-current` | `task/P3-016-photographer-upload` | 0 |
| `git rev-parse HEAD` | `046203f6e6c97238b1ac54b24306555e0d367601` | 0 |
| `git status --short` | Empty: no changes or untracked files | 0 |

`AGENTS.md`, `apps/web/AGENTS.md`, task records, P2-016 web implementation,
P3-006 upload API, P3-007 validation implementation, P3-013 progress router/runtime
and OpenAPI v0.11 were present. Installed the missing web dependencies with the
explicitly authorized locked workflow: `npm ci --offline --no-audit --no-fund`,
exit 0, **30 packages added in 54 seconds**. No package manifest or lockfile changed.
Node v24.14.1 and npm 11.11.0 satisfy the existing Node >=22.18 requirement.
Installed versions were verified: Next.js 16.4.5, React/React DOM 19.3.1,
TypeScript 5.9.3. Python 3.10.8 ran the read-only repository integrity script;
no API runtime, PostgreSQL suite, backend dependency installation or database
operation was needed for this web-only change.

Formal dependencies remain exactly **P3-006, P3-007, P2-016**. P3-013 at the starting
commit is the chosen stacked development base; it is not an added formal dependency.
Inherited backend, workers, infrastructure, schema, API contracts and task records
are unchanged. Existing draft PRs were not accessed or modified.

## Requirements consulted

- Root and web `AGENTS.md`; `tasks/P3-016.yaml`, `P3-006.yaml`, `P3-007.yaml`,
  `P2-016.yaml`, `P3-001.yaml`.
- `docs/database/schema-decisions.md`,
  `docs/architecture/current-architecture.md`,
  `docs/exec-plans/phase-3-governance.md`.
- Runtime documents `docs/api/p3-006-runtime.md`, `p3-007-runtime.md`,
  `p3-010-runtime.md`, `p3-013-runtime.md`, and
  `docs/api/marathon_photo_openapi_v0_11.yaml`.
- Actual upload/progress routers and API schemas; existing web page/layout,
  roles/access helpers, viewer, API client, staff/session helpers, session store,
  cookie policy, configuration, styles and Node tests.
- Installed Next.js docs under `node_modules/next/dist/docs/`: server and client
  components, route handlers, `route.js` conventions and `use client`.
- Read-only inspection of `infra/lib/dev-stack.ts`: the originals bucket's
  configuration does not set browser CORS.

The old P3-016 task wording about literal `ingesting` status is superseded by the
owner's explicit instruction and P3-001 decision #13. No task record was edited.
Published events use the separate upload window. No event-status upload gate was added.

## Exact changed-file inventory

All 23 files are under `apps/web/`. Four files from HEAD changed; nineteen files
are new relative to HEAD, including this report. This remediation modified six
existing patch files and added two files; the eight-file remediation inventory is
also listed below. No files were staged by either implementing turn. The inherited
intent-to-add entries observed at remediation start were preserved.

| Path relative to `apps/web/` | Change |
|---|---|
| `src/app/dashboard/o/[orgId]/events/[eventId]/upload/page.tsx` | Replace placeholder; server-render event/window context |
| `src/app/dashboard/o/[orgId]/events/[eventId]/upload/control/route.ts` | New authenticated metadata-only POST handler |
| `src/app/globals.css` | Scoped responsive upload styling |
| `src/components/UploadPanel.tsx` | New picker/drop zone, progress, controls, paginated results |
| `src/components/PreviousBatchResults.tsx` | New authorized previous-batch result display and pagination |
| `src/lib/roles.ts` | Photographer-only upload capability/navigation |
| `src/lib/upload-contract.ts` | New v0.11 types, limits, fixed messages and slice policy |
| `src/lib/upload-engine.ts` | New bounded lifecycle and recovery orchestration |
| `src/lib/upload-storage.ts` | New versioned metadata persistence and sliced fingerprints |
| `src/lib/upload-transport.ts` | New same-origin metadata client and direct storage XHR PUT |
| `src/server/upload-control.ts` | New command validation, scope checks and response projections |
| `tests/roles.test.ts` | Correct owner/admin upload assumptions; preserve other assertions |
| `tests/upload-boundary.test.ts` | New client import graph and accessible SSR checks |
| `tests/upload-control.test.ts` | New authentication, tenant, CSRF, privacy and contract tests |
| `tests/upload-engine.test.ts` | New limits, multipart, recovery, cancellation and outcome tests |
| `tests/upload-transport.test.ts` | New XHR and browser metadata transport tests |
| `tests/upload-remediation.test.ts` | New cancellation reconciliation and previous-batch review/retention regressions |
| `tests/fakes/fake-upload.ts` | New deterministic in-memory API/storage fixtures |
| `tests/browser/.gitignore` | Ignore generated offline fixture bundle |
| `tests/browser/entry.tsx` | New real-component synthetic browser fixture |
| `tests/browser/serve.ts` | New loopback-only offline fixture server/bundler |
| `tests/browser/transpile.cjs` | New fixture-only TypeScript loader using locked dependency |
| `P3-016-implementation-report.md` | This implementation and verification record |

Existing test files remain present. `next-env.d.ts`, `.next/`, `node_modules/`,
`*.tsbuildinfo` and the fixture's `.generated/` are ignored local outputs, not
new tracked artifacts. At remediation start the original 21-file patch was present,
including intent-to-add entries for its 17 new files and no staged content. Those
entries now appear in `git diff --stat`; newly untracked remediation files are
additionally listed by `git ls-files --others --exclude-standard`.

The original read-only Python/stdin audit exited 0: **4 modified + 17 new = 21 files**, all
within the allowed path; all **10 previously tracked test/support files** remain;
the staging index is empty. It checked whitespace in new and modified files and
targeted AWS access-key, private-key-block and JWT credential patterns without
printing matched contents. No findings were detected. This targeted audit is not
a claim of independent security review or exhaustive secret scanning.

## Implemented behavior

The dashboard retains its existing server-rendered event layout, branding,
navigation, colors and controls. The upload panel provides:

- Event identity and open/closed upload-window state, including published events.
- Multi-file picker and drag/drop, JPEG extension/MIME checks, empty-file and
  50 MiB checks, safe filenames and an inclusive 2,000-session limit.
- Duplicate local selection prevention and individual invalid-file explanations.
- Queued, creating, uploading, paused, retryable, transfer-completed/awaiting-validation,
  accepted, duplicate, rejected, validation-failed, aborted and expired states.
- Actual XHR upload bytes, file total/percentage, and an overall byte summary.
  Failed/paused incomplete parts return to the last confirmed-byte checkpoint.
- Start/resume, per-file pause/retry/cancel, pause all, explicit cancellation retry,
  manual result/window refresh, separate batch sealing and new-batch controls.
- Safe recovery of remote receipts missing local fingerprints: display authorized
  status and permit explicit cancellation, without guessing a matching original.
- Pagination at 50 rows, including separate recovered-session pagination; responsive
  CSS at 850/550 pixel breakpoints, labels, semantic progress elements, text statuses,
  visible existing focus indicators and a throttled polite summary announcement.

JPEG checking in the browser is an early usability filter. The existing backend's
decoding/size/authority checks decide whether stored bytes are accepted. A completed
PUT or multipart completion never increments an accepted count in the browser.
Accepted counts come from the authoritative batch response. Duplicate and rejected
results remain separate from acceptance; fixed messages retain public validation codes.

## Authentication, authorization and CSRF

The page retains `requireEvent(..., "upload")`. The web role helper now permits
upload only for photographer membership; owners/admins retain their other existing
capabilities and navigation. Every metadata control request independently reads
the existing opaque HttpOnly session; the FastAPI token stays in the server store
and server API client. Missing/expired sessions return a sanitized 401 with no redirect.

Before forwarding, the handler validates all route/resource identifiers, obtains
live memberships, requires photographer membership for the selected organization,
loads the authorized event and compares its organization and ID. The selected URL
organization is a selector, never authority. Existing staff provisioning only
pairs photographer membership with photographer assignments. Actual upload routes
independently enforce active photographer event assignment, exact batch ownership,
tenant/event scope, expiry and window status; the UI does not infer upload authority
from a JWT, filename, client role or event status. Manager/editor assignments and
owner/admin membership cannot bypass FastAPI upload authorization.

The new route exposes only POST and a fixed operation union. No client-controlled
upstream URL, query, method, header or path is accepted. Exact object keys, UUIDv4
creation identifiers, filenames, part numbers and ETags are checked. Request bodies
are limited to **4,096 actual bytes**, including streaming bodies. Photo bytes,
multipart/form-data and arbitrary forwarding commands are rejected.

Every operation, including reads, requires JSON, an exact `Origin` matching trusted
`MARATHON_WEB_ORIGIN` and the request URL origin, plus `Sec-Fetch-Site: same-origin`
when present. Forwarded hosts cannot establish trust. Responses explicitly set
`Cache-Control: no-store, private`, `Pragma: no-cache`, `Referrer-Policy: no-referrer`
and `X-Content-Type-Options: nosniff`. There are no credential-bearing redirects.

Successful upstream responses are explicitly projected onto the required fields.
Tokens, object keys, provider handles, photo identifiers and unrecognized properties
are not forwarded. Only a signing response carries its temporary HTTPS storage URL.
Failures return fixed local categories; upstream bodies and provider diagnostics are
never rendered or logged. Public validation error codes use a fixed allowlist.

No database principal, tenant context, FORCE RLS, backend authentication, assignment
policy or security grant changed. Web tests simulate authoritative API decisions;
they do not substitute for PostgreSQL authorization tests or independent security review.

## Browser/API/storage flow and multipart correctness

1. The browser keeps File references transiently and sends small JSON commands to
   the same-origin Next.js control route.
2. Next.js resolves its server-held session and calls only the existing FastAPI
   upload window/batch/session/part/completion/abort endpoints with its access token.
3. The browser receives a fresh authorized part URL and PUTs the exact original
   Blob slice directly to storage through XHR. Original bytes never enter a Next.js
   server action, the metadata handler or FastAPI.
4. A successful PUT must expose a syntactically valid storage ETag. Its original
   quotation marks are preserved. Only then is the part checkpoint saved.
5. Once every required part has a real ETag, ordered unique contiguous part numbers
   and their ETags are submitted for completion. Subsequent server reads determine
   validation results. Batch sealing is a separate explicit operation.

Slices are exactly 10 MiB except the final remainder: one byte and exactly 10 MiB
use one part; 10 MiB + 1 uses two; exactly 50 MiB uses five. Larger/empty files are
blocked. No checksum is sent as an ETag. Missing or lost ETags require a fresh signing
request and re-PUT of that same part, under the same durable session ID. Completed
parts are reused; completion retries submit the saved ordered list. Server-completed
receipts are recognized rather than uploaded again. Session GET also retains the
existing backend's pending-validation publication recovery behavior.

XHR uses `withCredentials=false`, no application authorization/custom headers,
bounded 120-second transfer timeout and signal-driven abort. No storage response
headers except ETag are read. URLs live only in transient transfer variables; they
are not stored in rows, persistence, page HTML, logs, messages or diagnostics.
The server API client also retains no-store and redirect-error behavior; upload
metadata operations use a 120-second upstream timeout and idempotent recovery.

## Recovery format, identity and cancellation

Browser localStorage uses a version-1 manifest at
`mp-upload-v1:<organization UUID>:<event UUID>`. It contains only version, context,
batch ID and file IDs. Separate per-file records contain ID, filename, size,
modification time, ordered per-slice SHA-256 hashes, completed part numbers/ETags,
whether session creation was attempted, original server expiry and explicit
cancellation intent. Saving a part checkpoint updates one file record, not all
2,000 entries. Values are projected on write and bounded/validated on read.

No original bytes, File/Blob contents, presigned URLs, application tokens, cookies
or provider upload handles are persisted. A manifest changes when the selected plan
changes; stable batch/upload UUIDv4 identifiers are saved before creation calls.
Lost creation responses therefore retry with the same IDs and source filename.
Aborted and expired sessions remain counted; no retry silently resets capacity.

On reload, the backend must authorize the exact saved batch before any saved
filenames, rows or remote results are shown. Permission, authentication, stale-state
and service failures keep recovery blocked instead of silently overwriting the
saved plan. The user can retry verification or explicitly forget local metadata;
forgetting does not abort or delete server sessions. Another organization/event
has a distinct key and cannot adopt the saved context as authority.

Reselected files must match filename, size and modification time plus SHA-256 of
**every** original slice. Same-metadata/different-byte files are rejected. Hashing
is sequential and uses at most a 10 MiB slice buffer per selection; no collection
of full originals is loaded into memory. Fingerprints are client recovery checks,
not authentication or backend acceptance checks. Changing filename/mtime creates
a distinct local selection; the UI does not guess an old receipt for it.

After reselection, live session reads/idempotent creates recheck authority and
status; unfinished parts receive fresh URLs. The server's clock decides the
original 24-hour expiry. Browser clock skew cannot extend or shorten that authority.
Pause aborts a current XHR and stops future work, without server abort. Metadata
calls already in flight are allowed to settle so creation/completion is not guessed.
Unmount aborts active XHRs, the metadata lifetime signal and queued operations.

Explicit cancellation persists its intent and waits for an active per-file operation
to settle. For attempted creation it reads the authorized complete batch before
deciding whether there is a session to abort; denial never proves absence. Existing
sessions use the existing abort endpoint, followed by a fresh batch snapshot.
An absent receipt is locally cancelled while its stable attempted ID and cancellation
intent are retained through authoritative sealing. Repeated clicks are coalesced.
An already-completed transfer is recognized; cancellation does not delete an
accepted original. Abort failures remain retryable with the same ID. A wholly
cancelled local selection can start a new plan without creating server sessions.

Limitations: local browser storage can be cleared, denied or evicted. Original
files must be reselected after reload. No cross-device/file-blob recovery is claimed.
A plan saved before batch creation cannot disclose its filenames on reload when
no authorized server batch exists; the user must explicitly forget/reselect it.
After authentication changes, recovery works only if the new live identity owns
the original batch. Active plan metadata remains local until a new batch/explicit
forgetting. A new batch archives only the earlier batch reference, with the bounded
retention and live result-review policy described below; old file fingerprints and
filenames are removed. This task does not define a new server retention/deletion policy.

Multiple tabs may repeat idempotent operations. They are not coordinated by a
cross-tab lock; same-file fingerprints and stable identifiers prevent silently
substituting a different original. Competing checkpoints can lose local progress,
requiring safe re-PUTs. Browser-storage tampering is not authorization; FastAPI and
storage completion remain authoritative. Production multi-tab/load testing is outstanding.

## Concurrency, polling, errors and batch sealing

At most **three file workers**, with one signing call and PUT at a time per worker,
run concurrently. A separate three-slot semaphore bounds metadata operations,
including cancellation. Each authorization sequence is sequential. No thousands
of simultaneous session/signing/PUT calls are launched. Rows use Map lookup; local
selection uses a metadata index and one initial capacity calculation. React updates
are throttled to 150 ms and only 50 file rows render per page.

Validation polling is **manual only**: one window read and at most one owned-batch
read per refresh. No background timer, per-file polling loop, new queue, new backend
endpoint or owner/admin-only `/pipeline-progress` call exists. P3-013 is preserved;
batch receipt counters already supply the needed validation summary, so its optional
aggregate endpoint is unnecessary here.

Creation, signing and completion follow the backend window enforcement. Closing
the window after a PUT leaves its checkpoint resumable; the browser cannot force
completion. A fresh window read updates usability state, while every backend call
still enforces live authority. Session/batch reads, abort and sealing retain the
backend's allowed closed-window behavior. Already-issued URLs may remain usable
until their short expiry after revocation/closure; API completion remains denied.

401/403/404/409/503, transport interruption, missing ETag, unavailable persistence,
expired receipts and lost responses produce fixed messages/retry or terminal state.
Authority/window/persistence failures stop additional queued work. Per-file safe
validation codes distinguish pending, accepted, duplicate, rejected and failed.

Seal is enabled only after all locally queued work and all known remote sessions
are settled. The API remains authoritative if another tab creates work: a 409
does not mark the batch sealed. A successful seal can be `processing` while
validation/downstream work continues. `completed` and `failed` batch outcomes come
from actual server responses and preserve accepted originals.

## Original implementation verification (historical)

All commands below ran locally. Focused suites use deterministic synthetic Files,
controlled clocks, in-memory API responses and fake XHR/storage; no live API,
participant dataset, database or AWS storage connection was made.

| Working directory / exact command | Final result | Exit |
|---|---|---|
| `apps/web`: `npm run typecheck` | `tsc --noEmit`, no errors | 0 |
| `apps/web`: `npm test` | **261 tests, 29 suites; 261 passed; 0 failed/cancelled/skipped/todo; 2339.875 ms** | 0 |
| `apps/web`: focused command below | **131 tests, 10 suites; 131 passed; 0 failed/cancelled/skipped/todo; 1964.822 ms** | 0 |
| `apps/web`: security command below | **61 tests, 3 suites; 61 passed; 0 failed/cancelled/skipped/todo; 1095.7384 ms** | 0 |
| `apps/web`: `npm run build` | Next.js 16.4.5 Turbopack production build; compiled in 4.2 s; TypeScript 2.6 s; generated 2/2 static pages; upload page/control route dynamic | 0 |
| root: `python scripts/check_repo.py` | `OK repository conventions, task YAML and frozen v0.2 baseline` | 0 |
| root: `git diff --check` | No whitespace errors | 0 |
| root: `git status --short` | Only intended `apps/web/` changes; uncommitted/untracked as inventoried | 0 |
| root: `git diff --stat` | Four existing files: 31 insertions, 15 deletions; new files inventoried separately | 0 |

Focused command:

```powershell
node --import ./tests/setup.mjs --test --disable-warning=ExperimentalWarning --conditions=react-server --test-reporter=spec tests/upload-control.test.ts tests/upload-engine.test.ts tests/upload-transport.test.ts tests/upload-boundary.test.ts
```

Security/tenant/privacy subset:

```powershell
node --import ./tests/setup.mjs --test --disable-warning=ExperimentalWarning --conditions=react-server --test-reporter=spec tests/upload-control.test.ts tests/upload-boundary.test.ts
```

Coverage includes existing authentication/session/API/navigation regressions;
missing/expired sessions and non-photographer roles; missing/revoked assignments,
foreign batch denial and event/organization mismatch; strict origin/UUID/body/path
validation; projection/privacy and client import graph checks; published open/closed
events; 2,000/2,001 selections and consumed remote capacity; exact slice boundaries;
real progress callbacks and quoted/unquoted/missing ETags; failed/lost/expired PUTs;
lost creation/completion responses; partial recovery, byte mismatch, stale storage,
24-hour expiry, pause/cancel/unmount races; pending/accepted/duplicate/rejected/failed
mapping; seal success/409; bounded active work; no automatic polling; accessible
closed-window SSR rendering. No inherited tests were deleted, skipped or hidden.

### Initial failures and corrections

- Initial typecheck exited 1 for nullable batch state, discriminated-union narrowing
  and literal inference; later a test-header union required explicit typing. Fixed
  the types without weakening checks. All final typecheck/build checks pass.
- Initial sandboxed `npm test` exited 1 before test execution: Windows denied Node
  worker creation with `spawn EPERM` (8 file-runner failures, no application tests
  executed). The authorized local test run outside that process restriction passed;
  subsequent final full/focused runs also passed. No tests were skipped to work around it.
- A read-only probe of the bundled webpack API initially assumed an `init` function
  that is not exported. Corrected the fixture to use its existing `webpack` export.
- The initial offline fixture bundle exited 1 because the custom TypeScript loader
  omitted its filename, causing generic TypeScript to be parsed as JSX. Supplying
  `this.resourcePath` fixed bundling; the server started successfully on loopback.
- A sandboxed read-only `Get-NetTCPConnection` check was denied. The fixture's tool
  session was stopped with Ctrl+C instead; no network/system setting was changed.

### Browser verification limitation

The isolated fixture bundles the real UploadPanel with locked dependencies and
binds only `127.0.0.1:4273`. It can select three synthetic JPEG-named Files, simulate
PUT progress, window changes and validation outcomes, and present a 390-pixel iframe
at `/mobile`. Its adapter does not make external storage requests. It is outside
the production Next.js app tree and is never imported by production code.

Reproduce with `node --conditions=react-server tests/browser/serve.ts` from
`apps/web`, then visit `http://127.0.0.1:4273/` or `/mobile`; stop with Ctrl+C.
The fixture server successfully bundled and started. **No interactive/visual browser
pass is claimed**: browser discovery returned `The browser access host is unavailable`,
and the native Chrome fallback returned `Computer Use app approval timed out`.
No app access approval was inferred or bypassed. The computer-use skill was consulted;
no successful browser interaction, screenshot, mobile observation or real sign-in
occurred. The React SSR accessibility check is automated evidence, not a substitute
for browser visual, keyboard, drag/drop or screen-reader QA. The fixture was stopped.

## External deployment readiness items

**S3 CORS remains absent in the inspected infrastructure configuration.** This task
does not change infra or authorize cloud calls. Before deployment, an independently
reviewed and separately authorized integration must configure the originals bucket
for the exact approved web origins (the deployed dashboard's configured HTTPS
origin; localhost only if separately approved for development), allow browser PUT,
allow required request headers such as `Content-Type` and any actually signed
`x-amz-*` headers, and expose **ETag**. The current web transfer adds no application
authorization or cookie header and no custom `x-amz-*` header. S3 must answer browser
preflight correctly; CORS is not an authorization grant and must not make originals
public. Do not use wildcard origins as a substitute for approved origins.

Presigned URLs expire after at most 900 seconds and never beyond session expiry.
After a failed/expired URL or unknown PUT result, request a newly authorized URL
and retry the same part to obtain a real ETag. Browser-readable ETag, actual CORS
behavior, large multipart transfers and expiry/revocation behavior still require
controlled deployed integration evidence after the necessary approvals. No Next.js
photo-byte proxy was introduced as a workaround.

**Deployed sign-in remains disabled pending a production-capable shared session
store.** The existing memory-local store is for one local Node process only.
Deployment needs shared TTL, atomic consume, revocation and protected server-side
token storage. This implementation preserves the restriction and cookie design.

Further limitations: responsive/interactive browser QA was blocked as described;
no 100 GiB real-storage bulk benchmark, deployed CORS/ETag check, multi-tab production
load test or live-Cognito demonstration was performed. Offline tests cannot establish
production upload readiness.

## Review, publication and approval status

- **Locally implemented:** web UI, metadata handler, direct multipart transport,
  versioned recovery, bounded orchestration, fixed outcomes and tests.
- **Locally tested:** the exact commands/results above and synthetic fixture bundling.
- **Not independently reviewed:** implementing-session source/security checks are not
  independent security review; no implementing session approved itself.
- **Not independently QA-approved:** independent focused QA and browser QA remain due.
- **Hosted CI outstanding:** local tests do not satisfy hosted CI for a published head.
- **Exact-head human approval outstanding:** Shaheer's final review/approval remains
  required after independent evidence and hosted CI exist. No current head is approved.
- **Not live-AWS validated; not deployed.** Separate `production_aws` approval remains
  necessary before bootstrap or deployment. No other approval gate was fabricated.

No staging, commit, push, PR creation/update, merge, fetch, rebase, reset, branch
switch, bootstrap, deployment, AWS API call, S3/IAM/RDS change, database change,
real participant data use, biometric enablement, outbound message or payment occurred.
All changes remain uncommitted for Shaheer's review on
`task/P3-016-photographer-upload`; HEAD remains
`046203f6e6c97238b1ac54b24306555e0d367601`.

P3-017 and other Phase 3 tasks were not started. The implementation stops for
Shaheer's review and the deferred independent review/QA checkpoint. No claim is
made that P3-016's release gates or all of Phase 3 are complete.

## Patch review remediation and current verification

Remediation verification completed 22 November 2026 (Asia/Karachi). The original
21 November implementation record above is retained as historical evidence.

Requested by Shaheer: two targeted findings, web-only local remediation, preserve
the existing patch and the exact branch/HEAD. Initial verification returned the
required worktree `E:/marathon/marathon_photo_app_p3_016`, branch
`task/P3-016-photographer-upload` and HEAD
`046203f6e6c97238b1ac54b24306555e0d367601`, each exit 0. `git status --short`
showed the expected existing 21-file P3-016 patch, including intent-to-add entries,
with no staged content (`git diff --cached --stat` was empty). This turn did not
repair, reset, switch, stage or discard the inherited patch. The web AGENTS rules
and installed Next.js client-component documentation were consulted again.

### Finding 1: cancellation after failed session creation

**Resolved locally.** `sessionAttempted` still records that an idempotent create was
sent, rather than falsely claiming persistence. Cancellation waits for any local
in-flight create/completion to settle, then obtains the complete successful owned
batch response through the existing metadata handler. The handler and FastAPI
continue to enforce identity, live membership/assignment, tenant/event and uploader
ownership. No status code from an abort/session request, including 403 or 404, is
interpreted as proof that the receipt is missing.

If the authorized snapshot contains the session, its authoritative state controls
the action: completed receipts retain validation outcomes; existing unfinished
sessions are aborted with the same UUID, then the batch is refreshed to remove the
stale live-session snapshot that would otherwise block sealing. A successful
snapshot without the attempted UUID permits local cancellation without attempting
to abort a nonexistent receipt. Previously observed session/part evidence cannot
be silently downgraded to absence by an inconsistent response.

Cancellation intent and the attempted UUID remain durable even when the current
snapshot has no session. This is scoped absence at that snapshot, not a claim that
an ambiguous server request can never arrive later. The existing backend serializes
batch sealing against creation using the batch lock and refuses new receipts in
sealed batches. If late creation wins, seal returns 409, the engine reloads the
authorized batch and exposes retryable cancellation for that same UUID. If sealing
wins, delayed creation cannot add a new receipt. No new UUID or create call is used
by reconciliation. Authorization/unavailability failures leave cancellation retryable
and block sealing/new-batch progression; they never become a local absence verdict.
Batch reads, abort and sealing continue to work under the existing closed-window
contract without opening the window or retrying session creation.

### Finding 2: inaccessible earlier batch results

**Resolved locally.** `newBatch()` writes a small versioned previous-batch reference
before clearing the old sealed plan. Only the batch UUID and archival timestamp are
retained, bound to the organization/event. It does not archive file names, hashes,
ETags, validation snapshots, tokens, signed URLs, provider handles or original bytes.
If archival fails, the current batch and its visible recovery state remain available.

The upload panel provides **Load / refresh previous batches**. On every invocation
it clears previously displayed review snapshots and fetches fresh batch responses
sequentially through the existing three-slot metadata semaphore and existing owned
batch endpoint. No saved identifiers or results are displayed before authorization.
Inaccessible batches remain undisplayed; authentication/service failures clear
review results. Batch/event response identity is verified. Review works after reload,
with no active recovery plan, and while another batch is transferring. It does not
replace the active plan, change upload IDs, or exceed the concurrency limit.

The previous-batch component displays authoritative accepted/pending/duplicate/
rejected/failed totals, receipt status, safe rejection codes and per-session outcomes,
paginated at 50 receipts. Since filenames are not archived and the batch contract
does not return them, older results identify receipts by upload UUID. The current
batch UUID is also visible. No new backend endpoint, schema, migration or automatic
polling loop was introduced. Refresh is manual only, at most five batch reads per
invocation, with overlapping review invocations prevented.

**Local reference retention:** at most the latest **five sealed batch references per
organization/event**, expiring **seven days from archival**. Refresh and repeated
archival before expiry do not extend the timestamp. Expired entries are discarded
and rewritten on reference read or archival; count eviction occurs on archival.
This is lazy local expiry: a closed/inactive browser cannot run cleanup, so physical
expired localStorage bytes may remain until the next reference access. No result
payload is persisted, and no server retention/deletion behavior changes. After
expiry/eviction, this minimal UI no longer discovers that batch through local history;
the backend's records remain intact. History parsing validates version, context,
UUIDs, timestamps, uniqueness and a 2,048-character limit.

### Exact remediation file inventory

These eight files changed during this remediation; the full 23-file inventory
relative to unchanged HEAD appears above.

| Path relative to `apps/web/` | Remediation |
|---|---|
| `src/lib/upload-engine.ts` | Authorized cancellation reconciliation, late-create seal recovery, result review and archival transition |
| `src/lib/upload-storage.ts` | Versioned five-reference/seven-day history with strict context/size validation |
| `src/components/UploadPanel.tsx` | Current UUID, previous-batch refresh controls and authorized review views |
| `src/components/PreviousBatchResults.tsx` | New paginated result component |
| `tests/fakes/fake-upload.ts` | Faithful missing-abort denial and sealed-batch creation behavior |
| `tests/upload-boundary.test.ts` | Rendered previous-batch outcome/accessibility regression |
| `tests/upload-remediation.test.ts` | New deterministic remediation regression suite |
| `P3-016-implementation-report.md` | Findings, resolution, inventory, verification and remaining gates |

### New regression coverage

Thirty tests were added: 29 in the new remediation suite and one rendered-result
test in the existing boundary suite. No existing assertions were weakened or skipped.

- Failed create before persistence; cancellation after that failure; successful
  sealing; reloaded cancellation intent and stable UUIDs.
- Lost create response after persistence; cancellation during in-flight successful
  and failed creation; authorization/authentication/unavailable reconciliation denial.
- Closed-window reconciliation for absent and existing sessions, with no create or
  signing call; late creation before sealing and delayed creation after sealing.
- Continuing a second batch while reviewing pending earlier results, repeated batch
  transitions, reload with and without an active plan, and manual updates for all
  five validation outcomes.
- Revocation before review and during refresh, expired authentication, wrong
  organization/event/batch, no cached-result disclosure on denial.
- Shared metadata concurrency during transfers, no automatic polling, archival
  storage failure preserving the active batch, count/TTL bounds, fixed timestamps,
  context separation, minimal non-secret persistence and malformed history rejection.
- Actual React rendering of distinct pending, accepted, duplicate, rejected and
  validation-failed receipt labels and safe rejection messages.

### Current command results

| Working directory / exact command | Current result | Exit |
|---|---|---|
| `apps/web`: `npm run typecheck` | `tsc --noEmit`; no errors | 0 |
| `apps/web`: `npm test` | **291 tests, 32 suites; 291 passed; 0 failed/cancelled/skipped/todo; 2547.7969 ms** | 0 |
| `apps/web`: remediation command below | **32 tests, 4 suites; 32 passed; 0 failed/cancelled/skipped/todo; 1629.6575 ms** | 0 |
| `apps/web`: `npm run build` | Next.js 16.4.5 production build; compilation 916 ms; TypeScript 2.7 s; 2/2 static pages; existing dynamic upload/control routes retained | 0 |
| root: `python scripts/check_repo.py` | `OK repository conventions, task YAML and frozen v0.2 baseline` | 0 |
| root: `git diff --check` | No whitespace errors | 0 |

Remediation command:

```powershell
node --import ./tests/setup.mjs --test --disable-warning=ExperimentalWarning --conditions=react-server --test-reporter=spec tests/upload-remediation.test.ts tests/upload-boundary.test.ts
```

The first sandboxed targeted run exited 1 with two `spawn EPERM` file-runner failures
before application tests executed. Running the authorized local tests with child
process spawning enabled resolved that environment restriction. The first executed
combined engine/remediation run had **74 passed / 2 failed**: cancellation aborted
correctly, but an old batch snapshot still blocked sealing. The fix reloads the
authorized batch after abort. The same 76-test run then passed completely; the final
291-test full run and 32-test remediation/rendering run above include the final fixes.
No test was skipped, assertion weakened, backend changed or new package installed.

### Remaining gates and stop state

Independent review/security review, independent QA, interactive/responsive browser
QA, hosted CI and Shaheer's exact-head human approval remain outstanding. The
previously documented browser-tool access limitation remains; this remediation used
synthetic tests and React rendering, not a browser QA pass. S3 browser CORS with ETag
exposure and the production shared session store remain external integration gates.
No live AWS/storage/Cognito validation, deployment or production readiness is claimed.

All changes remain local and uncommitted on the expected branch and unchanged HEAD.
The inherited intent-to-add index state was preserved; this turn did not stage,
commit, push, open/update a PR, merge, deploy, call AWS, change the database, send
outbound messages, use real participants or start another Phase 3 task. Work stops
for Shaheer's review of this remediation.
