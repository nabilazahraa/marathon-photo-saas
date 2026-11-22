# P3-015 implementation and local verification

Prepared for Shaheer Tariq, 22 November 2026. This implementing session supplies
implementation evidence only. Independent security review, independent full QA,
hosted CI and exact-head human approval remain outstanding. Phase 3 is not declared
complete and no approval gate is self-approved.

## Workspace and dependencies

- Exact execution root: `E:\marathon\marathon_photo_app_p3_015`.
- Branch: `task/P3-015-synthetic-face-indexing`.
- Initial HEAD: `54642448dbbd620e85b84508159e658c5bb37089`.
- Initial worktree and index were empty/clean. Mandatory four Git commands passed.
- Formal task dependency: P3-007. P3-014 is the intentionally selected stacked
  development base, not an added task dependency. Task YAML/governance are unchanged.
- The initial prerequisite stop found no local dependency environment. A subsequent
  explicit one-time owner amendment authorized locked setup only under
  `apps/api/tests/.storage/p3_015_venv` and `p3_015_uv_cache`; both passed
  `git check-ignore`. The first authorized `uv sync --locked` failed downloading
  Pygments with a refused network tunnel (error 10061), and work stopped again.
  Shaheer subsequently supplied the completed environment. This session reverified
  Python 3.13.17, required imports, Ruff 0.17.5, mypy 1.20.2, clean Git and exact HEAD
  before implementation. No dependency manifest/lockfile was changed.

## Requirements and existing contracts inspected

AGENTS.md; P3-015/P3-007/P3-001/P3-014 task records; schema decisions including
P3-001 #4/#5/#6/#8/#10/#23/#24 and D-03; database design/security/lifecycle docs;
current architecture; frozen schema and existing SQL tests; P3-007/P3-009
implementation reports; actual acceptance, runtime, pipeline, contracts, dispatch,
publication, queue, Lambda, recognition, bib OCR and matching implementations;
relevant validation, worker, tenant, security, OCR/rematching, P3-011 review,
P3-012 publication, P3-013 progress and P3-014 recovery tests; numbered migrations
0010-0014 as read-only dependencies.

The existing contracts are retained:

- `event_ai_configs` has PK `(organization_id,event_id)` and a unique partial
  `(provider,face_collection_reference)` index; flags default false. Indexing
  requires a reference; confirmed deletion requires requested deletion and disabled
  indexing. The existing face guard also checks retention/deletion state.
- Photos, processing jobs, detections and matches use composite tenant/event/photo
  FKs. Jobs are unique per photo/kind/version; leases and budgets remain authoritative.
- `detected_faces` has a unique indexed reference per tenant/event, retention and
  separate deletion-request/confirmation timestamps. Its existing invoker guard
  remains active. No schema or privilege changes were needed.
- Enrollment, consent and face-search-request contracts remain separate and unchanged:
  latest consent, active enrollment/session and search gates are not replaced by
  event indexing or communication consent.
- Matching uses existing `contribute_photo_match`, source evidence, current validity
  and review history. The contribution function creates candidate decisions; reviewer
  approval and gallery publication remain separate gates.
- `job_publications` retains immutable scope/FKs and publication attempts/leases;
  Publisher sends only after a committed transaction. Existing recovery and budgets
  remain unchanged, including the P3-014 upload-cleanup-only retry exception.

## Test-only design and default runtime safeguard

`SyntheticEvidence` is a frozen, repr-hidden scope/photo/version tuple with at most
32 unique ordered integer slots in the artificial range 0-31. A worker accepts at
most 100 such fixtures, with no duplicate identities. These are engineering bounds,
not recognition thresholds or participant identities. It accepts no images,
embeddings, face templates, object keys, names or participant lookup fields.

`SyntheticRecognizer` is a deterministic pure function. It creates UUIDv5 observation
IDs and visibly synthetic references from collection/photo/version/slot. The JSON
observation stores only a synthetic marker, version and slot. It does not fabricate
image geometry/confidence. There is no client, image reader, provider call, global
index or mutable recognition cache. Version-specific evidence never overwrites
another version, while the same delivery converges on the same IDs.

`SyntheticFaceTestWorker` is a separate explicit construction path, with an immutable
fixture map and its own internally constructed processor. It accepts no arbitrary
processor map or enablement flag. It verifies the existing restricted worker LOGIN
and validation security contract, a loopback connection, the actual server database
name `marathon_photo_test_*`, PostgreSQL 17 and the actual loopback server address.
It is not imported/constructed by the Lambda entrypoint, settings or routes.

Normal `Worker` and `PipelineWorker` return false from the protected synthetic claim
hook. The existing face branch still dead-letters with `biometrics_disabled` even
when the exact synthetic processor is registered on a normal worker. A missing
fixture or replaced processor also fails closed. Queue bodies have no capability,
provider, collection, photo, version or feature-enable field. No new production
environment variable or feature setting exists. No live face implementation exists.

## FR-AI-01 and persisted enqueue gates

Synthetic collections use provider `synthetic_p3_015` and canonical reference
`synthetic:p3-015:<organization hex>:<event hex>`. They are logical test references,
distinct from AWS resources. They are written only by disposable test fixtures.
The existing PK and unique collection index enforce one reference per event and
prevent sharing it between distinct events under this provider. Application checks
also reject a syntactically different or mismatched scope/reference/provider.

Every face enqueue checks the currently persisted canonical photo under tenant RLS:

1. Exact organization/event/photo and existing event configuration.
2. Exact synthetic provider and derived event collection reference.
3. `face_indexing_enabled=true`; deletion requested/confirmed both absent.
4. `face_retention_until` absent or later than the database clock, preserving v0.2's
   existing NULL semantics. No duration/default or real retention policy is invented.
5. Existing `accepted_original` usage event for that photo.
6. Terminal accepted validation receipt with matching photo checksum, completed
   upload session, original object identity and upload batch.

`face_search_enabled` is deliberately not required for event-photo indexing. No
production writer enables either flag. Real-provider configurations are ineligible
for this synthetic-only queue path, even if manually enabled elsewhere.

Pipeline scheduling runs after the guarded accepted validation transition, inside
the same root transaction as photo, ledger, preview/bib jobs and their intents.
The optional face job and processing publication commit together. No queue send
occurs in this transaction. Duplicate-photo business outcomes add no face job.
Canonical job uniqueness and publication ID uniqueness serialize repeated/concurrent
scheduling without resetting attempts or reviving dead letters.

`lookup_detections` retrieves only known synthetic observations for an explicitly
supplied scope/photo/version/collection. It rechecks eligibility and individual
detection deletion/retention state, uses exact event/photo/reference predicates and
returns at most 32 observation UUIDs. It is not a participant recognition/search flow.
Tests exercise same-organization different events, different organizations, shared
reference rejection, forged scope/photo/message identities and missing tenant context.

## Transactions, RLS, concurrency and candidate behavior

All worker queries use existing transaction-local tenant context and actual restricted
LOGIN credentials. No new SELECT projection exposes registration names/emails; no
grant, definer function, schema, role or migration is added. Existing FORCE RLS and
invoker face guards remain effective. The SQL suite checks RLS, uniqueness, unchanged
invoker guards and forbidden privileges; Python tests exercise actual LOGIN denial.

The inherited claim/complete/fail paths own attempt accounting, row locks, leases,
due timestamps, retry delays, DLQ handling and root transaction protection. The
synthetic apply callback rechecks canonical job/photo/scope/kind/version/attempt/token
and current lease, serializes photo writes, and rechecks persisted gates. Results and
completion commit together. A callback failure or lease expiry after inserts rolls
back all evidence. Stolen/expired leases cannot commit, competing claims serialize,
and duplicate SQS deliveries cannot duplicate committed output. No attempt reset is
introduced. Existing config guards are unchanged; this task does not establish a
provider-call/deletion race policy for live biometric processing.

The indexer creates detections only. It never creates a registration association,
enrollment, consent grant, participant session, search request, review, payment,
entitlement or publication. A separate regression deliberately invokes the existing
contribution function using synthetic pending enrollment evidence: the association
stays an inactive candidate, replay preserves its history, approval without required
consent/enrollment is denied, and cross-event association is denied. Existing
P3-009/P3-011 regression cases further verify review/source-history compatibility.
Synthetic indexing grants no gallery visibility or download rights (D-03/#10).

## Exact changed-file inventory

| File | Purpose |
|---|---|
| apps/api/src/marathon_api/worker/face_indexing.py | Read-only persisted synthetic eligibility and canonical collection identity |
| apps/api/src/marathon_api/worker/synthetic_faces.py | Bounded recognizer, observation retrieval and disposable-test worker |
| apps/api/src/marathon_api/worker/runtime.py | Gated face enqueue; default-deny synthetic claim hook |
| apps/api/src/marathon_api/worker/pipeline.py | Atomic optional job/publication after canonical acceptance |
| apps/api/tests/test_synthetic_face_indexing.py | Real PostgreSQL isolation/security/fencing/queue/candidate tests and offline guards |
| apps/api/tests/p3_015_local_checks.py | Disposable local PostgreSQL wrapper, evidence capture and AWS HTTP denial |
| db/tests/150_synthetic_face_contract.sql | Read-only RLS/grant/uniqueness/guard assertions |
| docs/database/biometric_data_lifecycle.md | Synthetic-only boundary and unchanged live-policy requirements |
| apps/api/src/marathon_api/worker/P3-015-implementation-report.md | This evidence report |

Ignored environments, caches and verification artifacts remain under
`apps/api/tests/.storage/`. No existing test was weakened/deleted. All modifications
are inside the four authorized path groups. Frozen schema/original suites, migrations,
tasks/governance, API/router/settings, dependency files, web, CI and infra are unchanged.

## Verification commands and results

Execution environment uses the owner-authorized absolute `UV_PROJECT_ENVIRONMENT`
and `UV_CACHE_DIR`, uv 0.9.10 from
`C:\Users\hp\AppData\Local\Python\pythoncore-3.13-64\Scripts\uv.exe`, and Python
3.13.17. `uv` is placed on the command's process PATH only. Database wrappers run
the exact `uv run --project apps/api python scripts/db.py test` command from root
with AWS transport denial, empty AWS config paths, fresh SCRAM passwords, loopback
dynamic ports and only disposable test databases. `UV_NO_SYNC=true` in wrappers
preserves the supplied locked environment. Durability flushes are disabled solely
for disposable test data. No dev/RDS/production connection is reused.

The sandbox prevented pg_ctl restricted-token construction (error 87). Authorized
test execution outside that sandbox used the same Windows account, without an
administrator launch, and successfully created/stopped the isolated clusters.

Commands executed from the verified repository root:

```powershell
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
uv run --no-sync --project apps/api python scripts/check_repo.py
git diff --check
& apps/api/tests/.storage/p3_015_venv/Scripts/python.exe apps/api/tests/p3_015_local_checks.py --p3-only
& apps/api/tests/.storage/p3_015_venv/Scripts/python.exe apps/api/tests/p3_015_local_checks.py --worker-security
& apps/api/tests/.storage/p3_015_venv/Scripts/python.exe apps/api/tests/p3_015_local_checks.py --focused
& apps/api/tests/.storage/p3_015_venv/Scripts/python.exe apps/api/tests/p3_015_local_checks.py
```

The full/focused/P3-only wrappers each execute the exact mandatory database command
above; focused modes set `PYTEST_ADDOPTS` only. Worker-security instead runs
`uv run --project apps/api python -m pytest -q db/tests/test_worker_event_controls.py`.
All tests use PostgreSQL 17.12, not SQLite or mocked query results.

Final checks completed successfully. Results below were executed in this session;
the earlier pre-constructor-correction results are explicitly identified.

| Check | Observed result |
|---|---|
| Complete regression on final source | 1607 passed, 3 skipped, 61 warnings, 72 subtests passed in 1805.51s (30:05); exit 0 |
| Frozen and numbered SQL suites on final source | All six frozen suites and all 15 numbered suites (10-150) passed |
| Final P3-015 selection after constructor compatibility correction | 44 passed, 1566 deselected, 1 warning in 58.46s |
| Final existing separate worker-security suite | 61 passed in 23.71s |
| Complete regression before constructor compatibility correction | 1607 passed, 3 skipped, 61 warnings, 72 subtests passed in 1917.92s (31:57); cleanup verified |
| Broader P3-007/009/011/012/013/014 and worker selection | 526 passed, 1084 deselected, 15 warnings in 764.26s (12:44) |
| Ruff format check | Passed; latest execution reported 147 files already formatted |
| Ruff lint | All checks passed |
| Strict mypy | 59 source files passed |
| Repository check with PYTHONUTF8=1 | Passed conventions, task YAML and frozen baseline |
| Whitespace and allowed-path/index audit | Passed; 9 allowed files, index empty |
| Frozen preservation | 10 raw baseline SHA-256 checks passed; 39 tracked frozen/test/migration files retain HEAD Git contents |
| Provider/credential/fixture source scan | No biometric provider calls in changed Python AST; no access-key/private-key patterns; literal fixture emails end in .invalid |

Evidence is under `apps/api/tests/.storage/p3-015/`: final P3-015
`103d6baeedb24b158f6fc2e5828247bd`, earlier final-selection run
`a0850ad60ff645d3919572b9ce83035c`, final worker security
`d99f8233dff9409cac1410192bdac1f1`, final-source complete regression
`f23ad0676ea341879d23eed3a7c702dc`, pre-constructor-correction complete regression
`9d5f032a062e4633bfdc52f81e503ab7`, broader focused regression
`924e46222bc04e9d909b78bd2f9e7a3b`. Each completed successful wrapper verified
disposable database/LOGIN cleanup and stopped its isolated cluster. Local clusters
disable durability flushes only for disposable verification data. No development
database, RDS instance or existing database credentials were used.

The P3-015 warning is the existing Starlette/httpx deprecation. No warning was
suppressed and no dependency change was made to address it. Scope/secret audits
ran as inline Python (`python -`) using `git diff --name-only`,
`git ls-files --others --exclude-standard`, `git diff --cached --name-only`,
`git hash-object --path=<path> <path>`, `git rev-parse HEAD:<path>`,
the frozen baseline SHA-256 manifest, Python AST method-call checks and literal
credential/email checks. Protected path changes were checked with
`git diff --name-only HEAD -- <protected paths>`; the result was empty.

Both complete runs passed the six original frozen SQL suites and all 15
numbered SQL suites (10-150). Their three skips were the separately unauthorized
live DetectText probe (`test_recognition_integration.py:15`), unavailable Windows
symlink creation (`test_storage.py:569`) and separately unauthorized live S3 probe
(`test_storage_s3_integration.py:22`). The 61 warnings were existing Starlette/httpx
and Alembic path-separator deprecations. No skips/warnings were suppressed. The
final-source complete run verified disposable database/LOGIN cleanup and stopped
its isolated PostgreSQL cluster. All successful verification clusters are stopped.

Initial checks found and corrected fixture aliases, absent transaction context in a
privileged synthetic validation fixture, and an eligibility query referencing an
absent photo-deletion column. No existing guard was bypassed. The first focused
run had 1 failed/15 passed/24 fixture errors; the second had 1 failed/15 passed/48
setup/teardown errors. The corrected 40-test run passed, followed by 43 passed after
lease/candidate coverage was added. The final pipeline tests additionally observe
accepted state from a separate connection before sends and force scheduling rollback.
Initial formatting/lint and one mypy Any-return error were corrected. The first
repository check used Windows cp1252 and failed decoding a dependency source inside
the authorized environment; rerunning with `PYTHONUTF8=1` passed without script edits.
The original global-cache dry-run was denied at `sdists-v9/.git` (Windows error 5);
the global cache was not repaired or modified. An initial disposable-cluster start
inside the execution sandbox failed because `pg_ctl` could not create a restricted
token (error 87). Authorized verification then ran outside that sandbox under the
same Windows account; it did not run as administrator or bypass PostgreSQL
authentication. Successful wrappers verified cleanup and stopped their cluster.

Read-only inspection of `.github/workflows/checks.yml` found that existing CI uses
a locally mapped PostgreSQL container. The initial constructor unnecessarily checked
that the server socket address itself was loopback, which would reject that setup.
That redundant check was removed. The constructor still requires a loopback
connection endpoint, actual disposable database name, PostgreSQL 17 and the verified
restricted worker LOGIN. No CI/deployment configuration changed. The final 44-test
selection, static/integrity checks, worker-security suite and a new complete
regression were run after this correction. The earlier broader focused run covers
unchanged pipeline behavior. The implementing session did not execute hosted CI.

## Remaining limits and approvals

No real faces, selfies, embeddings, actual provider collection/face IDs, collection
resources, face provider calls, live AWS, AWS permissions, CDK/bootstrap/deployment,
participant messages, payments or GitHub publication were used. Existing OCR is
unchanged; offline AWS transport guards cover all local database verification.

Synthetic slots prove engineering isolation/idempotency only. They establish no
biometric accuracy, identity binding, consent policy, live-provider correctness,
retention period, deletion SLA or operational deployment readiness. NULL retention
is the existing schema contract, not approval for unbounded live biometric storage.
Real indexing stays disabled and outside Phase 3; any future live integration needs
its separate biometric_policy and applicable consent, identity, retention/deletion,
dataset and production_aws decisions. The 18 November synthetic-only exemption is
not approval of those gates.

Independent security/schema review, independent full QA, hosted CI and exact-head
human approval must cover the eventual reviewed implementation head. This uncommitted
work cannot be approved by citing the unchanged base SHA alone. No implementing
session review is described as independent. No staging, commit, push, PR creation/
modification, merge, deployment, AWS bootstrap or live-provider action occurred.

## Final Git state

Final root and branch remain exactly the verified P3-015 worktree and
`task/P3-015-synthetic-face-indexing`. HEAD remains
`54642448dbbd620e85b84508159e658c5bb37089`, unchanged from the initial prerequisite
check. The index is empty. All nine changes are unstaged/uncommitted: three modified
tracked files and six untracked source/test/report files. Ignored verification
environments/caches/logs are not staged. No task/governance, frozen schema, original
SQL suite, migration, dependency, API, frontend, infrastructure or CI file changed.

```text
 M apps/api/src/marathon_api/worker/pipeline.py
 M apps/api/src/marathon_api/worker/runtime.py
 M docs/database/biometric_data_lifecycle.md
?? apps/api/src/marathon_api/worker/P3-015-implementation-report.md
?? apps/api/src/marathon_api/worker/face_indexing.py
?? apps/api/src/marathon_api/worker/synthetic_faces.py
?? apps/api/tests/p3_015_local_checks.py
?? apps/api/tests/test_synthetic_face_indexing.py
?? db/tests/150_synthetic_face_contract.sql
```

Final `git diff --check`, allowed-path/source/credential scan and frozen-file audit
pass. Independent security/schema review, independent full QA, hosted CI and
exact-head human approval remain required. Work stops here for Shaheer; no further
Git publishing, AWS or deployment action is authorized or performed.
