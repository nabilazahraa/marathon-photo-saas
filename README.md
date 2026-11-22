# Marathon Photo SaaS

A multi-organizer sports photography platform. Organizers manage events and photographers;
verified participants will discover watermarked photos and buy originals. The backend uses
FastAPI, PostgreSQL tenant isolation and Cognito staff identity. Next.js begins in Phase 2.

**Phases 0 and 1 are complete**, as confirmed by the project owner on 17 November 2026
([Phase 1 evidence](docs/exec-plans/phase-1-progress.md)). **Phase 2 is complete**,
confirmed on 19 November 2026 ([Phase 2 evidence](docs/exec-plans/phase-2-progress.md)).
Current work is [Phase 3: bulk photo ingestion and processing](docs/exec-plans/phase-3-progress.md).
Production infrastructure, participant email login, real biometrics and payments remain
later or gated work.

Read [AGENTS.md](AGENTS.md), [the docs index](docs/README.md),
[architecture](docs/architecture/current-architecture.md), and
[the phase delivery plan](docs/exec-plans/phase-delivery-plan.md).
[CLAUDE.md](CLAUDE.md) imports the same project instructions for Claude Code.

## Local setup

Requires Python 3.13, uv **0.9.10**, PostgreSQL client (`psql`), and Docker Compose
for PostgreSQL 17. Alternatively use a dedicated local PostgreSQL 17 instance.

```bash
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install uv==0.9.10
uv sync --locked --project apps/api
python3 scripts/init_env.py
```

In this prepared checkout, `.venv`, `.env` and the development database already exist;
activate `.venv` to use the installed `uv`. The commands above are for a new clone.

The initializer creates a private `.env` with random credentials and refuses to overwrite an
existing file. Alternatively copy `.env.example` and replace every password/key placeholder. Keep each
role's DSN password consistent with its corresponding `MARATHON_*_PASSWORD`. Set the
container DSNs with hostname `db` on port 5432, and host DSNs with `127.0.0.1`
on port 55433. Compose uses host port 55433 to coexist with other local PostgreSQL
instances; set `MARATHON_DB_PORT` and host DSNs together to change it. Percent-encode any
reserved characters in DSN passwords; `secrets.token_urlsafe(32)` produces suitable values.
The local `.env` is ignored by Git; production uses a secret manager.

```bash
docker compose up -d db
uv run --project apps/api python scripts/db.py bootstrap
uv run --project apps/api uvicorn marathon_api.main:create_app --factory --app-dir apps/api/src --reload --no-access-log
```

Run commands from the repository root so settings load the root `.env`. Bootstrap creates
`marathon_photo_dev`, loads frozen schema v0.2, applies migration 0001, and creates separate
LOGIN roles for the API, identity adapter, worker and public discovery. It refuses to overwrite
an existing development database or reuse existing LOGIN roles. Privileged credentials are
used only by bootstrap, migrations and the disposable test harness. The API receives only its
two scoped DSNs; the container explicitly excludes bootstrap credentials.

The API serves [liveness](http://localhost:8000/health/live),
[readiness](http://localhost:8000/health/ready), and [interactive docs](http://localhost:8000/docs).
To run the API in Docker after bootstrap, stop the host API and run `docker compose up --build api`.

Health checks work without AWS. Staff endpoints require a configured Cognito issuer/client
and an active app_users row linked to an organization membership. There is no development
login bypass and no automatic staff enrollment. Test fixtures provide synthetic staff and
participant identities exclusively in disposable test databases.

## Verify

```bash
uv run --project apps/api python scripts/check_repo.py
uv run --project apps/api ruff format --check apps/api scripts db/migrations
uv run --project apps/api ruff check apps/api scripts db/migrations
uv run --project apps/api mypy --strict apps/api/src
uv run --project apps/api python scripts/db.py test
uv run --project apps/api pip-audit --skip-editable
```

The full harness creates a fresh `marathon_photo_test_<random>` database, runs **all six
unchanged v0.2 SQL suites**, applies Alembic migrations, runs migration-specific SQL checks,
and runs Python API/security/contract tests through real least-privilege LOGIN roles.
It drops only the database it created and its generated LOGIN roles in a `finally` block.
Development data is untouched. Running `pytest` directly without harness settings runs unit
checks and explicitly skips integration checks; this alone is insufficient for phase acceptance.
The original schema runner remains available at `docs/database/tests/run_tests.py`.

CI is defined in `.github/workflows/checks.yml`: repository conventions, formatting, lint,
strict types, PostgreSQL-backed tests, dependency audit, the web dashboard's typecheck, unit
tests, build and npm audit, credential-free CDK assertion tests/synthesis, and secret scanning. The aggregate
required status is `checks`. Independent review and a green hosted CI run are still release gates.

## Development AWS infrastructure

P3-002 adds a TypeScript CDK app under `infra/`. See the [local commands](infra/README.md)
and [development stack runbook](docs/architecture/dev-aws-stack.md) for the resource
design, integration boundaries, database bootstrap, pricing and teardown.

```bash
cd infra
npm ci
npm test
npm run synth
```

Local synthesis needs no AWS credentials. The stack contains private encrypted buckets,
SQS/DLQ, a disabled Lambda shell, private PostgreSQL 17 RDS, separate Secrets Manager
LOGIN secrets, scoped IAM, monitoring and a USD 150 monthly warning budget, with
50/80/100% alerts at USD 75/120/150. It does not
install a worker implementation or bootstrap the hosted database. P3-003/P3-004/P3-005/
P3-009 integration and review remain necessary. No resources have been deployed;
deployment requires separately recorded `production_aws` approval for the development
account and `us-east-1`. Shaheer Tariq requested the budget increase on 20 November
2026. The later [Phase 3 ownership decision](docs/exec-plans/phase-3-governance.md)
assigns implementation, review coordination and final human approvals to Shaheer;
Nabila will not participate in Phase 3. Formal budget acceptance now belongs in
Shaheer's separate `production_aws` approval; no bootstrap or deployment is
authorized by the ownership change. Independent review/QA, hosted CI and exact-head
approval remain mandatory.
The CDK dependency advisory is corrected locally by the 22 November follow-up;
verification and remaining independent review gates are in `infra/README.md`.
The [security remediation record](docs/exec-plans/p3-002-security-remediation.md)
tracks the original FAIL verdict, local corrections, required GitHub protections
and restricted bootstrap design. Initial deployment also requires a privately
supplied approved alert destination and confirmation/delivery evidence. No settings
or AWS resources are changed by local plan generation.
The [deployment-readiness checklist](docs/exec-plans/p3-002-deployment-readiness.md)
lists the remaining gates and exact future commands using `marathon-dev` for the
real development deployment; no bootstrap or deployment is authorized yet.

## Processing worker

P3-005 adds the SQS adapter, lease-fenced Lambda runtime and test-only local queue.
See [worker behavior, verification and integration requirements](docs/architecture/p3-005-processing-worker.md).
The [local storage/worker integration record](docs/exec-plans/p3-storage-worker-integration.md)
tracks verification of the combined P3-003/P3-004/P3-005 components and remaining gates.
The worker remains disabled; reviewed preview/OCR processors, packaging/configuration
and separate approvals are required before activation. Normal CI needs no AWS credentials.

## P3-004 private object storage

Implementation is independent of P3-003 and based on P3-002 commit
`69c87d4915fe982f0b38d128e4a021baee37dd75`. The draft review is stacked on
[P3-002 PR #13](https://github.com/nabilazahraa/marathon-photo-saas/pull/13);
P3-002 must be reviewed/landed first. No P3-003 migration is included or required.
Independent security review/QA and final human approval remain required; publication
and hosted CI status are recorded on the draft PR. No AWS resources were created
or modified and live AWS integration has **not** been executed.

`storage.ObjectStorage` now includes HEAD, multipart initiation, presigned part URLs,
completion and abort alongside GET/PUT. `S3Storage` uses the standard boto3 credential
provider chain, HTTPS and SigV4; no credentials, endpoint overrides, ACLs or public URLs
are configured by the adapter. Part URLs sign one PUT/key/upload ID/part number and
expire in 1â€“900 seconds (temporary credentials can shorten that). Multipart is restricted
to originals so it cannot bypass branding validation. Part numbers are 1â€“10,000;
completion requires a nonempty ascending unique list and valid MD5 part ETags.

Keys come from `generate_key(organization_id, event_id, Namespace)` with fresh UUID
suffixes, never original filenames. Originals use
`originals/<organization UUID>/<event UUID>/<random UUID hex>.bin` in the originals
bucket; branding uses its existing `branding/<org>/<event>/logo-<random>.png` layout
(also cover, JPEG and WebP) in that bucket. Preview and thumbnail JPEGs use the matching
`previews/` or `thumbnails/` namespace in the separate previews bucket. UUID values
must come from live-authorized server records. Every S3 operation checks its bound
organization/event and the exact key grammar before contacting AWS. Persist upload
handles only in trusted server state; client keys, upload IDs and bibs grant no rights.
Upload-session persistence, assignment rechecks, quotas, size/checksum verification,
deduplication and processing enqueue belong to later upload workflow tasks.

Both adapters decode and re-encode branding PNG/JPEG/WebP, discard metadata and trailing
payloads, reject invalid formats, animation and malformed bytes, and bound input/output
to 2 MiB and decoded images to 16 million pixels. Originals remain byte-exact.
`LocalDiskStorage` preserves the Phase 2 GET/PUT interface and adds HEAD, private atomic
writes and strict key validation. Its optional scope binds new callers; the existing
S9 router still authorizes scope itself. Local multipart operations explicitly fail
closed: no local direct-upload HTTP endpoint is introduced. Keep the local storage
directory owned exclusively by the service, and never enable it in production.

`create_storage(settings, organization_id, event_id)` selects the scoped adapter using
`MARATHON_OBJECT_STORAGE_BACKEND=local|s3`. S3 needs distinct
`MARATHON_ORIGINALS_BUCKET`, `MARATHON_PREVIEWS_BUCKET` and `MARATHON_AWS_REGION`
(default `us-east-1`). Local mode uses `MARATHON_BRANDING_STORAGE_DIR`; an empty directory
setting disables it. These settings never select credentials. **The existing app factory
and S9 routes remain wired to local storage**: they are outside P3-004's allowed paths.
New upload/worker consumers can use the factory; switching deployed branding to S3 needs
separate reviewed app wiring and IAM integration. P3-002's upload role has only original
upload permissions, its worker has original GET and variant PUT, and neither has branding
rights. The adapter does not expand those grants or bypass authorization.

Storage exceptions contain only fixed messages. S3Storage or branding decoding installs an
idempotent process-wide log-record wrapper that redacts boto3, botocore, s3transfer and
urllib3 and Pillow diagnostics (including DEBUG messages and exception traces), preserving other
loggers and any prior record factory. This deliberately sacrifices raw SDK diagnostics
to prevent signed URLs, keys, payloads and credentials reaching handlers. Do not log
returned URLs, object keys or upload handles in consumers or enable HTTP wire tracing.

Offline tests use botocore Stubber and runtime synthetic providers; they need no AWS
credentials and never call AWS. Run focused tests with:

```bash
uv run --locked --project apps/api pytest -q apps/api/tests/test_storage.py apps/api/tests/test_storage_s3_integration.py
```

The live test is skipped unless `MARATHON_RUN_S3_INTEGRATION=approved-development-only`.
After separate owner authorization, provide an approved SDK profile/role plus private
`MARATHON_S3_TEST_ACCOUNT_ID`, `MARATHON_S3_TEST_ORIGINALS_BUCKET` and
`MARATHON_S3_TEST_PREVIEWS_BUCKET`, then run the integration test file. It verifies the
STS account, `us-east-1` region and P3-002 development tags before object writes. The
identity needs STS GetCallerIdentity, bucket GetBucketTagging/GetBucketLocation, and
object PUT/GET/HEAD, multipart create/upload/complete/abort in the synthetic namespaces.
Existing P3-002 runtime roles intentionally do not provide this combined probe grant.
The probe creates no infrastructure and deletes no objects; a successful run leaves
four small synthetic objects for separately authorized retention/cleanup. Incomplete
uploads are aborted. Never supply participant data or production buckets. Browser CORS,
actual role grants, private bucket transport/encryption and real multipart behavior
still require authorized deployed integration evidence.

Implementation/verification evidence is kept here because `tasks/P3-004.yaml` is outside
its own allowed paths; the task's planned/release-gate status has not been self-approved.

Local verification on 20 November 2026 (Python 3.13.17, uv 0.9.10, PostgreSQL 17):

| Check | Result |
|---|---|
| Locked dependency sync | Passed; Pillow 13.0.0 added, existing packages unchanged |
| Repository conventions/frozen SQL hashes | Passed |
| Ruff formatting/lint | Passed, 75 Python files |
| Strict mypy | Passed, 32 source files |
| Full PostgreSQL harness | Six frozen SQL suites and migration checks passed; API/contracts **848 passed, 2 skipped**, 701.17 seconds |
| Final offline storage tests | **81 passed, 2 skipped**; AWS HTTP transport is explicitly blocked by a test fixture |
| Final PostgreSQL storage/branding/tenant matrix rerun | **92 passed, 2 skipped, 758 deselected** after the final logging/endpoint hardening and valid-image fixture changes |
| Python dependency audit | Passed, no known vulnerabilities; editable app excluded as usual |
| Gitleaks 8.30.1, changed/new source | Passed, no findings; official executable checksum verified |
| Gitleaks, entire tracked/unignored source snapshot | One unchanged baseline match: a 64-character digest in `docs/api/P2-014-qa-snapshot-2026-11-19.json`, not an added credential; not suppressed or edited |
| Allowed paths / whitespace | Passed; 10 changed/new files, no migrations or infrastructure edits |
| Live AWS | **Not run** |

The two skipped checks are the explicitly disabled live S3 probe and actual symlink
creation, unavailable for this Windows user; Linux CI must execute the latter. Symlink
setup failures now skip only on Windows; they fail the test on Linux, whose existing
Ubuntu CI job runs this test through the full harness. Existing
Starlette and Alembic deprecation warnings remain. Database checks used separate disposable
password-protected PostgreSQL 17 clusters on loopback ports 55434/55435, with durability
flushes disabled for disposable test data; real PostgreSQL transactions, RLS and lock tests
were exercised. Both clusters were stopped and removed. The existing development database
and P3-002 checkout were untouched. The full suite ran before the last localized hardening;
the final focused database rerun and offline tests cover those final changes. This is
implementation verification, not independent security review/QA, hosted CI or human approval.

Publication audit of the historical Gitleaks finding: the OpenAPI digest at line 26 of
`docs/api/P2-014-qa-snapshot-2026-11-19.json` exactly matches SHA-256 of
`docs/api/marathon_photo_openapi_v0_4.yaml` from commit `39ce3ef` with LF bytes expanded
to the original Windows CRLF worktree bytes. The snapshot's aggregate SHA-256 also
recomputes exactly using its documented JSON serialization. The snapshot entered Git
in that historical commit and is byte-for-byte unchanged by P3-004. This establishes
a harmless content digest, not an API credential. The raw full-source finding remains
visible; no detector rule, allowlist, suppression or historical artifact was changed.
The publication rerun passed locked sync, repository/frozen-baseline checks, Ruff,
strict mypy, offline storage tests (81 passed, 2 skipped), dependency audit and the
PostgreSQL storage/branding/tenant matrix (92 passed, 2 skipped, 758 deselected).

## Web dashboard

`apps/web` is the Next.js dashboard (Phase 2, P2-013 to P2-017). It requires Node.js 22.18
or later and npm. Dependencies are pinned in `apps/web/package-lock.json`.

```bash
cd apps/web
npm ci
npm run typecheck
npm test            # Node's built-in test runner; no network, no database
npm run build
MARATHON_API_BASE_URL=http://127.0.0.1:8000 MARATHON_WEB_ORIGIN=http://localhost:3000 npm run dev
```

- **Server-side access only.** The Next.js server is the only caller of the API. The
  browser holds an opaque httpOnly session cookie, never an access token. HTTPS uses
  `__Host-` cookies; explicit HTTP loopback development uses separate local cookies.
  Mutations are server actions, so Next.js checks their origin.
- **Cognito staff sign-in.** The server-only adapter uses authorization code flow with
  PKCE, state and nonce, verifies both tokens, and checks live API/database rights
  before creating a session. Configure the existing pool/client/domain as described in
  [Cognito setup and PowerShell instructions](docs/implementation/cognito-staff-login.md).
  Missing/unsafe configuration disables sign-in. There is no development bypass,
  automatic email linking or invitation activation.
- **Local sessions only.** `MARATHON_WEB_SESSION_STORE=memory-local` requires explicit
  development mode and loopback services. Sessions disappear on restart. Deployed
  sign-in is disabled until shared session storage is implemented and reviewed. A local
  production build is supported, but does not make process-local sessions deployable.
- **Initial platform admin.** The documented operator-only local bootstrap uses separate
  migration credentials and an independently verified Cognito subject, with an atomic
  database grant/audit. It cannot grant rights by matching email.
- **What works today:** the public directory at `/` works against a running API that has
  `MARATHON_PUBLIC_DSN` set.
- **Navigation follows roles.** Navigation and page guards mirror the API's capability
  rules: photographers see only assigned events and the upload placeholder. The API
  remains the authority and rechecks every request.

## Migrations and project layout

```text
apps/api/src/marathon_api/  app factory (main), settings, ORM mappings, auth, scoping (deps),
                           problem/log handling (http), audit writer, routers/ by route group
apps/api/tests/            unit and real-PostgreSQL behavior/security tests
apps/web/                  Next.js dashboard: src/app routes, src/lib pure logic, src/server
                           server-only session/API helpers, tests/ unit tests and fakes
infra/                     TypeScript development CDK app and CloudFormation assertion tests
db/migrations/            reviewed SQL + forward-only Alembic revisions
db/tests/                 migration-specific database tests
docs/                     requirements, contracts, frozen baseline and delivery plans
scripts/                  bootstrap/test harness and repository checks
tasks/                    Per-task implementation and verification records
```

Schema v0.2 and its baseline SQL suites are frozen and hash-checked. Do not edit them.
Add reviewed, numbered SQL in `db/migrations/` and an explicit Alembic revision. Autogeneration,
ORM schema creation and downgrades are disabled. Migration bookkeeping is in `public`, outside
`marathon`. For an already initialized development database, apply approved migrations with:

```bash
# Set MARATHON_MIGRATION_DSN separately to the local migration/admin connection.
uv run --project apps/api alembic -c alembic.ini upgrade head
```

See [the Phase 1 runtime contract](docs/api/phase-1-runtime.md) and [the Phase 2 runtime
contract](docs/api/phase-2-runtime.md) for the implemented endpoints; the
[v0.4 contract](docs/api/marathon_photo_openapi_v0_4.yaml) documents all of them.
The full [v0.3 product contract](docs/api/marathon_photo_openapi_v0_3.yaml) also describes future
phases; it does not claim those features exist. The [SRS](docs/requirements/Marathon_Photo_SaaS_SRS_v1_0.pdf)
and [schema decisions](docs/database/schema-decisions.md) retain the deferred product gates.
