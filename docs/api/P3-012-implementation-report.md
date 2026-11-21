# P3-012 implementation report

Date: 21 November 2026 (Asia/Karachi). Project owner: Shaheer Tariq.
Status: **locally complete and verified**, including the scope-metadata review correction.
The original full PostgreSQL result is carried forward; this follow-up reran contract/static checks.
Independent review/QA, hosted CI and exact-head human approval remain outstanding.

## Workspace, authority and dependency

The mandatory read-only checks passed before any project modification:

- Canonical worktree: `E:\marathon\marathon_photo_app_p3_012`.
- Branch: `task/P3-012-photo-publication`.
- Initial and unchanged HEAD: `7e8ca8487b8f522bd4a09455048f78593a1ff320`.
- Starting `git status --short`: empty, with no staged or untracked files.
- Present: P3-008 previews, P3-009 OCR/matching, P3-010 lifecycle/cleanup,
  P3-011 match review/bib correction, migrations through 0013 and OpenAPI v0.9.

The session initially opened in P3-002. After reading the supplied attachment,
all intended-workspace checks and implementation commands used P3-012. No other
worktree was modified. The formal dependency in unchanged `tasks/P3-012.yaml`
remains `[P3-008]`; P3-011 is the intentional stacked development base, not a new
mandatory task dependency. No Git publishing or cloud operation was performed.

Inspected AGENTS.md, task specifications, schema decisions, frozen schema, SRS
v1.0 (including FR-ORG-06), current architecture, P3-007/008/009/010/011 runtime
and implementation evidence, OpenAPI v0.9, actual authorization/audit/organizer/
preview/matching code, processing workers, relevant migration functions/triggers,
SQLAlchemy mappings and the real PostgreSQL/contract/security test infrastructure.

The timestamp policy was genuinely unspecified in those sources: the frozen
photo CHECK only requires a non-null timestamp when published, and v0.9 only
specifies server time when publishing. Implementation paused without modifications
until Shaheer explicitly approved Option 1 in the active conversation. That
decision is the authoritative P3-012 policy recorded below. No other material
product decision, migration or scope expansion was needed.

## Exact changed-file inventory

| Path | Change |
|---|---|
| `apps/api/src/marathon_api/routers/organizer.py` | Register the publication router under the existing `/v1/organizer` prefix. |
| `apps/api/src/marathon_api/routers/publication.py` | Individual/bulk publication, same-transaction authorization, preview readiness, sorted photo locks and audit. |
| `apps/api/src/marathon_api/schemas.py` | Strict publication inputs and bounded, duplicate-checked UUID collection. |
| `apps/api/tests/test_contract_v0_4.py` | Point the existing current-runtime inventory/payload tests at additive v0.10. |
| `apps/api/tests/test_tenant_matrix.py` | Both routes in exhaustive two-tenant/role denials; include photos in no-side-effect fingerprints. |
| `apps/api/tests/test_photo_publication.py` | PostgreSQL transitions/timestamps, worker readiness, bulk atomicity, authorization, concurrency, auditing and P3-011 compatibility. |
| `apps/api/tests/test_photo_publication_contract.py` | Contract preservation/reproducibility, runtime 204 responses and strict bounded inputs. |
| `apps/api/tests/p3_012_local_checks.py` | Adapt the existing local PostgreSQL 17 wrapper to this task; isolated cluster, original harness, AWS HTTP denial and cleanup checks. |
| `docs/api/marathon_photo_openapi_v0_10.yaml` | Additive v0.10 contract. |
| `docs/api/update_p3_012_contract.py` | Reproducible generator from preserved v0.9. |
| `docs/api/p3-012-runtime.md` | Full runtime contract, timestamp source, limits, readiness, transactions and release boundaries. |
| `docs/api/P3-012-implementation-report.md` | This implementation, evidence and handoff report. |

All 12 source/documentation files are inside the task's four allowed paths.
Ignored locked environment/cache artifacts are local verification prerequisites.
Clusters, private setup/output logs and hash manifests are under the allowed
`apps/api/tests/.storage/p3-012/` subtree and excluded from source delivery.
No manifest/lockfile dependency change was made.

## Implemented API and timestamp behavior

`PATCH /v1/organizer/events/{eventId}/photos/{photoId}` implements the previously
planned operation. Required input: `publicationStatus` in hidden/review/published.
Success is exactly **204 No Content**, without a response body or new view model.
Existing documented errors are preserved. All six genuine transitions are allowed.
Unknown mutation fields and client-controlled timestamps/identity/scope/keys are
rejected. A photograph must belong to the authorized tenant and selected event.

`PATCH /v1/organizer/events/{eventId}/photos/publication` takes the same status and
1-100 distinct UUID `photoIds`. It returns 204 without a body. The static route is
registered before the dynamic UUID route. Empty/oversized/malformed/duplicate
collections return sanitized 422. UUID-equivalent spellings are duplicates.
Missing and out-of-event/tenant photographs return generic 404. All requested
photos are checked before any update, and any failure rolls back the whole batch.
The 100-photo bound follows existing 100-row organizer/rematch/recovery work and
bounds locks, derivative validation and audit writes under current timeouts.

Approved timestamp source: Shaheer's explicit Option 1 continuation decision,
21 November 2026. On each genuine transition to published, PostgreSQL
`clock_timestamp()` supplies fresh trusted time. Transitions to hidden/review set
`published_at=NULL`. Republication obtains a fresh timestamp. Identical-state
requests perform no photo UPDATE or audit, preserving timestamp and row version;
unchanged photos in mixed batches retain their existing timestamp too. The frozen
CHECK is preserved and client timestamps are never accepted. Existing audit history
retains genuine transitions after the photo's current timestamp is cleared.

## Preview completion and failure safety

Only genuine publication transitions need preview validation. Require the exact
tenant/event/photo's completed `preview` job with positive version and finish time,
plus both required variant rows. Reuse P3-008 `valid_variant` for kind, scoped
private derivative key grammar, positive dimensions, exact 500px thumbnail/960px
preview long edges and supported watermark v1. Original/wrong-kind/wrong-scope/
malformed keys, invalid dimensions/version or missing derivative evidence deny
publication with generic 409 and preserve status, timestamp, row version and audit.

Queued/running/failed/dead-letter jobs, another kind's completion, wrong-scope jobs
and merely uploaded derivative objects cannot establish readiness. Consistent
with P3-008's immutable v1 pair and preview URL route, an existing completed
preview version remains usable during a later rerun. Whole-photo processing status
also covers OCR and is not used as a preview completion proxy. No approved match
is required. Hiding/review and no-op requests need no preview completion.

P3-008 already strips metadata from generated bytes and commits both variants and
job completion atomically under a photo lock. The API validates persisted evidence,
without live object inspection, storage/SDK calls or network I/O. Physical object
availability remains the existing worker/storage/delivery responsibility.

## Authorization, auditing and concurrency

Reuse verified Cognito subject resolution, server-derived organization/event scope,
`staff_transaction`, event review authorization and restricted app/identity LOGINs.
Identity-ticket user, active organization and owner/admin membership checks/locks
remain valid through mutation, audit and transaction commit. Owners/admins have
organization-wide event authority under the existing model. Photographers, viewers,
billing-only members, withdrawn membership/user/organization authority and forged
identifiers receive no publication rights. Tenant context is transaction-local;
FORCE RLS and credential/startup protections remain intact.

Lock order is the existing authority guard, event SHARE, then requested photos in
ascending UUID order (`ORDER BY id FOR UPDATE`). READ COMMITTED is required so a
separate readiness query after waiting observes committed worker results. No job
lock follows a photo lock: workers lock job then photo, so taking a job lock here
would invert their order. Publication never requests matching advisory locks or
writes recognition resources. Bounded admission/lock/statement behavior is retained.

Bulk work uses set-based photo selection, readiness selection and UPDATE, followed
by at most 100 existing audit inserts. Each genuine change records
`photo.publication_changed`, resource type photo, actor/tenant/event/photo and safe
from/to status tokens through `record_audit`. No duplicate no-op audit, original
key, signed URL, token, participant PII, credential or SQL diagnostic is recorded.
An audit failure, including a second bulk audit failure, rolls back every update
and all earlier audit inserts. No locks are held across provider/network calls.

## P3-011 and contract preservation

Publication only changes the photo publication input to current match eligibility.
Current active human-approved matches can be eligible when published; hidden/review
photos cannot. Rejected, candidate, stale, inactive and invalidated approvals stay
ineligible. Publishing does not approve or revalidate a match. Evidence, correction
fields, decisions, review/validity history and background-discovery markers are
untouched. No participant session, payment or download entitlement is created.
Existing P3-011 routes, source fixes and regression tests remain unchanged.

OpenAPI v0.9 is byte-preserved. The reproducible additive v0.10 generator preserves
every previously implemented operation and component schema. Only the planned
individual PATCH is marked implemented, and the static bulk PATCH is added. All
unrelated future operations keep their prior availability. Individual response
compatibility, runtime inventory, request bounds and reproducibility are tested.

## Verification environment and commands

Commands run from the P3-012 root. `uv` is the existing absolute executable at
`C:\Users\hp\AppData\Local\Python\pythoncore-3.13-64\Scripts\uv.exe`,
version 0.9.10. The locked API environment uses Python 3.13.17.

| Command | Observed result |
|---|---|
| `uv sync --project apps/api --locked --offline --python <existing Python 3.13>` | 82 locked packages installed; no manifest/lock changes. Existing cross-volume hardlink warning caused copies. |
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations` | Pass; 132 files already formatted. |
| `uv run --project apps/api ruff check apps/api scripts db/migrations` | Pass. |
| `uv run --project apps/api mypy --strict apps/api/src` | Pass; 56 source files. |
| `uv run --project apps/api python scripts/check_repo.py` | Pass; repository/task conventions and frozen v0.2 hashes. |
| Standalone new/current route contract subset | 8 passed, 6 deselected, 1 existing warning in 4.94s. |
| `uv run --project apps/api python apps/api/tests/p3_012_local_checks.py --focused` | 142 passed, 1315 deselected, 8 warnings, 72 subtests passed in 208.94s. |
| `uv run --project apps/api python apps/api/tests/p3_012_local_checks.py --worker-security` | 61 passed in 20.80s. |
| `uv run --project apps/api python -m pytest -q apps/api/tests/test_photo_publication_contract.py` after generator formatting | 6 passed, 1 existing warning in 1.91s. |
| Additional Ruff check/format check for `docs/api/update_p3_012_contract.py` | Both pass after correcting long documentation strings; generated contract unchanged. |
| `uv run --project apps/api python apps/api/tests/p3_012_local_checks.py` | 1459 passed, 3 skipped, 54 warnings, 72 subtests passed in 1658.86s (0:27:38); exit 0. |
| `git diff --check` and allowed/protected-path comparison | Pass; 12 files within allowed paths, protected files unchanged, no staged changes. |

The wrapper invokes the required unchanged
`uv run --project apps/api python scripts/db.py test` inside a fresh PostgreSQL
17.12 cluster. It supplies generated SCRAM credentials, loopback-only random port,
absent AWS config/credential files, disabled metadata credentials and a botocore
HTTP-denial guard. Existing destructive harness work is confined to the newly
created `marathon_photo_test_*` database. No development/production database is
used. The wrapper checks generated database/LOGIN cleanup and stops its cluster
in `finally`. SQL authorization/integrity queries use real PostgreSQL, never mocks
or SQLite. Storage/recognition transports and identities are synthetic.

Evidence directories under `apps/api/tests/.storage/p3-012/`:

- Focused: `18480eb326c14325b564c916f7a53e15/`.
- Worker security: `d8c9064c86f9493b8ac66f4198f479c2/`.
- Full harness: `2ea2134b6f844c4aa7f52e8d8f7018e6/`.

All six original frozen SQL suites and all 13 numbered migration SQL suites passed
in both focused and full harness runs. Worker security has no failures/skips/warnings.
The focused API run has no failures/skips. Full verification has zero failures,
three expected skips and 54 existing warnings: Starlette/httpx and Alembic
path-separator deprecations. The exact skips are the owner-gated live DetectText
probe, owner-gated live S3 probe and unavailable Windows symlink creation. No test
was deleted, weakened, newly skipped or suppressed. Both API harness runs and the
separate worker-security run verified disposable database/LOGIN cleanup and stopped
their isolated clusters. No separate full run of the unmodified initial tree was
executed; earlier dependency reports remain historical evidence.

The focused run collected before the five final wrong-job/concurrent-individual/
mixed-bulk no-op cases were added. Those cases belong to the full run, not its
142-test result. Final P3-012 test collection contains 95 cases.

## Defects, corrected attempts and remaining work

Initial new-test lint found import ordering, long SQL strings and an unused loop
variable; corrected and final required lint passes. Additional generator-only
lint found 14 overlong documentation strings outside the required Ruff scope;
corrected without changing the generated contract, then its six contract tests
passed again. A wrong-kind synthetic job fixture was corrected before execution
to use processing version 2, avoiding conflict with the existing bib_ocr job.
No existing product defect was changed. No runtime/SQL regression test failed
in the focused or final full verification. The initial required Ruff attempt had
15 findings; import/format corrections left one long SQL line, then final lint
passed. All failed or superseded check attempts above are distinguished from the
passing final evidence. Git emitted informational CRLF-to-LF normalization warnings
on some working files; whitespace validation passes.

One collection-only command without elevated filesystem access failed while uv
opened its cache; retry with authorized access collected 95 tests. One attempt to
save the ignored source manifest failed on the session's default writable-root
restriction; retry saved it in the authorized P3-012 test subtree. Neither attempt
ran tests or modified source. Source writes/verification use the intended P3-012
worktree with filesystem escalation because this session initially opened P3-002.
No automatic approval rejection or user-permission blocker occurred.

No new migration, worker/grant/model/infrastructure/dependency/frontend/task change
is proposed. There are no unanswered product decisions after the explicit timestamp
approval. Persisted readiness relies on the existing restricted worker protocol;
no live provider availability, load performance or deployment readiness is claimed.

Independent review and focused QA remain required for this substantive task; any
required security review is independent of this implementing session. Hosted
GitHub CI has not been run for these uncommitted changes. Final human approval
must reference the eventual exact committed head; the unchanged base SHA cannot
approve an uncommitted diff. No independent approval, merge approval or Phase 3
completion is asserted. Task release gates remain unchanged. Shaheer retains
staging, commit, push, draft PR and final review decisions. No AWS bootstrap,
deployment, worker/schedule activation, live API call, real participant data,
outbound message, biometric processing or live payment occurred.

## Original implementation Git reconciliation

This section records the original handoff. The review follow-up below supersedes
its source-hash, index-state and diff-total statements for the current candidate.

Original handoff branch: `task/P3-012-photo-publication`. HEAD remained exactly
`7e8ca8487b8f522bd4a09455048f78593a1ff320`. Four tracked files are modified and
eight new files are untracked, all listed in the inventory above. The index is
empty; no staging or commit was performed.

Protected schema v0.2, all six frozen SQL suites, existing numbered SQL/Alembic
migrations, models, workers, storage, infrastructure, frontend, scripts, task YAML,
AGENTS.md, dependencies/lockfiles and OpenAPI v0.9 have no differences from the
starting HEAD. Every changed/untracked source file passes the allowed-path check.
The ten changed Python/YAML source hashes match the verified source manifest under
`apps/api/tests/.storage/p3-012/verification-source-manifest.json`. The generator's
only edit after that run began wrapped literals; its generated output remained
identical and its six contract tests passed again. Runtime/test sources remained
unchanged throughout full verification.

Complete diff, including untracked files: **12 files changed, 8171
insertions(+), 3 deletions(-)**. Ordinary `git diff --stat` reports only the four
tracked files (40 insertions, 3 deletions); the complete count also includes all
eight new files without staging them. `git diff --check` passes.

P3-012 is locally implemented and verified. No local implementation blocker or
unanswered product decision remains. Independent review/QA, hosted CI and
exact-head human approval remain outstanding. No deployment or publishing action
was performed. Stop here for Shaheer's review.


## Independent static-review finding and correction

The independent static review reported by Shaheer identified incorrect
`x-scope-source` metadata on both publication operations in v0.10. The generator
inherited wording requiring a same-event assignment from the planned v0.9 route.
Existing `authorize_event(..., "review")` grants active organization owners/admins
organization-wide authority over events in their organization, without a separate
event assignment. This was a documentation inconsistency, not a runtime
authorization change or a new product/security policy. The reported review finding
does not constitute independent approval of the complete implementation.

The generator now overrides that metadata before copying the individual operation
for bulk publication. Both descriptions explicitly require verified staff identity,
an active application user, organization and owner/admin membership; state that
no separate owner/admin event assignment is required; and retain organization/event/
photo isolation and the rule that selectors never grant permission. Two new
parameterized assertions cover both endpoints, including their owner/admin roles
and empty event-role requirements. Generated v0.10 changed semantically only in
those two metadata fields. Frozen v0.9 is byte-for-byte unchanged.

Exact files changed during this follow-up:

1. `docs/api/update_p3_012_contract.py`: correct the inherited scope description.
2. `docs/api/marathon_photo_openapi_v0_10.yaml`: regenerate the two metadata fields.
3. `apps/api/tests/test_photo_publication_contract.py`: assert correct scope and
   role metadata for individual and bulk publication.
4. `apps/api/tests/test_photo_publication.py`: wrap one existing overlong SQL
   fixture string as adjacent literals, preserving its exact value and behavior.
5. `docs/api/P3-012-implementation-report.md`: record this finding, correction,
   verification, carried-forward evidence and current Git state.

The first new regression run intentionally reproduced both endpoints' incorrect
scope text: 2 failed, 6 deselected, 1 existing warning in 0.99s. After regeneration,
the final contract run passed. The first follow-up lint rerun also exposed one
pre-existing E501 finding in the wrong-job fixture: the earlier final fixture edit
expanded its SQL string after the last lint run. The prior handoff's lint claim
did not cover that edit. The string is now wrapped without changing its value;
final lint and formatting pass. No runtime, authorization, schema, migration,
worker or dependency code changed. The original 95 P3-012 cases plus these two
scope assertions make 97 cases; the two new cases were exercised by this follow-up
contract run, not by the original full PostgreSQL run.

The exact final contract command, using the same uv executable/environment above:

```powershell
uv run --project apps/api python -m pytest -q apps/api/tests/test_photo_publication_contract.py apps/api/tests/test_match_review_contract.py apps/api/tests/test_preview_contract.py apps/api/tests/test_upload_contract.py apps/api/tests/test_validation_contract.py apps/api/tests/test_contract_v0_4.py docs/api/tests -k 'not public_query_boundaries_match_documented_behavior and not phase_2_payloads_match_v0_4'
```

| Follow-up verification | Result |
|---|---|
| Contract command above | 34 passed, 2 deselected, 1 warning, 72 subtests passed in 8.12s; zero failures/skips. |
| `uv run --project apps/api ruff format --check apps/api scripts db/migrations docs/api/update_p3_012_contract.py` | Pass; 133 files already formatted. |
| `uv run --project apps/api ruff check apps/api scripts db/migrations docs/api/update_p3_012_contract.py` | Final pass after the fixture-string wrap; first attempt had one E501 finding. |
| `uv run --project apps/api mypy --strict apps/api/src` | Pass; 56 source files. |
| `uv run --project apps/api python scripts/check_repo.py` | Pass; repository/task conventions and frozen v0.2 baseline. |
| `git diff --check` | Pass. |
| Semantic v0.10 comparison | Removing only the two scope fields yields the identical pre/post contract hash. |
| Scope, runtime/protected-file and index-state comparison | Exactly the five files above changed; all other files, v0.9 and existing index intent entries preserved. |

The contract warning is the existing Starlette/httpx deprecation. The two explicit
deselections are the database-backed public-boundary and Phase 2 payload contract
tests; these were covered by the earlier full harness. No test was newly skipped,
weakened or suppressed to pass. The intentional reproduction and first lint failure
are superseded by the passing final results above.

**The full PostgreSQL suite was not rerun for this documentation/test-only
correction.** Its previous result is carried forward: 1459 passed, 3 expected
skips, 54 warnings and 72 passing subtests in 1658.86s. The earlier separate worker
security result (61 passed) is also carried forward, not newly executed. No database
query, test cluster, provider call or AWS operation was needed in this follow-up.
The SQL-string wrap preserves the test's parsed value; runtime/security/schema and
worker files are unchanged. The new metadata assertions and contract reproducibility
were verified directly in the final contract run.

The branch remains `task/P3-012-photo-publication`; HEAD remains
`7e8ca8487b8f522bd4a09455048f78593a1ff320`. Existing intent-to-add entries were
already present at the start of this follow-up and were preserved. The cached
content diff remains empty. No staging, commit, push, PR, merge, deployment or AWS
call was performed. Complete current patch against HEAD: **12 files changed,
8283 insertions(+), 3 deletions(-)**, all within
P3-012's allowed paths. Independent review/QA, hosted CI and exact-head human
approval remain outstanding. Stop after this verification for Shaheer's review.
