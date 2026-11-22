# P3-011 implementation report

Date: 21 November 2026 (Asia/Karachi). Project owner: Shaheer Tariq.

Status: **freshness follow-up locally complete and verified**.
Independent security review, independent full QA, hosted CI and exact-head human
approval remain outstanding. Earlier passing results did not cover the defect
below and do not establish correctness of the earlier implementation.

## Starting state and scope

Independently verified before editing:

- Workspace: `E:\marathon\marathon_photo_app_p3_011`.
- Branch: `task/P3-011-match-review`.
- Initial HEAD: `15ac76a8d94f86383a7d5de7c002a815da74b128`.
- Working tree: clean, with no modified or untracked files.
- Migrations 0012/0013, their Alembic revisions, implemented P3-009/P3-010
  code/tests and the requested dependency reports/contracts are present.
- Read AGENTS.md, P3-011 task/scope, schema decisions, relevant frozen schema,
  migration grants/functions/triggers, P3-009/P3-010 reports, re-matching contract,
  v0.8 OpenAPI and actual routing, authorization, transaction and test code.
- Confirmed immutable cross-source logical uniqueness, independently evaluated
  validity, restricted internal writes, worker-only recognition functions and the
  no-op replacement of the old correction guard in migration 0012.

No migration or scope expansion was needed. No delegation or independent approval
was performed. Task YAML, AGENTS.md, dependencies, infrastructure, worker code,
existing migrations, frozen schema and frozen suites are unchanged. Models needed
no changes. Only the explicitly allowed source/documentation paths are changed.

No commit, push, PR action, merge, history rewrite, deployment, CDK bootstrap,
live AWS call, outbound message, live payment or real participant data was used.
The earlier attempt in P3-002 made no changes; this implementation uses only the
authorized P3-011 worktree.

## Exact changed-file inventory

| File | Change |
|---|---|
| `apps/api/src/marathon_api/routers/matches.py` | New event-scoped review, history, manual matching, evidence GET and bib correction API. |
| `apps/api/src/marathon_api/routers/organizer.py` | Include the new router using existing organizer registration. |
| `apps/api/src/marathon_api/schemas.py` | Strict mutation inputs, redacted views, validity flags and concurrency markers. |
| `apps/api/tests/test_match_review.py` | Real PostgreSQL behavior, concurrency, revocation, rollback, privacy and integrity tests. |
| `apps/api/tests/test_match_review_contract.py` | Additive contract preservation, strict inputs and query bounds. |
| `apps/api/tests/test_contract_v0_4.py` | Point exhaustive current runtime checks at additive v0.9, retaining prior tests. |
| `apps/api/tests/test_tenant_matrix.py` | Add every new route to existing cross-tenant/photographer coverage and expand side-effect fingerprints. |
| `apps/api/tests/p3_011_local_checks.py` | Fresh password-protected PostgreSQL 17 verification wrapper; unchanged project harness and separate worker security checks, no AWS transport. |
| `docs/api/marathon_photo_openapi_v0_9.yaml` | Additive v0.9 contract; preserve the v0.8 file and all previous implemented operations/schemas. |
| `docs/api/p3-011-runtime.md` | Runtime, transition, concurrency, security and operational contract. |
| `docs/api/P3-011-implementation-report.md` | This implementation/evidence report. |

Ignored environments and generated verification evidence are local artifacts under
`apps/api/.venv`, caches and `.storage/p3-011`; they are excluded from source delivery.

## Pre-publication freshness defect and reproduction

The review finding is confirmed in PostgreSQL 17.12. The earlier API's no-op source
UPDATE and manual/corrected-association INSERTs invoke `capture_source_evidence()`.
That calls `refresh_photo_match_validity()`, which checks existing associations and
also upserts `photo_bib_evaluations.revision`. It does not discover missing runner
associations. `schedule_bib_rematch_page()` excludes a photo when that revision
equals the event revision, so an HTTP evidence refresh could consume unfinished
discovery after a roster change.

Six real-database cases were run against the unfixed implementation: **5 failed,
1 passed, 1351 deselected, 1 warning in 24.75s**. The original association was runner
A at bib `0001`; after roster reassignment to runner B, pending reset, approval of
an unrelated manual candidate and manual creation each prevented B's discovery.
With two OCR detections, correction to a new logical target suppressed discovery
of the other bib's newly added registration. Reusing an existing target alone was
safe; reviewing it before the worker ran reproduced the same loss. Evidence stayed
immutable and every API call used restricted LOGINs and synthetic `.invalid` data.
Evidence: `.storage/p3-011/9a80fb8f6b774745b7aad77f9b34eff2/`.

For example, the reset reproduction changed `(photo evaluation, event revision)`
from `(2, 4)` to `(4, 4)` without discovering runner B. Correction/new-target and
correction/existing-target-then-review changed `(2, 3)` to `(4, 4)` while the second
bib's association remained absent. These false equalities caused the scheduler skip.

The narrow API fix keeps full discovery owned by the existing worker:

- An event-lock-protected read checks photo evaluation against event revision
  before any human path can invoke the source-evidence trigger.
- Reset/rejection can record human decisions during pending discovery. Reset
  leaves its marker and validity untouched; repeat decisions remain no-ops.
- New approvals and manual inserts return 409 while discovery is stale or missing.
  Retry after worker completion. Ineligible registrations retain their existing 404.
- Corrections change only correction fields, durable revision intent and audit.
  They never insert a logical association or invoke an HTTP validity refresh.
  The worker discovers new targets and adds existing-target evidence in its complete,
  fenced transaction. An incomplete marker is never advanced by the HTTP operation.
- The unpublished v0.9 correction response now permits `match: null` for a target
  awaiting discovery and requires `rematchPending`. Existing targets retain their
  identity/source/review and are returned with stale validity. v0.8 is unchanged.
- Correction audit identifies the detection and target registration even before a
  match exists. Corrector/time/reason stay on `detected_bibs`. Worker candidate
  creation is not misrepresented as another human decision or approval.

No direct marker/validity write, trigger disablement, fake roster/rule edit, worker
impersonation, privilege expansion, migration change or worker change is used.
A current-only trigger refresh leaves an already-completed marker unchanged; the
advisory lock prevents a new roster revision between the guard and write. Full
worker completion exposes all discovered associations and the marker atomically.

Fifteen freshness regressions cover repeated reviews, pending roster changes,
manual deferral/retry, new/existing correction targets, repeated corrections and
four actions concurrent with the worker in both lock orders. Concurrency tests
observe actual PostgreSQL lock waits and assert eventual discovery, marker safety,
old identity preservation and immutable OCR evidence. A further contract test
validates pending corrections. The old correction test retains its integrity and
eventual association assertions, with an explicit deferred response before the worker.

This follow-up changes seven existing files: `apps/api/src/marathon_api/routers/matches.py`,
`apps/api/src/marathon_api/schemas.py`, `apps/api/tests/test_match_review.py`,
`apps/api/tests/test_match_review_contract.py`, `docs/api/marathon_photo_openapi_v0_9.yaml`,
`docs/api/p3-011-runtime.md` and this report. The other four existing P3-011 files
are preserved unchanged. No extra source file or path expansion is needed.

## Routes, schemas and API contract

All routes use `/v1/organizer/events/{eventId}`:

| Method | Suffix | Result |
|---|---|---|
| GET | `/matches` | Historical/current match page, limit 1–100, default 50, UUID cursor, optional `photoId`. |
| GET | `/matches/{matchId}/history` | Trigger-created review history with the same pagination bounds. |
| POST | `/matches/{matchId}/approve` | Explicit candidate approval. |
| POST | `/matches/{matchId}/reject` | Explicit rejection. |
| POST | `/matches/{matchId}/reset` | Candidate reset and evidence evaluation. |
| POST | `/matches/manual` | Human-attributed manual candidate; 201, duplicate 409. |
| GET | `/detected-bibs/{detectedBibId}` | Original OCR/confidence and current correction state/token. |
| POST | `/detected-bibs/{detectedBibId}/correction` | Atomic correction and pending full association discovery. |

Request schemas are `MatchReviewRequest`, `ManualMatchRequest` and
`BibCorrectionRequest`, using the strict shared reason validation. Mutation
schemas forbid unknown fields and client reviewer/time/validity/source injection.
Responses are `MatchView`, `MatchList`, `MatchHistoryView`, `MatchHistoryList`,
`BibDetectionView` and `BibCorrectionView`. They exclude participant names/emails,
membership/Cognito identities, storage references, URLs and internal revision values.

`MatchView` separates review decision, active validity, validity reason,
outdated/revalidation flags and approved/current/published eligibility.
Review tokens bind displayed state, publication, event/evaluated revision and
append-only history count, detecting intervening reject/reset cycles. Correction
tokens bind immutable detection identity/evidence and current correction fields.
Neither token authenticates anyone. Generic denial/problem responses and sanitized
logging remain unchanged.

The v0.9 file preserves every previously implemented operation and every v0.8
component schema; a regression asserts this. Historical future-phase route plans
remain future-phase. See [runtime details](p3-011-runtime.md) for exact fields,
statuses, retry semantics, output ordering and operational dependencies.

## Decisions and human revalidation

Only owners/admins with live verified authority can mutate. Approval requires a
candidate, active same-event registration, current full discovery, valid evidence and agreement between
primary bib evidence and the runner. Rejected associations require reset first.
Face approvals are denied, with biometric processing disabled.

Reset records the human and reason and preserves all prior decisions/history. It
evaluates retained evidence only at an already fully evaluated revision; pending
discovery stays pending. A deactivated approval remains inactive until explicit
reset followed by fresh candidate approval. Identical decision retries by the same
reviewer/reason are no-ops and never restore eligibility. Other stale/conflicting
requests return 409.

The existing `photo_match_review_history` trigger writes initial and changed
decision history. API code does not fabricate or overwrite history rows.
Audit actions are `match.approved`, `match.rejected`, `match.reset`,
`match.manual_created` and `match.bib_corrected`; actor and resource identifiers
are recorded without free-text reasons, bibs or participant values.

## Correction and manual matching

Correction checks exact text against the event's literal alphabet, full length,
prefix/case and active same-event target bib, preserving leading zeros. Original
OCR text, confidence and geometry/source evidence remain immutable.

Conflicting approved matches must first be reset/rejected. The check includes
secondary source evidence, executes under the shared matching lock and cannot race
approval, correction or re-matching through the implemented paths. This explicitly
enforces the sequence absent from 0012's no-op correction guard.

No logical identity is repointed. A new runner receives a new bib candidate with
trigger-created evidence/history when the full worker runs. Correction reviewer,
time and reason stay on the detection, with an atomic correction audit. The old
runner row remains. An existing target retains its source, reviewer and decision.
The correction revision immediately invalidates freshness; the worker asynchronously
discovers all bib associations and source evidence.
No approval is copied between runners or restored automatically from an inactive
state. Durable revision/publication work and correction/audit commit atomically.

Manual creation at a current full evaluation uses the existing app-role INSERT grant and trigger path,
with mandatory human reviewer, candidate state and same-event photo/active runner.
Cross-source logical uniqueness rejects duplicates atomically. Stale/missing full
discovery returns 409 before INSERT. It never calls
the bib/face-only worker contribution function or changes its permissions.

## Migration compatibility, locking and security

Migration 0012's logical key, immutable identity, source evidence, current view,
validity history and worker privileges are unchanged. API code has no direct
internal validity/evidence write grant. Reasserting `source_kind=source_kind`
uses the retained source-column UPDATE privilege and existing idempotent
`capture_source_evidence` trigger to evaluate evidence only after an event-lock-protected
current-discovery check. A pending reset skips this trigger. This
explicit mechanism needs independent security review; no additional grant or
worker impersonation is used.

Each operation reuses `staff_transaction`: identity-ticket user lock, active
organization and membership locks, event check, then the exact 0012 event advisory
lock before resource locks. Authenticated discovery alone never authorizes a write.
Tenant context and authorization remain inside the mutation/audit transaction.
Revocation either precedes authorization or waits until the mutation commits.
READ COMMITTED, existing bounded waits/admission and root transaction protections
are required. Registrations/rules are read without row locks under the advisory
lock, avoiding inversion with their existing mutation triggers. Later edits
invalidate the event revision before their own commit.

FORCE RLS, restricted app/identity LOGINs, unsafe-credential rejection and existing
worker/cleanup security checks remain intact. Failure rolls back mutation,
history, validity events, revision/publication work and audit together. All new
routes participate in the exhaustive two-tenant negative/no-side-effect matrix.

## Verification and actual outcomes

| Check | Result |
|---|---|
| Locked/offline environment preparation | uv 0.9.10, Python 3.13.17, 82 locked packages; no dependency file changes. One existing cross-volume hardlink warning caused uv to copy files. |
| Ruff format: `apps/api scripts db/migrations` | Pass; 128 files already formatted. |
| Ruff lint: same scope | Pass. |
| Strict mypy: `apps/api/src` | Pass; 55 source files. |
| `python scripts/check_repo.py` | Pass; repository conventions, task YAML and frozen v0.2 hashes. |
| Follow-up focused P3-011 behavior/security/contract run | 62 passed, 1305 deselected, 1 warning in 181.70s (0:03:01); disposable database/LOGIN cleanup and cluster shutdown verified. |
| Original standalone contract/inventory checks (before this follow-up) | 6 passed, 5 deselected, 1 warning in 2.08s; current contract coverage is included in the follow-up focused/full runs. |
| Follow-up worker security suite | 61 passed in 22.28s; disposable database/LOGIN cleanup and cluster shutdown verified. |
| Follow-up unchanged `uv run --project apps/api python scripts/db.py test` | 1364 passed, 3 skipped, 54 warnings, 72 subtests passed in 1452.20s (0:24:12); exit 0, disposable database/LOGIN cleanup verified and cluster stopped. |
| Focused freshness regressions and concurrent worker activity | 15 passed, 1352 deselected, 1 warning in 52.00s; cleanup and shutdown verified. |
| Frozen SQL and numbered migration suites | All six original suites and all 13 numbered SQL suites passed within each full/focused harness invocation. |
| Final scope/frozen/history and Git whitespace check | Pass; 11 changed files within allowed paths, branch/HEAD unchanged, protected paths unchanged, `git diff --check` clean. |

All database checks use actual PostgreSQL 17.12 with generated restricted LOGINs,
SCRAM authentication, loopback-only dynamically chosen ports and exclusively owned
`marathon_photo_test_*` databases. No development or production database is used.
Each cluster is stopped in `finally`. Tests use synthetic `.invalid` identities,
images and provider transports. The wrapper removes inherited Marathon/AWS
configuration, disables metadata credentials, supplies absent AWS config files and
blocks botocore HTTP for harness children. Live S3/Rekognition tests are unauthorized.

Follow-up evidence: focused `.storage/p3-011/9e133087a6da4041be07dc0e92cafb8f/`,
worker security `.storage/p3-011/4d20670717cb4ce38b869412c1eda5ce/`, full harness
`.storage/p3-011/00995cd25ad4401c8a8c42a5bee1e4c4/`, and freshness-only
`.storage/p3-011/03a77cae2fbb45969fa24320bd9a23fc/`.

The first post-fix focused run had 51 passed, 1 failed, 1305 deselected and 1 warning
in 136.24s. The new freshness check preceded registration eligibility, changing an
inactive registration's expected 404 to 409. Registration eligibility was moved
before the freshness refusal; the original assertion remains intact and passes in
the final 62-case run. Its evidence is `.storage/p3-011/9c9df149ca54445b92a9ec47f42c072e/`.

The first focused probe had two new test setup failures (publication fixture lacked
its mandatory timestamp; rollback test expected propagation instead of the existing
HTTP error response). Both were corrected while retaining their assertions. Its
result was 26 passed, 2 failed, 1305 deselected, 1 warning in 79.07s. The wrapper's
summary reader also needed Windows output encoding handling; the cluster was still
stopped. Preliminary lint/type issues were fixed. None of these attempts is claimed
as a passing final verification. An intermediate focused run also passed 38 tests
in 98.45s before the final expansion. No existing tests were removed, skipped,
weakened or suppressed.

The final three expected skips are the owner-gated live DetectText probe, the
owner-gated live S3 probe and unavailable Windows symlink creation. The 54 warnings
are the existing Starlette/httpx deprecation and Alembic path-separator deprecations.
No warning suppression was added. These skip/warning counts match the recorded
P3-010 dependency baseline. The earlier uncorrected full result was 1348 passed and
72 subtests in 1286.04s. Its 46 P3-011 cases missed the confirmed freshness defect;
the earlier focused result (46 passed) and security result (61 passed) are historical
evidence, not final verification of this follow-up. No additional unmodified-initial-tree
full run was performed. Final follow-up outcomes are recorded separately.

The completed follow-up full run adds all 16 new cases to the earlier 1348-test
result: 1364 passing tests with the same 3 expected skips, 54 existing warnings and
72 passing subtests. No final existing or newly introduced failure remains. The
initial five intentional reproduction failures and the corrected 404/409 ordering
regression are reported above rather than hidden or treated as passing attempts.

## Limits, proposed additional changes and release gates

The existing trusted event-scoped recovery/publication worker must run for durable
asynchronous re-matching for every correction. New approvals and manual inserts
also wait for full discovery to be current. Failed/dead-letter OCR needs existing
trusted recovery before those mutations can proceed. No AWS
queue invocation or scheduling activation is introduced. Current correction fields
hold the latest correction; this task adds no general correction-history table.
Manual duplicate requests return 409. Identical old approval retries remain no-ops,
so clients must inspect validity and explicitly reset/reapprove when required.
Read operations use the same strong authority guard and serialize per organization;
contention can return 503. Pagination is UUID order, not chronological history order.

The API fix prevents new false freshness markers from these HTTP paths; it does not
change the coupled SQL function globally or repair previously persisted false
markers. No external development/production database was inspected or modified.
Any recovery of data produced by an earlier implementation would need separately
scoped trusted re-matching. The guard relies on the existing worker's complete,
atomic evaluation protocol; callers outside this API must preserve that protocol.

No additional schema/grant/path change is required for the implemented capabilities.
Future biometric processing, participant access, publication, AWS activation,
retention/deletion policy or provider/payment work remains separately scoped/gated.
No live OCR accuracy, provider performance or production readiness is asserted.

Outstanding: `schema_or_security_invariant` approval, independent security review,
independent full QA, hosted CI and exact-head final human approval from Shaheer.
This implementing session's checks do not satisfy independent approval/QA. The
eventual approval must reference the later committed implementation SHA; the current
base SHA alone cannot approve these uncommitted changes. Shaheer retains staging,
commit, push and draft-PR creation. No merge is authorized.

## Final Git diff summary

Eleven source/documentation files: four modified and seven new, all listed above.
Total delivered diff: 8816 insertions and 3 deletions,
including the seven files absent from the starting HEAD. This follow-up modifies
seven existing P3-011 files; the other four match the prior source manifest exactly.
No staging or commit was performed.

Final branch remains `task/P3-011-match-review`; HEAD remains
`15ac76a8d94f86383a7d5de7c002a815da74b128`. Allowed-path reconciliation and
`git diff --check` pass. Protected schema, six frozen suites, existing migrations,
worker implementation, scripts, infrastructure, task YAML and AGENTS.md have no
Git differences from the verified starting HEAD. Current source hashes and
inventory are recorded in ignored `.storage/p3-011/final-source-manifest.json`.
