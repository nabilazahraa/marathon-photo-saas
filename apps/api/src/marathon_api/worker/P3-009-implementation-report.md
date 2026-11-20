# P3-009 local implementation report

Date: 21 November 2026 (Asia/Karachi). Owner: Shaheer Tariq.
Repository: nabilazahraa/marathon-photo-saas.
Worktree: `E:/marathon/marathon_photo_app_p3_009`.
Branch: `task/P3-009-bib-ocr`.
Original base and unchanged Git HEAD: `ae5bc8abf9bc686132d50b701686c11dd0b451c8`.

Status: implemented and locally verified; all three implementation blockers resolved.
Independent review/QA, hosted CI and exact-head release approval remain outstanding.
Shaheer Tariq explicitly authorized the bounded expansion to resolve all three
previously reported blockers in the active conversation on 21 November 2026.
That authorization covers implementation, not independent security/schema approval,
independent QA, hosted CI, exact-head human approval or deployment. None is asserted.
No commit, push, PR, merge, deployment, live AWS call, real participant data or outbound
message was made. The existing nine-file implementation was preserved and extended;
a byte/hash snapshot is retained in ignored `.storage/p3-009/expansion-baseline/`.
`tasks/P3-009.yaml` remains unchanged because tasks/ was not added to the allowed scope.

## Exact changed-file inventory

23 changed files relative to the original base (12 added, 11 modified):

| File | Change and purpose |
| --- | --- |
| `apps/api/src/marathon_api/routers/roster.py` | Modified: one best-effort post-commit control publication |
| `apps/api/src/marathon_api/worker/recognition.py` | Added: isolated DetectText protocol, adapter and bounded canonical detections |
| `apps/api/src/marathon_api/worker/bib_ocr.py` | Added: rules, sanitized recognition image, immutable snapshots and fenced roster matching |
| `apps/api/src/marathon_api/worker/bib_rematch.py` | Added: bounded scheduling, durable publishing and security startup checks |
| `apps/api/src/marathon_api/worker/contracts.py` | Modified: typed processing failure and fixed error-code contract |
| `apps/api/src/marathon_api/worker/runtime.py` | Modified: safe typed failure handling within existing retries/fencing |
| `apps/api/src/marathon_api/worker/lambda_handler.py` | Modified: install isolated OCR processor in existing Lambda pipeline |
| `apps/api/src/marathon_api/worker/pipeline.py` | Modified: scoped rematch-control and DLQ dispatch |
| `apps/api/src/marathon_api/worker/publication.py` | Modified: recover durable rematch-control publications |
| `apps/api/src/marathon_api/worker/P3-009-implementation-report.md` | Added: implementation, verification, security and release evidence |
| `apps/api/tests/test_bib_ocr.py` | Added: synthetic adapter/rules/image and real PostgreSQL OCR/fencing regressions |
| `apps/api/tests/test_bib_rematching.py` | Added: imports, validity, sources, concurrency, recovery, large events and security |
| `apps/api/tests/test_migration_0012.py` | Added: populated upgrade, replay, conflict refusal and late transactional rollback |
| `apps/api/tests/test_recognition_integration.py` | Added: separately authorized, opt-in synthetic live DetectText probe |
| `apps/api/tests/test_previews.py` | Modified: existing Lambda registration expectation includes OCR |
| `db/migrations/0012_bib_matching.sql` | Added: forward-only matching validity, evidence, uniqueness and scheduling boundary |
| `db/migrations/versions/0012_bib_matching.py` | Added: explicit Alembic revision after 0011 |
| `db/tests/70_staff_onboarding.sql` | Modified: current-head stamp assertion accepts 0012 |
| `db/tests/80_mutation_identity_guard.sql` | Modified: current-head stamp assertion accepts 0012 |
| `db/tests/100_worker_event_controls.sql` | Modified: corrected bib preserves approval/history while hiding current eligibility |
| `db/tests/120_bib_matching.sql` | Added: current-head RLS, scoped grants, owner and missing-context checks |
| `db/tests/test_worker_event_controls.py` | Modified: current-head security regression expectations for preserved decisions and immutable logical identity |
| `docs/api/p3-009-bib-rematching.md` | Added: current-match, async workflow, security and upgrade contract |

All source changes are within the original paths or the explicit expansion:
new migrations/tests, the existing roster writer and docs/api. Frozen v0.2,
its six SQL suites, migrations 0001-0011, infrastructure, dependency manifests and
unrelated feature branches remain unchanged. Generated environments, logs and
local test clusters are ignored verification artifacts.

## Preserved recognition behavior

1. `RekognitionRecognition` receives an injected SDK client and exposes only
   `detect_text(Image={"Bytes": image})`. Importing the module does not initialize
   credentials, contact AWS or open a database. Lambda uses the existing standard
   SDK credential chain, regional settings, bounded timeouts/retries and disabled
   configured endpoint overrides. Tests use synthetic transport or Stubber.
2. The original is read through the existing organization/event-scoped S3 adapter,
   checked against its persisted SHA-256, and validated as a complete JPEG. A fresh
   oriented JPEG is generated in memory with no source metadata. Its long edge is
   at most 4096 pixels; it is reduced further if necessary to fit the 5 MiB Bytes
   limit documented in the [AWS Image API](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_Image.html).
   The original is never rewritten or exposed. Geometry is relative to this
   oriented recognition image.
3. Event alphabets are literal character sets, never regexes. Length includes the
   optional prefix; prefix/case/leading zeros remain exact strings. Migration 0010
   provides digits-only, length 1-6 defaults. A missing mandatory controls row
   fails closed. No substring extraction, integer conversion, case folding,
   whitespace repair or ambiguous-character substitution manufactures a bib.
4. The adapter validates bounded WORD/LINE output, text, IDs, confidence and
   geometry. Null line parents and finite coordinates outside image edges are
   preserved per the [AWS bounding-box contract](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_BoundingBox.html)
   and [TextDetection contract](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_TextDetection.html).
   Complete provider TextDetection objects and TextModelVersion are
   canonically serialized into `detected_bibs.bounding_box`; `raw_ocr_text` keeps
   the exact text, and `bib_candidate` satisfies the frozen trimmed-text contract.
   Dedicated confidence uses PostgreSQL-compatible two-decimal rounding; the
   exact provider value remains in the immutable JSON. Malformed/blank provider
   output fails the job rather than being mistaken for an empty successful result.
   Valid sponsor/unknown text is retained as evidence but creates no match.
5. Snapshot rows have deterministic IDs scoped to photo, organization, event and
   complete provider payload. Existing frozen raw-evidence immutability triggers
   remain authoritative. No raw-evidence UPDATE or DELETE is issued.
6. Only a format-valid exact bib belonging to an active registration in the same
   event can generate a match. Registrations are read with exactly the granted
   `id,event_id,bib_number,status` projection; the worker cannot read organization,
   names, email, import batches or staged personal fields. FORCE RLS supplies the
   organization boundary. Event IDs are globally unique and explicit in queries.

7. New logical associations are always candidates. The first actual recognition
   snapshot is stored immutably, including successful empty results. Actual snapshots
   are now explicitly distinguished from successful re-matching evaluations, so a
   re-match of manual-only evidence cannot suppress a later original OCR attempt.
8. Original checksum/source identity is rechecked in the fenced result transaction.
   The job's marker, detections, logical association, source evidence, validity audit,
   freshness and completion roll back together on expiry/interruption. Duplicate SQS
   deliveries and competing versions cannot append duplicate committed output.

## Migration 0012 and resolved blockers

`db/migrations/0012_bib_matching.sql` and its explicit Alembic revision follow 0011.
No autogeneration, ORM schema creation or historical migration edit is used.

### Independent durable validity

Logical matches gain `is_active`, `evaluated_revision` and a fixed `validity_reason`,
separate from candidate/approved/rejected review decisions. Stale candidates deactivate
and supported candidates reactivate under the same ID. Human decisions, reviewer
fields and history never change automatically. Once actually deactivated, an approved
association remains inactive with `review_required` if later valid; restoration of
access requires the later human-review workflow, not automatic re-matching.

`photo_match_validity_events` records initial validity, transitions and revision
changes. No runtime DELETE or history rewriting is used. `current_photo_registration_matches`
is an invoker-security view requiring active validity and the latest event revision.
It immediately hides old associations while asynchronous work is pending. Existing
order-item eligibility and download-event SQL guards now read it. Base match/history
reads remain available for authorized historical review.

The previous correction guard is replaced in 0012: corrections invalidate current
eligibility rather than forcing a human decision to be changed. Existing face-consent
and inactive-registration routines retain their enrollment/search revocation behavior,
but no longer overwrite match decisions. Their event revision invalidates access;
background validity checks still require applicable consent/enrollment and enabled
face features. No biometric provider operation or feature activation is introduced.

### One logical match across sources

A database unique key now excludes source_kind. Preflight checks all legacy logical
keys and fails with fixed SQLSTATE 23505 if conflicts exist; it never deletes or merges
historical rows. Populated-upgrade tests prove preservation and transactional refusal.
Unique existing rows are backfilled into `photo_match_evidence`, which retains each
source's original references/confidence and enforces tenant/photo/runner FKs.
Source identity/confidence and logical association identity cannot be rewritten.

`contribute_photo_match` atomically returns the one logical row and appends distinct
recognition evidence. Existing review decisions remain intact. Direct cross-source
INSERTs are rejected by the unique constraint. Sequential and concurrent manual/bib
and face/bib cases are covered; stored synthetic face evidence stays inactive when
biometrics are disabled. No approval transfers to a reassigned bib's new runner.

### Durable automatic re-matching and bounded fanout

Statement-level registration triggers request work for successful inserts and actual
bib/status changes; row triggers handle rules, OCR corrections and consent withdrawal.
A successful import records one event revision/request for the set, not per imported
row. Invalid, rolled-back, same-value and repeated commit attempts create no new work.
The HTTP handler makes at most one best-effort post-commit control publication.
It performs no photo scan, OCR or per-photo fanout synchronously.

`bib_rematch_state`, `bib_rematch_pages` and `bib_rematch_jobs` provide revision,
coalescing, keyset continuation and per-photo/revision deduplication. One short worker
transaction schedules at most 100 stale photos plus one continuation page, with all
publication intents in the same transaction. Completed-page duplicates are no-ops;
new edits restart pending scans at the latest revision and current photos are skipped.
`photo_bib_evaluations` tracks freshness independently of `photo_bib_snapshots`.
Re-match versions start at 2, reserving version 1 for original OCR even on legacy
manual-only photos; a regression proves a later original job still performs recognition.

The existing `job_publications`, Publisher, partial-batch Lambda pipeline and recovery
entry point carry the new identifier-only control purpose. Commit/send interruptions
leave durable intent. The page sender stops after its first transport failure; normal
recovery publishes the rest. The DLQ entry point can close an unprocessed page without
resetting existing photo-job or publication budgets. Normal photo matching still uses
all existing worker lease/fencing behavior. A page itself is one bounded row-locked
transaction with no external effects until commit; it needs no separate long lease.

A scoped advisory lock coordinates short matching writes with roster/rule/correction
edits. Plain committed evidence reads avoid a row-lock/advisory-lock inversion.
Registration scope IDs cannot move between events. The worker is not granted roster
UPDATE or broad locking privileges. An editor following matching invalidates current
eligibility before its own commit; matching after the edit reads its live state.

## Security decisions and privileges

The migration adds isolated `marathon_bib_matching`: NOLOGIN, NOSUPERUSER,
NOBYPASSRLS, NOCREATEDB, NOCREATEROLE, NOREPLICATION, no role memberships or DELETE.
Its definer functions use fixed `pg_catalog,marathon,pg_temp` paths with PUBLIC execution
revoked. Worker execution is limited to scope locking, evidence contribution, validity
refresh and bounded page scheduling. App/public roles cannot call those processing
functions. Trigger-only request helpers have no runtime execution grant.

All seven new tenant tables enable and FORCE RLS. Missing context denies reads and
writes. The isolated owner reads only id/event/bib/status on registrations; names,
email and staging rows stay unreadable to worker identities. Consent/config projections
needed to validate existing face evidence are confined to the NOLOGIN function owner.
No participant identity, signed locator, session, payment or AWS IAM grant is added.

Legacy service write rights on existing match columns are preserved as column grants;
new internal validity columns are excluded. Worker identities can insert an immutable
actual-OCR snapshot marker and close a queued control page on DLQ delivery, but cannot
forge freshness/validity or edit/delete evidence or audit history. The new definer owner
receives only INSERT on the existing review-history table because its original invoker
trigger records candidate creation. No automatic decision mutation is exposed by the
new contribution function.

Startup verifies all seven forced-RLS tables, all ten fixed-path definer owners/ACLs,
unsafe role attributes/memberships and direct internal write restrictions. Regression
tests reject RLS, PUBLIC EXECUTE and validity-grant drift at the actual current head.
The original credential and P3-007 validation gates remain in force.

The P3-003 suite continues migrating to **head**, with all privilege/privacy checks.
Only the intentionally superseded correction/identity assertions were adapted: current
eligibility must disappear while approval/history survive, and retargeting an existing
logical ID is denied. New associations retain distinct review histories. Its former
raw-immutable, contradictory-approval and legacy invoker privilege-regression checks
remain. Numbered 70/80 accept head 0012; numbered 100 tests the new correction contract;
120 adds current matching RLS/ACL checks. The six frozen suites are untouched.

## Verification

Final verification on the implementation recorded in
`.storage/p3-009/expansion-final-source-manifest.json`:

| Check | Result |
| --- | --- |
| Complete API/PostgreSQL regression | **1222 passed, 3 skipped, 54 warnings, 72 subtests passed in 1078.66s (0:17:58)** |
| P3-003 worker security suite at migration head 0012 | **61 passed in 17.74s** |
| Focused OCR/re-matching, migration, preview, worker and validation regressions | **189 passed, 1 skipped, 1035 deselected, 11 warnings in 208.13s (0:03:28)** |
| Six original frozen SQL suites | Pass, through the established database harness |
| All 12 numbered SQL suites (10-120) | Pass, including new matching security suite |
| Populated 0011-to-0012 upgrade, replay, legacy-conflict refusal and late rollback | Pass |
| Concurrent OCR versions, source contributions, roster editors, duplicate delivery and expired leases | Pass |
| Final disposable database/LOGIN cleanup and PostgreSQL shutdown | Pass |

The full run includes 72 passing subtests. Its three expected skips are the separately
authorized live S3 and Rekognition probes and the Windows symlink-creation capability
check. Warnings come from the existing Starlette/httpx and Alembic path-separator
deprecations. No warning suppression was added. Final run evidence is in
`.storage/p3-009/full-expansion-verified/`; focused evidence is in
`.storage/p3-009/focused-expansion-9/`. All ten frozen baseline files and all 23
historical migration files are byte-identical; the branch and original HEAD remain
unchanged. The 23-file allowed-path inventory was mechanically verified.

Completed non-database checks on the expanded source:

| Check | Result |
| --- | --- |
| Ruff format (`apps/api`, `scripts`, `db/migrations`, modified standalone DB security test) | Pass; 119 files formatted |
| Ruff lint (same scope) | Pass |
| Strict mypy (`apps/api/src`) | Pass; 52 source files |
| uv 0.9.10 locked/offline sync dry-run | Pass; 82 packages; environment would make no changes |
| `scripts/check_repo.py` | Pass; conventions, task YAML and frozen v0.2 hashes |
| `git diff --check` | Pass |
| Python `pip-audit --skip-editable` | No known vulnerabilities in 82 packages |
| Web `npm audit --package-lock-only` | No vulnerabilities |
| Infrastructure `npm audit --package-lock-only` | Existing 2 moderate entries; 0 high/critical; lockfiles unchanged |
| Gitleaks 8.30.1, changed source | 0 findings |
| Gitleaks, entire source | One unchanged historical QA snapshot digest finding, verified byte-for-byte against the starting commit; no suppression |

The infrastructure entries are `minimatch` and its parent `aws-cdk-lib`, both tied to
[GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249).
The full-source Gitleaks finding is the existing generic-api-key classification of a
QA digest at `docs/api/P2-014-qa-snapshot-2026-11-19.json:26`. Its scanner exit is 1;
changed-source exits 0. These pre-existing findings are reported, not fixed outside scope.
Dependency JSON, redacted scan JSON/logs and database output are retained under
`.storage/p3-009/`; dependency files have no changes.

Evidence lives under ignored `.storage/p3-009/`. All PostgreSQL checks use new local,
password-protected clusters bound to loopback on dynamic ports, only disposable
`marathon_photo_test_*` databases and generated restricted LOGINs. SDK HTTP is denied
for all harness children. No development/production database or AWS profile is reused.
The final harness verifies disposable database/LOGIN cleanup and stops its cluster.

Earlier implementation: 1179 passed, 3 skipped, 72 subtests; worker security 61 passed.
Final focused run 9: **189 passed, 1 live-AWS skip, 11 warnings in 208.13s**;
current-head worker security **61 passed in 20.85s**. This includes cross-source face
evidence, post-commit crash recovery, forged control messages and stale-download
authorization, plus the legacy manual-only version reservation. The focused harness
also passed every frozen and numbered SQL suite, verified disposable database/LOGIN
cleanup and stopped its isolated PostgreSQL cluster.
Early expansion probes found and corrected parameter-free DDL execution, required
review-history INSERT, recovery SQL parentheses, timestamp tie assertions and a shared
trigger's record-shape guard. No success is claimed for those superseded attempts.

## Remaining limits and release evidence

No implementation blocker remains in the locally verified scope. Independent
security/schema review, independent full QA, hosted CI and exact-head human approval
are outstanding; this implementing session cannot provide its own independent approval.
Legacy conflicts in a future target database must be manually reviewed and resolved
before 0012; the migration intentionally refuses them. It does not hide or merge them.

Approved inactive associations require later human review. This task does not add a
match-review UI or participant publication/release workflow. The operational deployment
must enable the existing trusted event-scoped recovery schedule so rule/correction
intents and failed HTTP/worker sends are picked up. Terminal publication/control
failures require the existing trusted, scoped dead-letter reconciliation before a
pending sweep can resume; retry budgets are never reset automatically. No
infrastructure was changed.
At-least-once delivery can repeat DetectText before the first successful snapshot;
database idempotency does not provide exactly-once provider billing. Synthetic tests
do not establish live OCR accuracy/latency/cost; identical sponsor and roster strings
cannot be distinguished by text rules alone. Downscaling can miss small text.

## Requirements for authorized AWS integration

1. Shaheer Tariq must separately authorize the development AWS probe; account login,
   region selection, existing IAM code and this local implementation are not that
   approval. Obtain applicable independent review/QA and release gates before
   activation; deployment/bootstrap require their own `production_aws` decision.
2. Use short-lived credentials for the approved existing development account and
   `us-east-1`. Set `MARATHON_REKOGNITION_TEST_ACCOUNT_ID` privately and
   `MARATHON_RUN_REKOGNITION_INTEGRATION=approved-development-only` only after that
   authorization. The probe verifies STS account equality before DetectText.
3. The probe identity needs `sts:GetCallerIdentity` and `rekognition:DetectText`.
   The checked-in worker IAM already describes DetectText on `*` as required for
   this API; effective boundary/SCP/network permissions must be verified separately.
   No IAM edit or deployment is performed by this task.
4. Run `uv run --locked --project apps/api pytest -q
   apps/api/tests/test_recognition_integration.py`. It sends a freshly generated
   JPEG containing synthetic 0001, requires its detection, uses no S3 bucket and
   writes no infrastructure or participant data. Do not inherit the local offline
   guard into the explicitly authorized live probe.
5. Real Lambda/SQS integration additionally needs reviewed worker packaging, private
   database CA/secret configuration and migrations already applied by authorized
   operators, private original access, service network egress, effective DetectText
   IAM, queue/event-source configuration, lease/timeout sizing, monitoring and
   publication/recovery invocation. Existing worker enablement remains unchanged.
   An authorized live probe does not authorize any of these deployments. Real
   participant image testing additionally requires separate authorization and the
   applicable dataset consent, storage, retention and deletion evidence.
