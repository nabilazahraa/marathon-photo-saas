# P3-008 implementation report

## Delivery state

Local implementation on 20-21 November 2026. Owner: Shaheer Tariq.
Worktree: `E:\marathon\marathon_photo_app_p3_008`.
Branch: `task/P3-008-watermarked-previews`.
Exact base and unchanged HEAD: `78ebb5d379bec7574caf79757e365f098f8cafce`.

The worktree was created clean at the requested completed P3-007 commit. All changes
are uncommitted and unstaged. No commit, push, pull request, merge, AWS bootstrap,
deployment, outbound message, real participant data, payment or biometric processing
was performed. Other worktrees and development databases were not modified.

Implementation is locally verified and ready for independent review and QA.
This report does not approve a security invariant or declare Phase 3 complete.
`tasks/P3-008.yaml` remains unchanged because its allowed paths exclude `tasks/`;
this document records implementation, verification and outstanding evidence instead.

## Requirements and implementation

| Requirement | Result |
| --- | --- |
| Existing preview jobs | `PreviewProcessor` is installed under `preview` in the actual lazy Lambda `PipelineWorker` runtime. Existing identifier-only queue/publication/recovery contracts remain. |
| Private accepted originals | Resolve photo/event/checksum under worker RLS, read through scoped bounded `S3OriginalStore`, verify accepted SHA-256 and fully validate JPEG data. No original writes or deletion. |
| Long-edge dimensions | Thumbnail 500px; preview 960px. EXIF orientation precedes sizing; nearest-pixel aspect-ratio rounding, minimum one-pixel short edge. Small images upscale to the stated size. |
| Permanent watermark v1 | Both derivatives use tiled event-name text, 25-degree rotation, translucent white fill/dark outline and Pillow's embedded 20px font. Both rows record watermark_version=1. |
| Metadata removal | Fresh RGB/RGBA pixel buffers and JPEG re-encoding omit EXIF/GPS, XMP, ICC and comments. Original bytes remain unchanged. |
| Private derivative storage | Existing S3 adapter writes only JPEG derivative namespaces to the separate private previews bucket with AES256 encryption. Server photo identity and generated content derive scoped key suffixes. |
| Persisted results | Existing `photo_variants` fields hold photo reference, tenant/event, kind, key, dimensions and watermark version. No migrations or schema changes. |
| Retries and replay | Content-derived keys make repeated PUTs byte-identical. Existing durable claims, bounded retry/dead-letter handling and lease fencing govern execution. |
| Atomicity and concurrency | Both rows and completed job status commit in the same fenced transaction. A photo lock serializes different processing versions. Insert-only conflict handling preserves existing results; incompatible existing rows fail closed. |
| Interrupted work | A crash before database completion leaves no visible partial pair. A stale/expired lease cannot commit. Retry reuses the same objects for the same generation. |
| Missing or changed sources | Missing/deleted photos cannot apply/sign results. Missing/corrupt/truncated/checksum-changed originals fail without variants and use bounded retries. Source identity/event-name changes detected at apply roll back results. |
| Tenant/event separation | Every worker lookup and write specifies organization/event/photo under transaction-local tenant RLS. Every signing request rechecks live staff identity and event-review authority. |
| Preview URL confidentiality | Route signs generated thumbnail/preview records with a completed preview job only. Original namespace, wrong-kind keys, wrong scopes and unsupported versions/dimensions are denied. No original URL, raw key field, original bytes or redirect is returned. |
| Existing functionality | No photo auto-publication, no premature whole-pipeline completion, no OCR or participant-auth feature. Existing Phase 2/3 tests remain and route inventories are extended. |

The API endpoint is:

`GET /v1/organizer/events/{eventId}/photos/{photoId}/variants/{variantKind}/url`

`variantKind` is `thumbnail` or `watermarked_preview`. Existing verified Cognito
staff authentication and active user/organization/membership checks apply. Existing
owner/admin review permission is required; photographers retain metadata/upload
rights. Identity, organization and membership locks remain held through signing.
The endpoint returns JSON metadata and a fixed 120-second SigV4 derivative GET URL,
with API and object-response no-store controls. Caller-controlled keys, buckets or
expiration are not accepted. Temporary credentials may shorten the lifetime.

See [runtime behavior and integration boundaries](p3-008-runtime.md). The new
`marathon_photo_openapi_v0_7.yaml` is additive to unchanged v0.6 and is reproducibly
generated from the live router. Existing inventory tests now use v0.7 and cover the
new cross-tenant request, retaining all earlier assertions.

## Test coverage

52 new tests cover landscape, portrait, square, small and panoramic dimensions;
aspect ratio; deterministic tiling/event-name differences; metadata removal and
orientation; corrupt/truncated decoding even with Pillow's permissive global flag;
unsupported watermark glyph rejection; real PostgreSQL variant persistence; replay;
S3 GET/PUT/partial-pair failure recovery; crash after storage before commit; stale
leases and expiry during apply; concurrent deliveries and processing versions;
existing incompatible variant preservation; original checksum mismatch/missing
object; photo deletion during processing; forged tenant/event scope; owner/admin
permissions; staff revocation; generated-only SigV4 URLs and TTL; original-byte/key
confidentiality; missing tenant context; source changes; actual upload validation to
preview processing; Lambda processor wiring; bucket configuration; and the additive
OpenAPI contract. Database query results are never mocked or substituted with SQLite.

Additional existing tenant-matrix and staff-locking tests were run unchanged except
for adding the new route to the matrix. A previously stale contract-inventory test
now reads the current additive specification; historical contract files are preserved.

## Verification evidence

All commands use the locked Python 3.13.17 environment (uv 0.9.10, Pillow 13.0.0)
and PostgreSQL 17.12. Evidence is in ignored `.storage/p3-008/`.

| Check | Final result |
| --- | --- |
| Locked environment | `uv sync --locked --project apps/api`: passed, 82 packages; no manifest/lock changes or new dependencies |
| Focused preview/integration + tenant matrix + staff locking | 75 passed, 1037 deselected, 1 warning in 72.58s; `focused-final/full-api-postgresql.log` |
| Full API/PostgreSQL regression | 1110 passed, 2 skipped, 44 warnings, 72 subtests passed in 909.11s (0:15:09); `full-final-resumed/full-api-postgresql.log` |
| Separate worker security tests | 61 passed in 17.64s; `full-final-resumed/p3-003-security.log` |
| Frozen schema and original six SQL suites | All six original SQL suites and eleven migration SQL suites passed; frozen hashes unchanged |
| Ruff format/lint | Passed across API, scripts and migrations, plus the new contract generator |
| Strict mypy | Passed, 49 source files |
| Repository integrity | `scripts/check_repo.py` passed; exact base/branch, 13 allowed files, unstaged state, whitespace, frozen hashes, final code/YAML snapshot and unchanged manifests/locks verified |
| API contract | Additive v0.7 reproducibility/schema/runtime assertions passed |
| Python dependency audit | No known vulnerabilities; editable local application excluded by the standard audit command |
| Web dependency audit | No vulnerabilities reported |
| Infrastructure dependency audit | Two pre-existing moderate package entries (`aws-cdk-lib` and bundled `minimatch`) for GHSA-g3hv-75wg-m249; unresolved; no high/critical findings; not a clean audit |
| Secret scan, changed source | 0 findings (Gitleaks 8.30.1); changed Python, YAML and documentation scanned |
| Secret scan, full source | One unchanged historical QA content-digest finding at `docs/api/P2-014-qa-snapshot-2026-11-19.json:26`; verified unchanged against the requested base; no new findings or suppressions |
| Secret scan, base history | 0 findings across 56 commits reachable from unchanged HEAD |
| Disposable resource cleanup | All disposable test databases/generated LOGINs removed; both focused/final task-owned PostgreSQL clusters stopped; development untouched |
| Visual inspection | Synthetic preview inspected for legible repeated watermark placement; no real photographs used |

The expected skips are the opt-in live-S3 probe (no live-run authorization granted) and
actual symlink creation, unavailable to this Windows user. Hosted Linux CI must
exercise the latter. Existing Starlette/FastAPI and Alembic deprecation warnings
remain; the final full-run summary records their count.

The full harness runs the six byte-preserved v0.2 SQL suites, Alembic upgrades and
eleven migration SQL suites, then all API/contract/security tests through real
least-privilege LOGINs. A separate worker/event-control security suite follows.
The wrapper creates a fresh password-protected `marathon_photo_test_*` database
on a task-owned loopback cluster, checks removal of test databases/generated LOGINs,
and stops that cluster in a finally block. Durability flushes are disabled only
for disposable test data. SDK HTTP is blocked process-wide for every test child;
Stubber and synthetic S3 transport exercise adapters without AWS calls.

Earlier runs exposed a worker event-row lock exceeding its SELECT-only grant,
invalid membership fixture status, and stale route/tenant inventories. Those were
corrected within allowed paths without broadening grants or removing assertions.
An earlier full run also had a PostgreSQL ConnectionTimeout in an existing staff
locking case; its focused rerun passes without changing that test or runtime rules.
Superseded/failed-run logs remain in the ignored evidence directory and are not
presented as successful verification.

## Exact changed-file inventory

All 13 files are within the task's allowed paths. No infrastructure, database,
migration, frozen SQL, settings/model/authentication core, web app, package manifest,
lockfile or task-record changes were made.

| Path | Change |
| --- | --- |
| `apps/api/src/marathon_api/routers/organizer.py` | Include the preview router |
| `apps/api/src/marathon_api/routers/previews.py` | Authorized generated-variant URL route and response model |
| `apps/api/src/marathon_api/worker/lambda_handler.py` | Configure/install the actual preview processor |
| `apps/api/src/marathon_api/worker/preview_storage.py` | Worker-local bucket configuration and derivative-only signing |
| `apps/api/src/marathon_api/worker/previews.py` | Rendering, scoped content keys and atomic variant result application |
| `apps/api/tests/test_contract_v0_4.py` | Use current additive contract for the retained route/payload assertions |
| `apps/api/tests/test_tenant_matrix.py` | Extend cross-tenant and photographer route coverage |
| `apps/api/tests/test_preview_contract.py` | Reproducibility and runtime/OpenAPI contract verification |
| `apps/api/tests/test_previews.py` | Synthetic-image, adapter, worker, PostgreSQL and authorization coverage |
| `docs/api/marathon_photo_openapi_v0_7.yaml` | New additive API contract |
| `docs/api/update_p3_008_contract.py` | Reproducible v0.7 generator |
| `docs/api/p3-008-runtime.md` | Runtime, recovery, authorization and integration documentation |
| `docs/api/P3-008-implementation-report.md` | This implementation/evidence/inventory report |

`changed-files.json` and `final-source-manifest.json` in the evidence directory
record the exact inventory and SHA-256 hashes. The verification snapshot is checked
against final Python/YAML sources so later report edits do not conceal code changes.

## Remaining integration and release limitations

1. No live AWS integration ran. S3-enforced URL expiration, deployed permissions,
   private-bucket delivery and browser behavior still require separately authorized
   integration. The API execution identity needs derivative-only GetObject rights;
   the existing upload-only identity is insufficient. Infrastructure/IAM work is
   outside this task and requires separate scope authorization.
2. The disabled Lambda placeholder still requires reviewed packaging/dependencies,
   CA bundle, representative image-load memory/time testing and activation approval.
   Existing infrastructure supplies both bucket names and worker derivative PUT
   grants; no infrastructure changes were needed for local implementation.
3. Embedded-font coverage is bounded. Unsupported event-name glyphs fail closed;
   broader scripts require a reviewed bundled font. Per-event custom watermark
   configuration remains deferred by D-08.
4. First committed v1 variants are retained. Event renames or another v1 processing
   version do not silently replace a completed pair. Future watermark upgrades or
   explicit refresh/repair need a separately reviewed version/replacement policy.
5. Objects from abandoned generations remain private and unreferenced. Ordinary
   replay reuses content keys, but permanently abandoned/name-changed/deleted-photo
   generations require the reviewed retention/deletion integration. No unconditional
   cleanup or storage-delete grant was introduced.
6. Staff revocation prevents new URLs; an already issued bearer URL can remain
   usable until expiry. Temporary AWS credentials can shorten its 120-second TTL.
7. Preview completion leaves whole-photo processing and publication unchanged.
   OCR is P3-009; participant gallery/authentication is Phase 4; no original delivery,
   payment entitlement, face processing or production participant adapter is added.
8. Independent review/QA, schema_or_security_invariant approval, hosted CI and
   exact-head final human approval remain outstanding. This implementing session
   cannot approve itself. Separate production_aws approval is required before any
   bootstrap/deployment. The existing infrastructure audit advisory remains open.
